"""HTTP contract, multi-turn behavior, operator boundaries and metric definitions."""

import os
import tempfile
import unittest
from datetime import date
from unittest.mock import patch, MagicMock

from fastapi.testclient import TestClient
from punar import main
from punar.metrics import calculate


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old = main.DB
        main.DB = self.temp.name + "/state.db"
        main.initialize()
        self.event = {
            "ndr_id": "NDR-1",
            "awb": "AWB-1",
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "brand": "Test Brand",
            "address": {"city": "Kanpur"},
            "customer": {"phone": "9999900000", "preferred_language": "en"},
        }
        self.tms = MagicMock()
        self.tms.ndr.return_value = self.event
        self.tms.shipment.return_value = {"status": "NDR", "opted_out": False}
        self.tms.serviceable.return_value = True
        self.tms.write.return_value = {"status": "REATTEMPT_SCHEDULED"}
        self.env = patch.dict(
            os.environ,
            {"EVAL_ENABLED": "true", "OPS_TOKEN": "test-ops", "ALLOW_LEGACY_OPS_TOKEN": "true", "TMS_API_KEY": "tenant"},
            clear=False,
        )
        self.env.start()
        self.patches = [
            patch("punar.main.with_tms", return_value=self.tms),
            patch("punar.main.poll", return_value=None),
            patch("punar.agent.today", return_value=date(2026, 12, 21)),
            patch("punar.main.today", return_value=date(2026, 12, 21)),
            patch("punar.llm.config", return_value=("", "", "")),
        ]
        for p in self.patches:
            p.start()
        self.client = TestClient(main.app)
        self.client.__enter__()
        self.headers = {"X-Ops-Token": "test-ops"}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        for p in reversed(self.patches):
            p.stop()
        self.env.stop()
        main.DB = self.old
        self.temp.cleanup()

    def start(self, key="tenant"):
        r = self.client.post(
            "/api/eval/conversations", json={"awb": "AWB-1", "tms_api_key": key}
        )
        self.assertEqual(r.status_code, 200)
        return r.json()["conversation_id"]

    def send(self, cid, text):
        r = self.client.post(
            "/api/eval/conversations/" + cid + "/messages", json={"text": text}
        )
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_homepage_preserves_operations_console(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn('href="/ops"', home.text)
        self.assertIn('Interactive demo', home.text)
        ops = self.client.get("/ops")
        self.assertEqual(ops.status_code, 200)
        self.assertIn("Delivery recovery", ops.text)
        self.assertIn("Sign out", ops.text)
        self.assertNotIn("Operations token", ops.text)
        self.assertEqual(self.client.get("/api/ops/cases").status_code, 401)

    def test_brand_assets_and_shared_identity(self):
        logo = self.client.get("/brand-mark.png")
        self.assertEqual(logo.status_code, 200)
        self.assertEqual(logo.headers["content-type"], "image/png")
        self.assertTrue(logo.content.startswith(b"\x89PNG"))
        css = self.client.get("/brand.css")
        self.assertEqual(css.status_code, 200)
        self.assertIn("punar-logo", css.text)
        home = self.client.get("/")
        self.assertIn("brand-intro", home.text)
        for route in ("/", "/ops", "/chat/example"):
            page = self.client.get(route)
            self.assertEqual(page.status_code, 200)
            self.assertIn("/brand.css", page.text)
            self.assertIn("punar-logo", page.text)

    def test_exact_api_contract_and_multiturn(self):
        cid = self.start()
        self.send(cid, "Tomorrow")
        self.send(cid, "Evening")
        self.tms.write.assert_not_called()
        self.send(cid, "Yes, correct")
        self.assertEqual(self.tms.write.call_args.args[2]["date"], "2026-12-22")
        self.assertEqual(self.tms.write.call_args.args[2]["slot"], "evening")
        self.assertEqual(main.load(cid)["status"], "RESOLVED")

    def test_negative_confirmation_clears_proposal(self):
        cid = self.start()
        self.send(cid, "Tomorrow evening")
        self.send(cid, "No")
        self.send(cid, "Yes")
        self.tms.write.assert_not_called()

    def test_ops_tenant_isolation_and_authentication(self):
        self.start()
        foreign = self.start("other")
        self.assertEqual(self.client.get("/api/ops/cases").status_code, 401)
        d = self.client.get("/api/ops/cases", headers=self.headers).json()
        self.assertEqual(len(d["cases"]), 1)
        self.assertEqual(
            self.client.post(
                f"/api/ops/{foreign}/takeover", headers=self.headers
            ).status_code,
            404,
        )

    def test_ops_resume_requires_takeover(self):
        cid = self.start()
        self.assertEqual(
            self.client.post(
                f"/api/ops/{cid}/resume", headers=self.headers
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                f"/api/ops/{cid}/takeover", headers=self.headers
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/ops/{cid}/messages",
                json={"text": "I can help"},
                headers=self.headers,
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/ops/{cid}/resume", headers=self.headers
            ).status_code,
            200,
        )
        self.assertEqual(main.load(cid)["status"], "CONTACTED")

    def test_brand_disallows_payment(self):
        with patch.dict(
            os.environ,
            {"BRAND_POLICIES_JSON": '{"Test Brand":{"allowed_actions":["reattempt"]}}'},
        ):
            cid = self.start()
            self.send(cid, "Can I pay online?")
            self.assertEqual(main.load(cid)["status"], "HUMAN")
            self.tms.write.assert_not_called()

    def test_eval_disabled(self):
        with patch.dict(os.environ, {"EVAL_ENABLED": "false"}):
            self.assertEqual(
                self.client.post(
                    "/api/eval/conversations",
                    json={"awb": "AWB-1", "tms_api_key": "tenant"},
                ).status_code,
                404,
            )

    def test_carrier_metrics_only_after_actual_delivery(self):
        cid = self.start()
        self.send(cid, "Tomorrow evening")
        self.send(cid, "Yes")
        d = self.client.get("/api/ops/cases", headers=self.headers).json()["metrics"]
        self.assertEqual(d["resolved"], 1)
        self.assertEqual(d["verified_deliveries"], 0)
        self.tms.shipment.return_value = {"status": "DELIVERED"}
        self.client.post(
            f"/api/ops/{cid}/refresh-carrier", headers=self.headers
        ).raise_for_status()
        d = self.client.get("/api/ops/cases", headers=self.headers).json()["metrics"]
        self.assertEqual(d["verified_deliveries"], 1)
        self.assertEqual(d["verified_rescue_percent"], 100)

    def test_compact_queue_only_includes_selected_history(self):
        a = self.start()
        b = main.start({**self.event, "ndr_id": "NDR-2", "awb": "AWB-2"}, "tenant")["id"]
        foreign = self.start("other-tenant")
        d = self.client.get("/api/ops/cases", params={"summary": "true", "selected": a}, headers=self.headers).json()
        rows = {c["id"]: c for c in d["cases"]}
        self.assertEqual(set(rows), {a, b})
        self.assertNotIn(foreign, rows)
        self.assertIn("messages", rows[a])
        self.assertIn("timeline", rows[a])
        self.assertNotIn("messages", rows[b])
        self.assertNotIn("timeline", rows[b])
        self.assertEqual(d["metrics"]["total"], 2)

    def test_background_reconciliation_reads_only_own_tenant_due_candidates(self):
        cid = self.start()
        self.send(cid, "Tomorrow evening")
        self.send(cid, "Yes")
        c = main.load(cid)
        c["carrier_checked_at"] = 0
        main.save(c)
        foreign = self.start("other-tenant")
        other = main.load(foreign)
        other["status"] = "RESOLVED"
        other["operations"] = [{"status": "success", "action": "reattempt"}]
        main.save(other)
        self.tms.shipment.reset_mock()
        self.tms.write.reset_mock()
        self.tms.shipment.return_value = {"status": "DELIVERED"}
        self.assertEqual(main.reconcile_carrier_once("tenant"), (1, 0))
        self.assertEqual(main.load(cid)["carrier_status"], "DELIVERED")
        self.assertEqual(main.load(cid)["timeline"][-1]["source"], "background")
        self.assertEqual(main.reconcile_carrier_once("tenant"), (0, 0))
        self.tms.shipment.assert_called_once()
        self.tms.write.assert_not_called()
        self.assertNotEqual(main.load(foreign).get("carrier_status"), "DELIVERED")

    def test_background_read_failure_cools_down_without_changing_resolution(self):
        cid = self.start()
        self.send(cid, "Tomorrow evening")
        self.send(cid, "Yes")
        c = main.load(cid)
        c["carrier_checked_at"] = 0
        main.save(c)
        self.tms.shipment.side_effect = main.TMSFailure("temporary")
        self.tms.shipment.reset_mock()
        self.assertEqual(main.reconcile_carrier_once("tenant"), (0, 1))
        self.assertEqual(main.reconcile_carrier_once("tenant"), (0, 0))
        self.tms.shipment.assert_called_once()
        self.assertEqual(main.load(cid)["status"], "RESOLVED")
        self.assertEqual(main.load(cid)["carrier_status"], "REATTEMPT_SCHEDULED")

    def test_demo_creation_requires_ops(self):
        self.tms.request.return_value = {
            **self.event,
            "awb": "DEMO1",
            "ndr_id": "DEMO-NDR",
        }
        body = {"reason": "CUSTOMER_NOT_REACHABLE", "language": "en"}
        self.assertEqual(self.client.post("/api/ops/demo", json=body).status_code, 401)
        response = self.client.post("/api/ops/demo", json=body, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["chat_url"].startswith("/chat/"))

    def test_multi_turn_address(self):
        self.tms.ndr.return_value = {**self.event, "reason_code": "ADDRESS_ISSUE"}
        cid = self.start()
        self.send(cid, "House 42, Green Park")
        self.send(cid, "Landmark: Main Gate")
        self.send(cid, "208001")
        self.tms.write.assert_not_called()
        self.send(cid, "Yes")
        payload = self.tms.write.call_args.args[2]
        self.assertEqual(payload["pincode"], "208001")
        self.assertEqual(payload["landmark"], "Main Gate")
        self.assertEqual(payload["line1"], "House 42, Green Park")


class MetricsTest(unittest.TestCase):
    def test_unknown_cost_not_fabricated(self):
        row = {
            "messages": [],
            "status": "RESOLVED",
            "created": 0,
            "resolved_at": 60,
            "operations": [{"action": "reattempt", "status": "success"}],
        }
        m = calculate([row])
        self.assertIsNone(m["verified_rescue_percent"])
        self.assertIsNone(m["cost_per_verified_delivery_inr"])


if __name__ == "__main__":
    unittest.main()
