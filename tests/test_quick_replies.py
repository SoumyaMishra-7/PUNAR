"""Regression coverage for customer choices and Indian free-text dates."""
import os
import tempfile
import unittest
from datetime import date
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from punar import main, agent
from punar.quick import LABELS


class QuickReplies(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = main.DB
        main.DB = self.tmp.name + "/state.db"
        main.initialize()
        self.tms = MagicMock()
        self.tms.serviceable.return_value = True
        self.tms.write.return_value = {"status": "REATTEMPT_SCHEDULED"}
        self.patches = [
            patch.dict(os.environ, {"EVAL_ENABLED": "true"}),
            patch("punar.main.today", return_value=date(2026, 12, 23)),
            patch("punar.agent.today", return_value=date(2026, 12, 23)),
            patch("punar.main.with_tms", return_value=self.tms),
            patch("punar.llm.config", return_value=("", "", "")),
        ]
        for p in self.patches:
            p.start()
        self.client = TestClient(main.app)

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        main.DB = self.old
        self.tmp.cleanup()

    def start(self, reason="CUSTOMER_NOT_REACHABLE", lang="en"):
        import uuid
        awb = uuid.uuid4().hex
        event = {"awb": awb, "reason_code": reason, "address": {"city": "Kanpur"},
                 "customer": {"preferred_language": lang}}
        cid = main.start(event, "test")["id"]
        self.client.headers["X-Chat-Token"] = main.chat_token(cid)
        return cid

    def controls(self, cid):
        return self.client.get(f"/api/chat/{cid}").json()["controls"]

    def choice(self, cid, action, revision=None, **data):
        return self.client.post(f"/api/chat/{cid}/choices", json={
            "choice": action, "revision": revision or self.controls(cid)["revision"], **data})

    def test_indian_date_formats(self):
        for text in ("24/12/26 in evening", "24-12-2026 evening", "24.12.26 evening",
                     "24 December evening", "24th Dec 2026 evening", "2026-12-24 evening",
                     "२४/१२/२६ शाम"):
            with self.subTest(text=text):
                action, p = agent.extract(text, "CUSTOMER_NOT_REACHABLE")
                self.assertEqual((action, p["date"], p["slot"]), ("reattempt", "2026-12-24", "evening"))

    def test_multilingual_schedule_and_confirm(self):
        for lang in LABELS:
            with self.subTest(lang=lang):
                cid = self.start(lang=lang)
                controls = self.controls(cid)
                self.assertEqual(controls["labels"]["confirm"], LABELS[lang]["confirm"])
                self.tms.write.reset_mock()
                self.assertEqual(self.choice(cid, "schedule", date="2026-12-24", slot="evening").status_code, 200)
                self.tms.write.assert_not_called()
                self.assertEqual(main.load(cid)["lang"], lang)
                self.assertEqual([b["id"] for b in self.controls(cid)["buttons"]], ["confirm", "change"])
                self.assertEqual(self.choice(cid, "confirm").status_code, 200)
                self.assertEqual(self.tms.write.call_args.args[2]["date"], "2026-12-24")
                self.assertEqual(main.load(cid)["status"], "RESOLVED")

    def test_reasons_offer_relevant_actions(self):
        for reason, expected in (("ADDRESS_ISSUE", "address"), ("COD_NOT_READY", "payment"),
                                 ("CUSTOMER_REFUSED", "return"), ("FUTURE_DELIVERY_REQUESTED", "schedule"),
                                 ("NOT_ORDERED", "human")):
            cid = self.start(reason)
            self.assertEqual(self.controls(cid)["buttons"][0]["id"], expected)

    def test_address_payment_return_require_confirmation(self):
        scenarios = (("ADDRESS_ISSUE", "address", {"line1": "Flat 1, Lane 2", "landmark": "Library",
                      "pincode": "208001", "city": "Kanpur"}, "address"),
                     ("COD_NOT_READY", "payment", {}, "payment-mode"),
                     ("CUSTOMER_REFUSED", "return", {}, "rto"))
        for reason, choice, data, action in scenarios:
            cid = self.start(reason)
            self.tms.write.reset_mock()
            self.assertEqual(self.choice(cid, choice, **data).status_code, 200)
            self.tms.write.assert_not_called()
            self.assertEqual(self.choice(cid, "confirm").status_code, 200)
            self.assertEqual(self.tms.write.call_args.args[1], action)

    def test_stale_confirmation_and_invalid_date_blocked(self):
        cid = self.start()
        self.assertEqual(self.choice(cid, "confirm").status_code, 409)
        self.assertEqual(self.choice(cid, "schedule", date="2026-12-27", slot="evening").status_code, 422)
        self.choice(cid, "schedule", date="2026-12-24", slot="evening")
        old = self.controls(cid)["revision"]
        self.choice(cid, "change")
        self.assertEqual(self.choice(cid, "confirm", revision=old).status_code, 409)
        self.tms.write.assert_not_called()

    def test_invalid_explicit_date_cannot_reuse_confirmed_draft(self):
        cid = self.start()
        main.handle(cid, "24/12/26 evening")
        main.handle(cid, "32/12/26 evening")
        self.assertEqual(main.load(cid)["status"], "CONTACTED")
        self.assertTrue(main.handle(cid, "Yes")["messages"])
        self.tms.write.assert_not_called()

    def test_unexpected_provider_failure_falls_back(self):
        cid = self.start()
        with patch("punar.main.enrich", side_effect=RuntimeError("provider unavailable")):
            response = main.handle(cid, "Tomorrow")
        self.assertTrue(response["messages"])
        self.assertEqual(main.load(cid)["pending"]["payload"]["date"], "2026-12-24")
        self.tms.write.assert_not_called()

    def test_backend_policy_and_opt_out(self):
        cid = self.start()
        with patch.dict(os.environ, {"BRAND_POLICIES_JSON": '{"*":{"allowed_actions":["reattempt"]}}'}):
            self.assertNotIn("payment", {b["id"] for b in self.controls(cid)["buttons"]})
            self.assertEqual(self.choice(cid, "return").status_code, 409)
        main.handle(cid, "STOP")
        self.assertEqual(self.controls(cid)["buttons"], [])

    def test_twelve_parallel_confirmations_single_write(self):
        from concurrent.futures import ThreadPoolExecutor
        cid = self.start()
        self.choice(cid, "schedule", date="2026-12-24", slot="evening")
        revision = self.controls(cid)["revision"]
        with ThreadPoolExecutor(12) as pool:
            results = list(pool.map(lambda _: self.choice(cid, "confirm", revision=revision).status_code, range(12)))
        self.assertEqual(results.count(200), 1)
        self.assertEqual(results.count(409), 11)
        self.tms.write.assert_called_once()

    def switch(self, cid, lang, revision=None):
        return self.client.post(f"/api/chat/{cid}/language", json={
            "language": lang, "revision": revision or self.controls(cid)["revision"]})

    def test_language_switch_preserves_pending_confirmation(self):
        cid = self.start()
        self.choice(cid, "schedule", date="2026-12-24", slot="evening")
        before = main.load(cid)["pending"]
        previous_revision = self.controls(cid)["revision"]
        r = self.switch(cid, "ta")
        self.assertEqual(r.status_code, 200)
        snap = r.json()["conversation"]
        self.assertEqual(snap["controls"]["language"], "ta")
        self.assertEqual(snap["controls"]["language_source"], "manual")
        self.assertIn("மாலை", snap["messages"][-1]["text"])
        self.assertEqual(main.load(cid)["pending"], before)
        self.tms.write.assert_not_called()
        self.assertEqual(self.choice(cid, "confirm", revision=previous_revision).status_code, 409)
        self.assertEqual(self.choice(cid, "confirm").status_code, 200)
        self.tms.write.assert_called_once()

    def test_auto_language_detection_and_manual_override(self):
        cid = self.start()
        self.client.post(f"/api/chat/{cid}", json={"text":"कल शाम"})
        self.assertEqual(self.controls(cid)["language"], "hi")
        self.switch(cid, "ta")
        self.client.post(f"/api/chat/{cid}", json={"text":"Deliver tomorrow evening"})
        self.assertEqual(self.controls(cid)["language"], "ta")
        self.switch(cid, "auto")
        self.client.post(f"/api/chat/{cid}", json={"text":"kal shaam bhejo"})
        self.assertEqual(self.controls(cid)["language"], "hinglish")
        self.assertEqual(agent.detect_language("நாளை शाम"), None)
        self.assertEqual(agent.detect_language("yes"), None)

    def test_handoff_snapshot_and_no_automated_quick_replies(self):
        cid = self.start()
        response = self.choice(cid, "human")
        self.assertEqual(response.status_code, 200)
        snap = response.json()["conversation"]
        self.assertEqual(snap["status"], "HUMAN")
        self.assertEqual(snap["controls"]["buttons"], [])
        self.assertEqual(self.controls(cid)["buttons"], [])
        n = len(main.load(cid)["messages"])
        self.assertEqual(self.switch(cid, "hi").status_code, 200)
        self.assertEqual(len(main.load(cid)["messages"]), n)
        self.assertEqual(self.choice(cid, "schedule", date="2026-12-24", slot="evening").status_code, 409)
        self.client.post(f"/api/chat/{cid}", json={"text":"Tomorrow evening"})
        self.assertEqual(main.load(cid)["status"], "HUMAN")
        self.tms.write.assert_not_called()
        self.assertEqual(self.client.get(f"/api/chat/{cid}").headers["cache-control"], "no-store")

    def test_language_switch_policy_and_optout(self):
        cid = self.start()
        with patch.dict(os.environ, {"BRAND_POLICIES_JSON": '{"*":{"languages":["en","hi"]}}'}):
            self.assertEqual(self.switch(cid, "ta").status_code, 422)
            self.assertEqual({o["id"] for o in self.controls(cid)["language_options"]}, {"en", "hi"})
        main.handle(cid, "STOP")
        self.assertEqual(self.switch(cid, "hi").status_code, 409)

    def test_eval_response_still_exact(self):
        cid = self.start()
        with main.db() as con:
            con.execute("INSERT INTO eval_grants VALUES (?)", (cid,))
        r = self.client.post(f"/api/eval/conversations/{cid}/messages", json={"text":"24/12/26 in evening"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.json()), {"messages"})
        self.assertEqual(set(r.json()["messages"][0]), {"text"})
        self.assertEqual(main.load(cid)["status"], "AWAITING_CONFIRMATION")
