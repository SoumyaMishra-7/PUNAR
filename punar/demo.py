"""Explicit simulation: guest workspaces can never reach the external carrier."""
import uuid


class DemoTMS:
    def close(self):
        pass

    def request(self, method, path, payload=None, operation_id=None):
        if method != "POST" or path != "/v1/sandbox/ndr":
            raise ValueError("Unsupported demo operation")
        return {"awb": "DEMO-" + uuid.uuid4().hex[:10].upper(), "ndr_id": uuid.uuid4().hex,
                "brand": "Demo Store", "reason_code": payload["reason_code"],
                "language": payload["language"], "address": {"city": "Kanpur"}}

    def serviceable(self, pin):
        return len(pin) == 6 and pin.isdigit() and pin[0] != "0"

    def write(self, awb, action, payload, operation):
        return {"status": {"reattempt": "REATTEMPT_SCHEDULED", "address": "ADDRESS_UPDATED",
                           "payment-mode": "PREPAID_REQUESTED", "rto": "RTO_CONFIRMED", "opt-out": "OPTED_OUT"}.get(action, "UPDATED")}

    def shipment(self, awb):
        return {"status": "NDR"}
