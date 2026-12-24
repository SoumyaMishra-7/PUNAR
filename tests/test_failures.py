import os, tempfile, unittest, time
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import httpx
from punar import main, tms


class TMSFailures(unittest.TestCase):
    def test_write_succeeded_but_response_lost(self):
        writes = set()
        seen = []

        def handler(req):
            k = req.headers["Idempotency-Key"]
            seen.append(k)
            if k not in writes:
                writes.add(k)
                raise httpx.ReadTimeout("lost after commit", request=req)
            return httpx.Response(200, json={"deduplicated": True})

        with patch("punar.tms.time.sleep"):
            client = tms.TMS("lost-test", transport=httpx.MockTransport(handler))
            self.assertTrue(
                client.write("AWB", "reattempt", {}, "operation-1")["deduplicated"]
            )
            client.close()
        self.assertEqual(len(writes), 1)
        self.assertEqual(seen, ["operation-1", "operation-1"])

    def test_429_respects_retry_after(self):
        responses = iter(
            [
                httpx.Response(429, headers={"Retry-After": "4"}),
                httpx.Response(200, json={"data": []}),
            ]
        )
        with patch("punar.tms.time.sleep") as sleep:
            c = tms.TMS(
                "rate-test", transport=httpx.MockTransport(lambda req: next(responses))
            )
            c.request("GET", "/v1/ndr")
            c.close()
        self.assertGreaterEqual(sleep.call_args.args[0], 4)

    def test_permanent_400_not_retried(self):
        called = []
        c = tms.TMS(
            "reject-test",
            transport=httpx.MockTransport(
                lambda req: (called.append(1), httpx.Response(400, json={}))[1]
            ),
        )
        with self.assertRaises(tms.TMSRejected):
            c.write("AWB", "address", {}, "stable")
        self.assertEqual(called, [1])
        c.close()

    def test_retry_budget(self):
        called = []
        c = tms.TMS(
            "retry-test",
            transport=httpx.MockTransport(
                lambda req: (called.append(1), httpx.Response(500, json={}))[1]
            ),
        )
        with patch("punar.tms.time.sleep"):
            with self.assertRaises(tms.TMSFailure):
                c.request("GET", "/v1/ndr")
        self.assertEqual(len(called), 5)
        c.close()


