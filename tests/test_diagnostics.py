import unittest
from unittest.mock import patch
from punar import llm, metrics


class DiagnosticsTests(unittest.TestCase):
    def test_probe_requires_expected_structured_result(self):
        decision = llm.Decision(intent="reattempt", day_offset=1, slot="evening")
        with patch.object(llm, "enabled", return_value=True), patch.object(llm, "interpret", return_value=(decision, "ok")):
            llm.probe()
            self.assertEqual(llm.diagnostics()["probe"]["status"], "ok")
        with patch.object(llm, "enabled", return_value=True), patch.object(llm, "interpret", return_value=(None, "fallback")):
            llm.probe()
            self.assertEqual(llm.diagnostics()["probe"]["status"], "fallback")

    def test_impact_uses_terminal_denominator_and_unknown_cost(self):
        def case(status, action):
            return {"status": "RESOLVED", "carrier_status": status, "messages": [],
                    "operations": [{"status": "success", "action": action}]}
        result = metrics.calculate([case("DELIVERED", "reattempt"),
                                    case("RETURNED", "reattempt"),
                                    case("REATTEMPT_SCHEDULED", "reattempt")])
        self.assertEqual(result["observed_terminal_rto_percent"], 50)
        self.assertEqual(result["observed_terminal_reattempt_success_percent"], 50)
        self.assertEqual(result["potential_freight_savings_range_inr"], [450, 600])
        self.assertEqual(result["verified_delivery_freight_equivalent_range_inr"], [150, 200])
        self.assertIsNone(result["cost_per_verified_delivery_inr"])


    def test_nonterminal_status_never_counts_as_verified_rescue(self):
        def case(status, customer):
            return {"status": "RESOLVED", "carrier_status": status, "created": 100,
                    "resolved_at": 220, "messages": [{"sender": "agent"}] + ([{"sender": "customer"}] if customer else []),
                    "operations": [{"status": "success", "action": "reattempt"}]}
        result = metrics.calculate([case("REATTEMPT_SCHEDULED", True), case("DELIVERED", False)])
        self.assertEqual(result["verified_candidates"], 1)
        self.assertEqual(result["awaiting_terminal_status"], 1)
        self.assertIsNone(result["verified_rescue_percent"])
        self.assertEqual(result["customer_reply_percent"], 50)
        self.assertEqual(result["p95_resolution_seconds"], 120)
