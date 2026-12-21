import json, unittest
from unittest.mock import patch
import httpx
from punar import llm


class LLMPrivacy(unittest.TestCase):
    def setUp(self):
        self.config = patch(
            "punar.llm.config",
            return_value=("test-secret", "test-model", "https://example.invalid"),
        )
        self.config.start()

    def tearDown(self):
        self.config.stop()

    def response(self, obj):
        return httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.invalid"),
            json={"choices": [{"message": {"content": json.dumps(obj)}}]},
        )

    def test_identity_data_never_in_prompt(self):
        with patch(
            "punar.llm.httpx.post", return_value=self.response({"intent": "clarify"})
        ) as post:
            llm.interpret(
                "I am Soumya Mishra, 42 Green Park Kanpur, phone 9876543210, please deliver",
                "CUSTOMER_NOT_REACHABLE",
                "en",
            )
            prompt = str(post.call_args.kwargs["json"])
            for pii in (
                "Soumya",
                "Mishra",
                "42",
                "Green",
                "Park",
                "Kanpur",
                "9876543210",
                "test-secret",
            ):
                self.assertNotIn(pii, prompt)

    def test_malformed_output_falls_back(self):
        with patch(
            "punar.llm.httpx.post", return_value=self.response({"intent": "refund"})
        ):
            self.assertEqual(
                llm.interpret("delivery please", "CUSTOMER_NOT_REACHABLE", "en")[1],
                "fallback",
            )

    def test_timeout_falls_back(self):
        with patch("punar.llm.httpx.post", side_effect=httpx.ReadTimeout("timeout")):
            action, _, source = llm.enrich(
                "delivery please", "CUSTOMER_NOT_REACHABLE", "en", "ask_slot", {}
            )
            self.assertEqual((action, source), ("ask_slot", "fallback"))

    def test_no_model_on_sensitive_or_confirm(self):
        with patch("punar.llm.httpx.post") as post:
            for a in (
                "address",
                "confirm",
                "opt-out",
                "close",
                "no_promise",
                "ask_address",
            ):
                self.assertEqual(
                    llm.enrich("STOP refund 9876543210", "ADDRESS_ISSUE", "en", a, {})[
                        0
                    ],
                    a,
                )
            post.assert_not_called()

    def test_model_cannot_invent_refusal(self):
        with patch(
            "punar.llm.httpx.post", return_value=self.response({"intent": "rto"})
        ):
            self.assertEqual(
                llm.enrich(
                    "delivery please", "CUSTOMER_NOT_REACHABLE", "en", "ask_slot", {}
                )[0],
                "ask_slot",
            )

    def test_llm_proposal_with_grounded_slot(self):
        with patch(
            "punar.llm.httpx.post",
            return_value=self.response(
                {"intent": "reattempt", "day_offset": 1, "slot": "afternoon"}
            ),
        ):
            self.assertEqual(
                llm.enrich(
                    "tomorrow noon", "CUSTOMER_NOT_REACHABLE", "en", "ask_slot", {}
                )[0],
                "reattempt",
            )


if __name__ == "__main__":
    unittest.main()
