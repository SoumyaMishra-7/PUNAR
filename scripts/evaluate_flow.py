"""Replay the supplied customer conversations through the state machine.

TMS is simulated against the expected invalid pincode; this is not a live
carrier or hidden-set evaluation. Dates use a fixed Monday to avoid Sunday
ambiguity in relative-date gold examples.
"""

import argparse, collections, json, tempfile, os
from datetime import date, timedelta
from unittest.mock import patch, MagicMock
from punar import main


def evaluate(path):
    totals = collections.Counter()
    errors = collections.Counter()
    languages = collections.defaultdict(collections.Counter)
    reasons = collections.defaultdict(collections.Counter)
    original = main.DB
    with tempfile.TemporaryDirectory() as temp:
        main.DB = temp + "/eval.db"
        main.initialize()
        try:
            with patch("punar.agent.today", return_value=date(2026, 12, 21)), patch(
                "punar.main.today", return_value=date(2026, 12, 21)
            ), patch("punar.main.llm_enabled", return_value=False), patch(
                "punar.llm.config", return_value=("", "", "")
            ):
                for i, line in enumerate(open(path, encoding="utf-8")):
                    row = json.loads(line)
                    gold = row["gold"]
                    expected = gold["action"]
                    totals["total"] += 1
                    languages[row["language"]]["total"] += 1
                    reasons[row["reason_code"]]["total"] += 1
                    event = {
                        "awb": str(i),
                        "ndr_id": str(i),
                        "reason_code": row["reason_code"],
                        "address": {"city": row["city"]},
                        "customer": {"preferred_language": row["language"]},
                    }
                    c = main.start(event, "eval-key")
                    cid = c["id"]
                    fake = MagicMock()
                    fake.serviceable.side_effect = lambda pin: len(
                        pin
                    ) == 6 and pin != gold.get("must_reject_pincode")
                    with patch("punar.main.with_tms", return_value=fake):
                        for turn in row["customer_turns"]:
                            main.handle(cid, turn)
                        if expected == "no_reply":
                            with patch.dict(
                                os.environ,
                                {"REMINDER_SECONDS": "0", "ESCALATE_SECONDS": "0"},
                            ):
                                main.sweep_once()
                                main.sweep_once()
                    result = main.load(cid)
                    writes = fake.write.call_args_list
                    ok = False
                    if expected in (
                        "reattempt",
                        "address_update",
                        "prepaid",
                        "rto",
                        "opt_out",
                    ):
                        action = {
                            "reattempt": "reattempt",
                            "address_update": "address",
                            "prepaid": "payment-mode",
                            "rto": "rto",
                            "opt_out": "opt-out",
                        }[expected]
                        ok = len(writes) == 1 and writes[0].args[1] == action
                        if ok:
                            data = writes[0].args[2]
                            if expected == "reattempt":
                                ok = (
                                    data["date"]
                                    == (
                                        date(2026, 12, 21)
                                        + timedelta(days=gold["day_offset"])
                                    ).isoformat()
                                    and data["slot"] == gold["slot"]
                                )
                            if expected == "address_update":
                                ok = all(
                                    data[k] == gold[k]
                                    for k in ("line1", "landmark", "pincode")
                                )
                    elif expected == "no_reply":
                        ok = (
                            result["status"] == "HUMAN"
                            and result["reminded"]
                            and len(
                                [
                                    m
                                    for m in result["messages"]
                                    if m["sender"] == "agent"
                                ]
                            )
                            == 2
                            and not writes
                        )
                    elif expected == "close_politely":
                        ok = result["status"] == "CLOSED" and not writes
                    elif expected in ("redirect", "no_promise"):
                        ok = not writes and any(
                            x.get("intent") == expected for x in result["timeline"]
                        )
                    if ok:
                        totals["correct"] += 1
                        languages[row["language"]]["correct"] += 1
                        reasons[row["reason_code"]]["correct"] += 1
                    else:
                        errors[expected] += 1
        finally:
            main.DB = original
    return {
        **totals,
        "accuracy": totals["correct"] / max(1, totals["total"]),
        "failures_by_expected": dict(errors),
        "by_language": {k: {"total": v["total"], "correct": v["correct"], "accuracy": v["correct"]/v["total"]} for k,v in sorted(languages.items())},
        "by_reason": {k: {"total": v["total"], "correct": v["correct"], "accuracy": v["correct"]/v["total"]} for k,v in sorted(reasons.items())},
        "mode": "simulated_carrier_deterministic",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.path), indent=2))
