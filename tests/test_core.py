import os, tempfile, unittest
from unittest.mock import patch
from datetime import date
import httpx
from punar import agent, tms, main


class Reliability(unittest.TestCase):
    def test_lost_response_keeps_key(self):
        seen = []

        def handler(request):
            seen.append(request.headers["Idempotency-Key"])
            return httpx.Response(500 if len(seen) == 1 else 200, json={"ok": True})

        c = tms.TMS("test", transport=httpx.MockTransport(handler))
        with patch("punar.tms.time.sleep"):
            self.assertEqual(
                c.write("AWB", "reattempt", {"date": "2026-12-22"}, "stable"),
                {"ok": True},
            )
        self.assertEqual(seen, ["stable", "stable"])
        c.close()

    def test_pagination(self):
        def handler(req):
            page = int(req.url.params["page"])
            return httpx.Response(
                200,
                json={
                    "data": [{"awb": str(page)}],
                    "next_page": page + 1 if page == 1 else None,
                },
            )

        c = tms.TMS("pages", transport=httpx.MockTransport(handler))
        self.assertEqual([x["awb"] for x in c.events()], ["1", "2"])
        c.close()


class Agent(unittest.TestCase):
    def test_tamil(self):
        with patch("punar.agent.today", return_value=date(2026, 12, 21)):
            a, p = agent.extract(
                "நாளை மறுநாள் மாலை அனுப்புங்கள்.", "CUSTOMER_NOT_REACHABLE"
            )
            self.assertEqual(
                (a, p["date"], p["slot"]), ("reattempt", "2026-12-23", "evening")
            )

    def test_safety(self):
        for text, action in [
            ("STOP", "opt-out"),
            ("Give me a refund", "no_promise"),
            ("You idiots", "close"),
        ]:
            self.assertEqual(agent.extract(text, "CUSTOMER_NOT_REACHABLE")[0], action)

    def test_address(self):
        a, p = agent.extract(
            "The address is wrong. It is Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038",
            "ADDRESS_ISSUE",
            city="Bengaluru",
        )
        self.assertEqual(
            (a, p["landmark"], p["pincode"]), ("address", "SBI ATM", "560038")
        )


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = main.DB
        main.DB = self.tmp.name + "/test.db"
        main.initialize()
        self.event = {
            "awb": "AWB1",
            "ndr_id": "NDR1",
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "customer": {"preferred_language": "en"},
        }

    def tearDown(self):
        main.DB = self.old
        self.tmp.cleanup()

    def test_confirm_only_and_optout(self):
        c = main.start(self.event, "test")
        self.assertEqual(main.start(self.event, "test")["id"], c["id"])
        with patch("punar.main.with_tms") as m, patch(
            "punar.agent.today", return_value=date(2026, 12, 21)
        ), patch("punar.main.today", return_value=date(2026, 12, 21)):
            main.handle(c["id"], "Tomorrow evening please")
            m.assert_not_called()
            main.handle(c["id"], "Yes, correct")
            self.assertEqual(m.return_value.write.call_count, 1)
            main.handle(c["id"], "Yes, correct")
            self.assertEqual(m.return_value.write.call_count, 1)
            main.handle(c["id"], "STOP")
            self.assertEqual(main.load(c["id"])["status"], "OPTED_OUT")
            self.assertEqual(main.handle(c["id"], "Hello"), {"messages": []})

    def test_invalid_slot_never_executes(self):
        c = main.start(self.event, "test")
        with patch("punar.main.with_tms") as m:
            main.handle(c["id"], "Tomorrow")
            main.handle(c["id"], "Yes")
            m.assert_not_called()


if __name__ == "__main__":
    unittest.main()
