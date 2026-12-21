"""Brand policy configuration, constrained to supported carrier operations."""

import json
import os

ACTIONS = frozenset({"reattempt", "address", "payment-mode", "rto"})
LANGUAGES = frozenset({"en", "hinglish", "hi", "ta"})


def brand_policy(brand: str) -> dict:
    """Merge optional environment JSON into conservative defaults.

    STOP and safety guardrails are never configurable.
    Bad config fails closed rather than accidentally expanding access.
    """
    defaults = {
        "allowed_actions": sorted(ACTIONS),
        "languages": sorted(LANGUAGES),
        "tone": "neutral",
    }
    raw = os.getenv("BRAND_POLICIES_JSON", "")
    if not raw:
        return defaults
    try:
        policies = json.loads(raw)
        spec = policies.get(brand, policies.get("*", {}))
        result = {
            "allowed_actions": sorted(
                ACTIONS.intersection(
                    spec.get("allowed_actions", defaults["allowed_actions"])
                )
            ),
            "languages": sorted(
                LANGUAGES.intersection(spec.get("languages", defaults["languages"]))
            ),
            "tone": spec.get("tone", "neutral"),
        }
        if result["tone"] not in ("neutral", "warm"):
            result["tone"] = "neutral"
        return result
    except (ValueError, TypeError, AttributeError):
        return {"allowed_actions": [], "languages": ["en"], "tone": "neutral"}
