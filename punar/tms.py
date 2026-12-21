"""TMS adapter: bounded retries, per-key rolling rate limits, stable write IDs."""

import hashlib, os, random, threading, time
from collections import defaultdict, deque, Counter

_stats = Counter()
_stats_lock = threading.Lock()


def count(name):
    with _stats_lock:
        _stats[name] += 1


def stats():
    with _stats_lock:
        return dict(_stats)


import httpx

BASE = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")


class TMSFailure(Exception):
    pass


class TMSRejected(TMSFailure):
    """Definitive client error; retrying same write will not fix it."""

    pass


class Limiter:
    def __init__(self, max_requests=30, window=60):
        self.max, self.window = max_requests, window
        self.history, self.lock = defaultdict(deque), threading.Lock()

    def acquire(self, key):
        key = hashlib.sha256(key.encode()).hexdigest()
        while True:
            with self.lock:
                now = time.monotonic()
                q = self.history[key]
                while q and now - q[0] >= self.window:
                    q.popleft()
                if len(q) < self.max:
                    q.append(now)
                    return
                wait = max(0.01, self.window - (now - q[0]))
            time.sleep(wait)


limiter = Limiter()


class TMS:
    def __init__(self, key, transport=None):
        self.key = key
        self.client = httpx.Client(
            base_url=BASE,
            timeout=15,
            transport=transport,
            headers={"Authorization": "Bearer " + key},
        )

    def close(self):
        self.client.close()

    def request(self, method, path, payload=None, operation_id=None):
        if method != "GET" and not operation_id:
            raise ValueError("Writes require a stable idempotency key")
        for i in range(5):
            limiter.acquire(self.key)
            count("requests")
            if i:
                count("retries")
            delay = min(8, 2**i) + random.random() / 4
            try:
                r = self.client.request(
                    method,
                    path,
                    json=payload,
                    headers={"Idempotency-Key": operation_id} if operation_id else {},
                )
                if 200 <= r.status_code < 300:
                    return r.json()
                if r.status_code == 429:
                    count("rate_limited")
                    try:
                        delay = max(delay, float(r.headers.get("Retry-After", "1")))
                    except ValueError:
                        pass
                elif r.status_code < 500:
                    count("rejected")
                    raise TMSRejected(f"TMS rejected request ({r.status_code})")
            except (httpx.TransportError, ValueError):
                count("transport_or_decode_errors")
            if i < 4:
                time.sleep(delay)
        count("retry_exhausted")
        raise TMSFailure(
            "TMS response unavailable; reconcile with the same operation ID"
        )

    def ndr(self, awb):
        data = (
            self.request("GET", "/v1/ndr", None)
            if not awb
            else self.request("GET", "/v1/ndr?awb=" + awb)
        )
        return next((x for x in data["data"] if x["awb"] == awb), None)

    def events(self):
        page = 1
        while page is not None:
            result = self.request("GET", f"/v1/ndr?status=open&page={page}&per_page=50")
            yield from result["data"]
            page = result["next_page"]

    def shipment(self, awb):
        return self.request("GET", f"/v1/shipments/{awb}")

    def serviceable(self, pin):
        result = self.request("GET", f"/v1/pincodes/{pin}")
        return result.get("valid") is True and result.get("serviceable") is True

    def write(self, awb, action, payload, operation):
        return self.request("POST", f"/v1/shipments/{awb}/{action}", payload, operation)
