"""Exercise fresh sandbox shipments through both exact evaluator HTTP hooks.

Requires a dedicated sandbox API key in TMS_API_KEY. This script creates five
synthetic NDRs and intentionally performs writes. Never use a production key.
Does not print AWBs, customer fields, or credentials.
"""

import json
import os
import tempfile
import uuid
from datetime import timedelta
from unittest.mock import patch
from fastapi.testclient import TestClient
from punar import main
from punar.agent import today
from punar.tms import TMS


def main_smoke():
    key = os.environ["TMS_API_KEY"]
    day = next(
        today() + timedelta(days=i)
        for i in range(1, 4)
        if (today() + timedelta(days=i)).weekday() != 6
    )
    scenarios = [
        (
            "CUSTOMER_NOT_REACHABLE",
            "en",
            [f"Deliver {day.isoformat()} evening", "Yes"],
            "reattempt",
        ),
        (
            "ADDRESS_ISSUE",
            "en",
            [
                "The address is wrong. It is Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038",
                "Yes",
            ],
            "address",
        ),
        (
            "COD_NOT_READY",
            "hinglish",
            ["UPI link bhej do, abhi pay karta hoon", "Haan sahi hai"],
            "prepaid",
        ),
        (
            "CUSTOMER_REFUSED",
            "hi",
            ["मैंने यह ऑर्डर नहीं किया। रद्द कीजिए।", "हाँ, सही है"],
            "rto",
        ),
        ("CUSTOMER_NOT_REACHABLE", "ta", ["STOP"], "stop"),
    ]
    results = {}
    with tempfile.TemporaryDirectory() as directory:
        original = main.DB
        main.DB = directory + "/smoke.db"
        t = TMS(key)
        try:
            with patch.dict(os.environ, {"EVAL_ENABLED": "true"}), patch(
                "punar.main.poll", return_value=None
            ), TestClient(main.app) as client:
                for reason, lang, turns, expected in scenarios:
                    event = t.request(
                        "POST",
                        "/v1/sandbox/ndr",
                        {
                            "reason_code": reason,
                            "language": lang,
                            "customer_name": "PUNAR sandbox test",
                        },
                        str(uuid.uuid4()),
                    )
                    awb = event["awb"]
                    r = client.post(
                        "/api/eval/conversations", json={"awb": awb, "tms_api_key": key}
                    )
                    r.raise_for_status()
                    cid = r.json()["conversation_id"]
                    for turn in turns:
                        r = client.post(
                            f"/api/eval/conversations/{cid}/messages",
                            json={"text": turn},
                        )
                        r.raise_for_status()
                    shipment = t.shipment(awb)
                    if expected == "reattempt":
                        ok = (
                            shipment.get("status") == "REATTEMPT_SCHEDULED"
                            and shipment.get("next_attempt", {}).get("date")
                            == day.isoformat()
                        )
                    elif expected == "address":
                        ok = shipment.get("address", {}).get("pincode") == "560038"
                    elif expected == "prepaid":
                        ok = shipment.get("payment_mode") == "PREPAID_PENDING"
                    elif expected == "rto":
                        ok = shipment.get("status") == "RTO_CONFIRMED"
                    else:
                        ok = shipment.get("opted_out") is True
                    results[expected] = "PASS" if ok else "FAIL"
                    print(expected, results[expected], flush=True)
        finally:
            t.close()
            main.DB = original
    print(json.dumps(results, indent=2))
    if not all(x == "PASS" for x in results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main_smoke()
