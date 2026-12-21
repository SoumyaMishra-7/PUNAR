"""Offline intent/outcome extraction report; does not touch customer records or claim live delivery success."""

import argparse, json, collections
from punar.agent import extract


def main():
    p = argparse.ArgumentParser()
    p.add_argument("path")
    a = p.parse_args()
    mapping = {
        "address": "address_update",
        "payment-mode": "prepaid",
        "opt-out": "opt_out",
        "close": "close_politely",
    }
    counts = collections.Counter()
    errors = collections.Counter()
    for line in open(a.path, encoding="utf-8"):
        c = json.loads(line)
        gold = c["gold"]["action"]
        turns = c["customer_turns"]
        action = "no_reply"
        pending = None
        for turn in turns:
            x, payload = extract(turn, c["reason_code"], pending, c.get("city", ""))
            if x == "confirm":
                continue
            action = mapping.get(x, x)
            if x in ("address", "reattempt", "payment-mode", "rto"):
                pending = {"action": x, "payload": payload}
        counts["total"] += 1
        if action == gold:
            counts["correct"] += 1
        else:
            errors[(gold, action)] += 1
    print(
        json.dumps(
            {
                "total": counts["total"],
                "correct": counts["correct"],
                "intent_accuracy": counts["correct"] / max(1, counts["total"]),
                "errors": [
                    {"expected": x, "actual": y, "count": n}
                    for (x, y), n in errors.items()
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
