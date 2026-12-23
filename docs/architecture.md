# Architecture and decisions

## 1. Context

The external TMS owns shipment truth. PUNAR is an orchestration and customer communication layer. It stores encrypted application state (conversation, operation payload, idempotency ID, messages and timeline) rather than inventing a replacement carrier database.

| Component | Responsibility | Failure behavior |
|---|---|---|
| Poller | Read paginated open NDRs; deduplicate on tenant key + NDR ID | Retry transient TMS errors; next poll reconciles missed events |
| TMS adapter | Enforce 30 rpm/key, backoff with jitter, respect numeric Retry-After | Reject definitive 4xx; retry transport failures/5xx with original operation ID |
| Orchestrator | Locale, action proposal, validation, explicit confirmation, execution | Ask clarification, hand off, or persist pending write |
| Storage | Encrypt data; retain stable operation IDs and opt-out fingerprints | Fail startup on wrong encryption key; SQLite dev, Postgres pilot |
| LLM adapter | Privacy-filtered classification and date/slot proposal | Schema checks; no execution rights; fallback on malformed response/timeout |
| Ops | Token-authenticated queue scoped to configured sandbox tenant | Human ownership prevents automated action until resumed |
| Voice | Optional consented demo number, one attempt | Reserve before call; never retry uncertain call |

## 2. State machine

```mermaid
stateDiagram-v2
    [*] --> CONTACTED
    CONTACTED --> AWAITING_CONFIRMATION: Valid proposal
    AWAITING_CONFIRMATION --> CONTACTED: Reject / change
    AWAITING_CONFIRMATION --> PENDING_WRITE: Explicit confirmation
    PENDING_WRITE --> RESOLVED: Carrier success
    PENDING_WRITE --> PENDING_WRITE: Unknown result / same key
    PENDING_WRITE --> HUMAN: Permanent rejection
    CONTACTED --> HUMAN: No reply after reminder / escalation
    AWAITING_CONFIRMATION --> HUMAN: Human takeover
    HUMAN --> CONTACTED: Authorized resume
    CONTACTED --> CLOSED: Abuse / end politely
    CONTACTED --> OPTED_OUT: STOP
    AWAITING_CONFIRMATION --> OPTED_OUT: STOP
    HUMAN --> OPTED_OUT: STOP
    PENDING_WRITE --> OPTED_OUT: STOP
```

STOP has priority over normal state checks. It is stored locally before the carrier attempt; the customer fingerprint suppresses subsequent outreach for that tenant. A confirmed or uncertain prior action cannot be undone automatically.

## 3. Data model

- `conversations`: UUID primary key, unique tenant/NDR dedupe hash, encrypted JSON payload. Contains status, messages, operations, event timeline, configuration-relevant brand/language, carrier status and measured model tokens. One operation ID is persisted before the HTTP write.
- `optouts`: tenant-keyed HMAC fingerprint of normalized phone. Does not store raw phone. Cross-tenant fingerprints are distinct.

SQLite is convenient for local development; PostgreSQL with connection pooling avoids loss from an ephemeral web container. Persistence and process-local striped locks provide single-process pilot correctness, not multi-replica transaction isolation.

## 4. Write consistency example

```mermaid
sequenceDiagram
    participant C as Customer
    participant A as Agent
    participant DB as Persistent store
    participant T as TMS
    C->>A: Confirm proposed delivery slot
    A->>DB: Save operation UUID + payload
    A->>T: POST reattempt + Idempotency-Key
    T->>T: Commit once
    Note over A,T: Response lost
    A->>T: Retry same UUID and payload
    T-->>A: Deduplicated response
    A->>DB: Record confirmed update
    A-->>C: Confirm updated delivery
```

Uncertain outcomes remain pending until acknowledgement. A permanent rejection is not blindly retried. A carrier write may succeed before a subsequent STOP; do not claim that the prior operation was cancelled.

## 5. Metrics definitions

- Contacted = opening message present in the pilot web chat; does not prove customer read it.
- Resolved = local state after confirmed carrier action; RTO is included as resolution but not rescue.
- Candidate = confirmed address update, prepaid initiation or reattempt. Verified deliveries = candidates with a carrier-delivered status observed through manual or bounded background refresh. RTO_CONFIRMED means a return decision accepted by the carrier, not necessarily a physically returned parcel.
- Verified rescue percentage = delivered / candidates only when all candidates have carrier-terminal status. This is a proxy, not counterfactual attribution.
- Median/mean/p95 resolution = case creation to verified write completion, for resolved cases.
- Tracked cost = model input/output usage × explicitly configured INR rates. Unknown provider failure or missing price leaves cost unavailable. Hosting, labor, and telecom cost are excluded.

## 6. Pilot boundaries

No production WhatsApp onboarding, no payment credentials, no fake resolution, no refunds/discounts, no unsolicited calls. The model can never approve an action. Template language, local validation and explicit consent remain authoritative. Access is pilot-level token auth; use production customer authentication and role-based access before handling actual customer data.

## 7. Operational follow-through

A read-only worker scans the configured operator tenant for confirmed recovery actions still awaiting a terminal outcome. Every two minutes it checks at most five due cases, sharing the carrier limiter; each case is eligible again after 30 minutes. Failed reads record a timeline event and cooldown without changing the confirmed action. Evaluator tenants are excluded. The console requests summary-only rows for unselected cases to reduce payload size while retaining server-computed pilot metrics; selecting a case fetches its complete history.
