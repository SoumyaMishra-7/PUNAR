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