class FlowFailures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = main.DB
        main.DB = self.tmp.name + "/test.db"
        main.initialize()
        self.event = {
            "awb": "AWB1",
            "ndr_id": "NDR1",
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "customer": {"phone": "9876543210", "preferred_language": "en"},
        }
        self.c = main.start(self.event, "tenant-key")
        self.date1 = patch("punar.agent.today", return_value=date(2026, 12, 21))
        self.date2 = patch("punar.main.today", return_value=date(2026, 12, 21))
        self.date1.start()
        self.date2.start()

    def tearDown(self):
        self.date1.stop()
        self.date2.stop()
        main.DB = self.old
        self.tmp.cleanup()

    def propose(self):
        main.handle(self.c["id"], "Deliver tomorrow evening please")

    def test_concurrent_confirmations_single_write(self):
        self.propose()
        with patch("punar.main.with_tms") as t:
            with ThreadPoolExecutor(2) as pool:
                list(
                    pool.map(
                        lambda _: main.handle(self.c["id"], "Yes, correct"), range(2)
                    )
                )
            self.assertEqual(t.return_value.write.call_count, 1)

    def test_persist_before_retry_reconciliation(self):
        self.propose()
        with patch("punar.main.with_tms") as t:
            t.return_value.write.side_effect = tms.TMSFailure("lost")
            main.handle(self.c["id"], "Yes")
            before = main.load(self.c["id"])
            self.assertEqual(before["status"], "PENDING_WRITE")
            op = before["operations"][0]["id"]
            t.return_value.write.side_effect = None
            t.return_value.write.return_value = {"ok": True}
            main.sweep_once()
            self.assertEqual(t.return_value.write.call_args.args[-1], op)
            self.assertEqual(main.load(self.c["id"])["status"], "RESOLVED")

    def test_stop_cancels_unverified_retry(self):
        self.propose()
        with patch("punar.main.with_tms") as t:
            t.return_value.write.side_effect = tms.TMSFailure("lost")
            main.handle(self.c["id"], "Yes")
            main.handle(self.c["id"], "STOP")
            c = main.load(self.c["id"])
            self.assertEqual(c["operations"][0]["status"], "cancelled_unverified")
            t.return_value.write.side_effect = None
            main.sweep_once()
            self.assertEqual(t.return_value.write.call_args.args[1], "opt-out")
            self.assertEqual(main.handle(c["id"], "hello")["messages"], [])

    def test_stop_persists_across_shipment_same_customer(self):
        with patch("punar.main.with_tms"):
            main.handle(self.c["id"], "STOP")
        other = {**self.event, "awb": "AWB2", "ndr_id": "NDR2"}
        self.assertEqual(main.start(other, "tenant-key")["status"], "OPTED_OUT")
        self.assertEqual(main.start(other, "different-tenant")["status"], "CONTACTED")

    def test_one_reminder_then_handoff(self):
        with patch.dict(os.environ, {"REMINDER_SECONDS": "0", "ESCALATE_SECONDS": "0"}):
            main.sweep_once()
            main.sweep_once()
            main.sweep_once()
            c = main.load(self.c["id"])
            self.assertTrue(c["reminded"])
            self.assertEqual(len(c["messages"]), 2)
            self.assertEqual(c["status"], "HUMAN")

    def test_voice_only_once_for_consented_nonresponder(self):
        c = main.load(self.c["id"])
        c["voice_opt_in"] = True
        main.save(c)
        with patch.dict(os.environ, {"REMINDER_SECONDS": "0", "ESCALATE_SECONDS": "0"}), patch("punar.main.voice.enabled", return_value=True), patch("punar.main.voice.place_test_call", return_value="queued") as call:
            for _ in range(4):
                main.sweep_once()
            call.assert_called_once()
        c = main.load(c["id"])
        self.assertEqual(c["status"], "HUMAN")
        self.assertTrue(c["voice_attempted"])

    def test_voice_never_calls_customer_who_replied(self):
        c = main.load(self.c["id"])
        c["voice_opt_in"] = True
        main.save(c)
        self.propose()
        with patch.dict(os.environ, {"REMINDER_SECONDS": "0", "ESCALATE_SECONDS": "0"}), patch("punar.main.voice.enabled", return_value=True), patch("punar.main.voice.place_test_call") as call:
            for _ in range(4):
                main.sweep_once()
            call.assert_not_called()

    def test_human_takeover_disables_agent(self):
        self.propose()
        with patch.dict(os.environ, {"TMS_API_KEY": "tenant-key"}):
            main.takeover(self.c["id"], {"workspace": "pilot", "role": "admin", "uid": "test"})
        with patch("punar.main.with_tms") as t:
            self.assertEqual(main.handle(self.c["id"], "Yes")["messages"], [])
            t.assert_not_called()

    def test_sunday_invalid(self):
        main.handle(self.c["id"], "Deliver 2026-12-27 evening")
        with patch("punar.main.with_tms") as t:
            main.handle(self.c["id"], "Yes")
            t.assert_not_called()

    def test_permanent_write_reject_escalates(self):
        self.propose()
        with patch("punar.main.with_tms") as t:
            t.return_value.write.side_effect = tms.TMSRejected("400")
            main.handle(self.c["id"], "Yes")
            self.assertEqual(main.load(self.c["id"])["status"], "HUMAN")
            self.assertEqual(
                main.load(self.c["id"])["operations"][0]["status"], "rejected"
            )

    def test_data_at_rest_encrypted(self):
        main.handle(self.c["id"], "My phone is 9876543210")
        with open(main.DB, "rb") as f:
            data = f.read()
        self.assertNotIn(b"9876543210", data)
        self.assertNotIn(b"tenant-key", data)


if __name__ == "__main__":
    unittest.main()
