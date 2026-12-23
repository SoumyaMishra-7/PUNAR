"""Pilot metrics: distinguish a successful write from a confirmed delivery."""

from collections import Counter
from statistics import median
from math import ceil

RECOVERY_ACTIONS = {"reattempt", "address", "payment-mode"}
DELIVERED_STATES = {"DELIVERED", "DELIVERY_SUCCESS", "DELIVERY_COMPLETED"}
RETURN_STATES = {"RTO", "RTO_CONFIRMED", "RTO_DELIVERED", "RETURNED"}
TERMINAL_STATES = DELIVERED_STATES | RETURN_STATES


def recovery_candidate(case):
    return any(
        op["status"] == "success" and op["action"] in RECOVERY_ACTIONS
        for op in case["operations"]
    )


def calculate(cases):
    contacted = sum(
        any(m["sender"] == "agent" for m in row["messages"]) for row in cases
    )
    resolved = [row for row in cases if row["status"] == "RESOLVED"]
    candidates = [row for row in cases if recovery_candidate(row)]
    verified = [row for row in candidates if (row.get("carrier_status") or "").upper() in TERMINAL_STATES]
    replied = sum(any(m["sender"] == "customer" for m in row["messages"]) for row in cases if any(m["sender"] == "agent" for m in row["messages"]))
    delivered = sum(
        (row.get("carrier_status") or "").upper() in DELIVERED_STATES for row in candidates
    )
    durations = [
        max(0, row["resolved_at"] - row["created"])
        for row in resolved
        if row.get("resolved_at")
    ]
    outcomes = Counter(
        op["action"]
        for row in cases
        for op in row["operations"]
        if op["status"] == "success"
    )
    costs = [row.get("known_cost_inr") for row in cases]
    # No reported cost-per-rescue if provider pricing was never configured.
    total_cost = (
        round(sum(costs), 4) if costs and all(x is not None for x in costs) else None
    )
    terminal = [row for row in cases if (row.get("carrier_status") or "").upper() in TERMINAL_STATES]
    returns = sum((row.get("carrier_status") or "").upper() in RETURN_STATES for row in terminal)
    reattempts = [row for row in terminal if any(op["status"] == "success" and op["action"] == "reattempt" for op in row["operations"])]
    reattempt_delivered = sum((row.get("carrier_status") or "").upper() in DELIVERED_STATES for row in reattempts)
    return {
        "total": len(cases),
        "terminal_carrier_cases": len(terminal),
        "observed_terminal_rto_percent": round(100 * returns / len(terminal), 1) if terminal else None,
        "terminal_reattempt_cases": len(reattempts),
        "observed_terminal_reattempt_success_percent": round(100 * reattempt_delivered / len(reattempts), 1) if reattempts else None,
        "potential_freight_savings_range_inr": [150 * len(candidates), 200 * len(candidates)],
        "verified_delivery_freight_equivalent_range_inr": [150 * delivered, 200 * delivered],
        "cost_known_cases": sum(x is not None for x in costs),
        "voice_attempted": sum(bool(row.get("voice_attempted")) for row in cases),
        "voice_queued": sum(row.get("voice_result") == "queued" for row in cases),
        "contacted": contacted,
        "customer_replied": replied,
        "customer_reply_percent": round(100 * replied / contacted, 1) if contacted else None,
        "p95_resolution_seconds": round(sorted(durations)[ceil(0.95 * len(durations))-1]) if durations else None,
        "resolved": len(resolved),
        "pending": sum(row["status"] == "PENDING_WRITE" for row in cases),
        "human": sum(row["status"] == "HUMAN" for row in cases),
        "opted_out": sum(row["status"] == "OPTED_OUT" for row in cases),
        "avg_resolution_seconds": (
            round(sum(durations) / len(durations)) if durations else None
        ),
        "median_resolution_seconds": round(median(durations)) if durations else None,
        "recovery_candidates": len(candidates),
        "verified_candidates": len(verified),
        "awaiting_terminal_status": len(candidates) - len(verified),
        "verified_deliveries": delivered,
        "verified_rescue_percent": (
            round(100 * delivered / len(candidates), 1)
            if candidates and len(verified) == len(candidates)
            else None
        ),
        "known_cost_inr": total_cost,
        "cost_per_verified_delivery_inr": (
            round(total_cost / delivered, 2)
            if total_cost is not None and delivered
            else None
        ),
        "outcomes": dict(outcomes),
        "statuses": dict(Counter(row["status"] for row in cases)),
    }
