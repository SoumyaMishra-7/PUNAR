"""Pilot metrics: distinguish a successful write from a confirmed delivery."""

from collections import Counter
from statistics import median

RECOVERY_ACTIONS = {"reattempt", "address", "payment-mode"}
DELIVERED_STATES = {"DELIVERED", "DELIVERY_SUCCESS", "DELIVERY_COMPLETED"}
RETURN_STATES = {"RTO", "RTO_CONFIRMED", "RTO_DELIVERED", "RETURNED"}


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
    verified = [row for row in candidates if row.get("carrier_status")]
    delivered = sum(
        row.get("carrier_status", "").upper() in DELIVERED_STATES for row in candidates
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
    return {
        "total": len(cases),
        "contacted": contacted,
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
