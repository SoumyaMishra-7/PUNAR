# PUNAR — Architecture & engineering decisions

> **Scope:** Five-day forward-deployed engineering pilot for Dellivery's NDR recovery workflow. The carrier TMS is the source of shipment truth; PUNAR supplies customer communication, safe decision orchestration, and operations visibility. This describes the implemented pilot, not a proposed production platform.

## 1. System architecture

```mermaid
flowchart LR
    Visitor["Public visitor"] --> V["Vercel: static homepage and simulated preview"]
    V -->|Guest demo or sign in| UI["Render: login and operations console"]
    Operator["Verified operator or owner"] --> UI
    UI <-->|Same-origin session cookie| API["FastAPI on Render"]
    Customer["Customer web chat"] <-->|Signed case capability| API
    Judge["Automated evaluator"] <-->|Dedicated sandbox key and conversation ID| API
    API <-->|Server-side identity exchange| FB["Firebase Authentication"]
    API --> O["Conversation orchestrator and policy"]
    O -->|Masked vocabulary only| LLM["Optional Gemini or OpenAI model"]
    LLM -->|Validated interpretation| O
    O <-->|Encrypted conversation and operation journal| DB[("PostgreSQL; SQLite locally")]
    API <-->|Memberships, hashed sessions and grants| DB
    Poll["Poller, reminder sweep, read-back worker"] <--> O
    O <-->|Paginated reads and confirmed writes| TC["TMS client: retry, limiter, idempotency"]
    TC <-->|Sandbox API| TMS["Dellivery TMS"]
    O <-->|Isolated synthetic cases| SIM["DemoTMS"]
```

**Deployment:** Vercel serves only the public homepage and branding assets; operational links resolve to Render so login, cookies, chat, API and persistence stay on the same origin. Render runs one FastAPI process, with a managed PostgreSQL database; SQLite is the local alternative. No backend credentials are needed by Vercel.

| Component | Implementation | Responsibility |
| --- | --- | --- |
| Ingestion and orchestration | [`punar/main.py`](punar/main.py) | Paginated NDR polling, tenant/NDR deduplication, conversation state, proposals, confirmations, execution and background reconciliation. |
| Carrier boundary | [`punar/tms.py`](punar/tms.py) | Authenticated sandbox requests, 30 requests per minute per key (including retries), up to five attempts, exponential backoff with jitter and numeric Retry-After, stable Idempotency-Key on writes. |
| Conversation decision | [`punar/agent.py`](punar/agent.py), [`punar/quick.py`](punar/quick.py), [`punar/policy.py`](punar/policy.py) | English, Hinglish, Hindi and Tamil; deterministic extraction, structured guided replies, dates/slots, address/pincode validation, brand-level allowed actions and language settings. |
| Optional interpretation | [`punar/llm.py`](punar/llm.py) | Privacy-filtered vocabulary projection, bounded provider call, schema-checked intent; rules fall back on provider failure. Model has no write or authorization authority. |
| Identity and isolation | [`punar/auth.py`](punar/auth.py), [`punar/main.py`](punar/main.py) | Server-side Firebase identity, local session and workspace authorization, expiring customer capabilities and evaluator grants. |
| Customer and operations UIs | [`punar/chat.html`](punar/chat.html), [`punar/index.html`](punar/index.html), [`punar/login.html`](punar/login.html) | Localized customer chat, live queue, filters, audit history, takeover, human replies, resume and carrier read-back. |
| Public simulation | [`punar/home.html`](punar/home.html), [`punar/demo.py`](punar/demo.py) | Static homepage preview and isolated guest workspace with synthetic shipments; no real carrier writes or paid model calls. |
| Evidence and optional voice | [`punar/metrics.py`](punar/metrics.py), [`punar/voice.py`](punar/voice.py) | Honest outcome/cost denominators and consent-gated verified test-number voice adapter; live voice call not verified. |

## 2. End-to-end NDR lifecycle

1. The poller reads paginated open NDRs from the configured pilot tenant and deduplicates them using the tenant key and NDR identifier.
2. The orchestrator opens a localized conversation based on the failure reason, stored language and brand policy. Each customer may change language without confirming an operation.
3. The agent collects a structured proposal through free text or revision-checked quick replies. Date/slot, address completeness and pincode serviceability are validated as applicable. The LLM may help interpret ambiguous language, but cannot invent an address, approve a proposal or execute a TMS update.
4. A separate explicit customer confirmation is required for a validated delivery action. The orchestrator persists an operation ID and the exact payload before attempting the carrier write.
5. Only a carrier-acknowledged result becomes a confirmed resolution; uncertain writes remain pending and a permanent rejection is escalated. The operator can inspect the timeline and verify later carrier outcomes.
6. A background sweep sends one reminder, then escalates unanswered cases, and reconciles pending operations. STOP takes precedence, suppresses later outreach for the same tenant/customer fingerprint, and cancels local pending delivery retries; it cannot undo a previously committed carrier action.

```mermaid
stateDiagram-v2
    [*] --> CONTACTED
    CONTACTED --> AWAITING_CONFIRMATION: Valid proposal
    AWAITING_CONFIRMATION --> CONTACTED: Change or reject proposal
    AWAITING_CONFIRMATION --> PENDING_WRITE: Explicit confirmation
    PENDING_WRITE --> RESOLVED: Carrier acknowledges write
    PENDING_WRITE --> PENDING_WRITE: Unknown result / same operation ID
    PENDING_WRITE --> HUMAN: Definitive rejection
    CONTACTED --> HUMAN: Escalation or takeover
    AWAITING_CONFIRMATION --> HUMAN: Escalation or takeover
    HUMAN --> CONTACTED: Authorized resume
    CONTACTED --> CLOSED: Abuse or polite close
    CONTACTED --> OPTED_OUT: STOP
    AWAITING_CONFIRMATION --> OPTED_OUT: STOP
    PENDING_WRITE --> OPTED_OUT: STOP
    HUMAN --> OPTED_OUT: STOP
```

Ordinary delivery actions cannot be executed by a model alone. Explicit STOP is an immediate safety exception, not a delivery proposal requiring further confirmation.

## 3. Actual database model

The schema below is derived from `initialize()` in [`punar/main.py`](punar/main.py) and `init()` in [`punar/auth.py`](punar/auth.py). The PostgreSQL adapter maps SQLite `BLOB` to PostgreSQL `BYTEA`. All six tables are created on startup.

| Table | Physical columns | Purpose |
| --- | --- | --- |
| `conversations` | `id TEXT PRIMARY KEY`, `dedupe TEXT UNIQUE`, `data BLOB/BYTEA NOT NULL` | UUID identity, SHA-256 tenant/NDR deduplication key, Fernet-encrypted conversation document. |
| `optouts` | `fingerprint TEXT PRIMARY KEY` | Tenant-keyed HMAC of normalized phone; does not persist the raw phone in this table. |
| `workspace_members` | `uid TEXT PRIMARY KEY`, `email TEXT NOT NULL`, `workspace TEXT NOT NULL`, `role TEXT NOT NULL` | Firebase user identity, normalized email, authorized workspace and admin/operator role. |
| `web_sessions` | `token_hash TEXT PRIMARY KEY`, `uid TEXT NOT NULL`, `workspace TEXT NOT NULL`, `role TEXT NOT NULL`, `expires BIGINT NOT NULL` | SHA-256 hash of opaque session token, authorization context and expiry (Unix seconds). Guest sessions do not require a membership row. |
| `workspace_invites` | `token_hash TEXT PRIMARY KEY`, `workspace TEXT NOT NULL`, `email TEXT NOT NULL`, `expires BIGINT NOT NULL` | Hashed, expiring, single-use invitation bound to a workspace and intended verified email. |
| `eval_grants` | `cid TEXT PRIMARY KEY` | Application-level grant for an evaluator-created conversation ID. |

The encrypted conversation record contains the tenant API key, AWB, NDR reason, brand, locale/language preference, status, timestamps, opt-out fingerprint, messages, audit events, pending validated proposal, operation journal with stable IDs and exact payloads, carrier outcome and configured model usage/cost information. Messages, proposals and operations are embedded documents, **not separate SQL tables**. The encryption key is deployment-owned and must stay stable across restarts; if an existing encrypted record cannot be decrypted, startup fails instead of silently losing data.

Logical relationships: signed-in sessions are rechecked against membership; invitations create operator memberships; guest workspaces use their own synthetic tenant key; evaluator grants refer to conversation IDs; opt-out fingerprints are associated with encrypted conversation state. These associations are enforced in application logic, not declared foreign-key constraints. Tenant scoping is checked after loading the encrypted records; the pilot is not designed for high-volume indexed tenant queries.

## 4. Firebase authentication and access boundaries

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI auth
    participant F as Firebase Identity Toolkit
    participant D as PostgreSQL
    B->>A: POST login with email and password
    A->>F: signInWithPassword and account lookup over HTTPS
    F-->>A: Provider identity and verified email
    A->>A: Verify configured project audience and issuer
    A->>D: Resolve owner, existing membership or invite
    A->>D: Save token hash, workspace, role and expiry
    A-->>B: Secure HttpOnly SameSite=Strict opaque cookie
    B->>A: Same-origin operations request
    A->>D: Check token hash, expiry and current membership
    A->>A: Scope requested case to the workspace tenant
    A-->>B: Authorized operations response
```

| Access path | Authentication and authorization |
| --- | --- |
| Pilot administrator | Firebase verified email must match the configured `PUNAR_OWNER_EMAIL`; the configured dedicated TMS tenant is accessible only to that owner or an authorized invited operator. |
| Operator | Email-bound invitation, expiring after 24 hours and consumed once, creates an operator role. Only admins invite, list or remove team members; removal revokes local sessions. |
| Self-registered account | Firebase email verification is required; a new organization gets a separate simulated workspace, not access to the pilot TMS. |
| Public guest | No Firebase login required: a random guest ID and one-hour session, three seeded synthetic cases; guest cases expire after 24 hours. Other organizations cannot inspect this workspace. |
| Customer | One-hour HMAC-signed, case-specific bearer capability, placed in a URL fragment and submitted as `X-Chat-Token`. A bare case UUID is insufficient. |
| Evaluator | `EVAL_ENABLED=true` exposes the two exact assessment hooks. The start hook requires a separate sandbox TMS key, rejects the configured pilot key by default, and registers an `eval_grants` row. The follow-up hook checks that grant; no Firebase or ops token is required. |

Firebase is used **only for identity**; the app uses the provider's HTTPS REST exchange and account lookup, checks audience/issuer and requires a verified email. It does not persist passwords or send Firebase ID/refresh tokens to the browser. PUNAR issues its own opaque `__Host-punar_session` cookie (Secure, HttpOnly, SameSite=Strict), stores only its hash, and rechecks expiry, role and current membership on each operations request. Account sessions last eight hours; logout and membership removal revoke local sessions. State-changing browser requests enforce same-origin checks. Provider keys and encryption secrets remain server-side; `ALLOW_LEGACY_OPS_TOKEN=false` is the default. See [security setup](docs/security.md) for configuring Firebase and the pilot security limitations.

## 5. Reliability: lost-response case

```mermaid
sequenceDiagram
    participant C as Customer
    participant A as Agent policy
    participant D as Encrypted database
    participant T as TMS
    C->>A: Confirm validated delivery slot
    A->>D: Persist exact payload and UUID as pending
    A->>T: POST reattempt with Idempotency-Key
    T->>T: Commit once
    Note over A,T: Response is lost
    A->>T: Retry identical payload with identical key
    T-->>A: Idempotent acknowledgement
    A->>D: Mark operation successful and case resolved
    A-->>C: Confirm the carrier update
```

The TMS client's bounded retries obey the per-key rolling limiter and retain the same operation ID. If the first retry budget is exhausted, the operation persists as pending; the background sweep can recover with the same ID after a restart. Definitive 4xx rejects (except 429) are not retried blindly. A process-local striped lock keyed by customer fingerprint or case ID serializes conflicting actions, and an ingestion lock protects deduplication in this single process. This is **idempotent carrier-side execution conditional on the TMS honoring its contract**, not a distributed exactly-once claim. See [failure regression tests](tests/test_failures.py) and [pilot integration tests](tests/test_pilot.py).

## 6. Engineering trade-offs

| Decision | Benefit for this five-day pilot | Limitation and production next step |
| --- | --- | --- |
| Deterministic state machine + optional constrained LLM | Explicit validation/consent, auditable decisions, graceful model fallback and controlled cost. | Less flexible for novel phrasing; measure held-out scenario accuracy and improve escalation before expanding model coverage. |
| Polling with pagination rather than webhook-only ingestion | Simple integration with the supplied TMS and reconciliation after missed events. | Poll latency and API usage; add signed webhook ingestion plus periodic reconciliation when production events become available. |
| Stable persisted operation IDs and carrier idempotency rather than blind retry | Survives response loss and restart without issuing a new reschedule identifier. | Requires TMS deduplication guarantees; monitor pending-operation age and provide manual recovery when the carrier cannot confirm. |
| Single FastAPI process, in-process scheduler and rate limiter | Small deployable footprint, simpler locks and fast iteration within the challenge. | No multi-instance locking, durable job queue or distributed rate limiting. Move to a persistent work queue, transactional operation journal and shared coordination before scaling. |
| Encrypted document in relational storage | Keeps messages and action history together, limits exposure of customer/tenant data and preserves persistence on managed PostgreSQL. | Whole-row decryption and scans limit reporting performance; move to protected tenant indexes, normalized metadata, retention controls and managed key rotation. |
| Firebase identity + opaque local server sessions | Managed password and email verification without exposing provider tokens to the frontend; local role/workspace enforcement. | Pilot-grade membership, no upstream session revocation polling or MFA/SSO integration; add enterprise identity and lifecycle controls. |
| Separate Vercel frontend / Render backend | Fast public landing page; secure same-origin operational workflows on Render; no secrets in static build. | Free-tier cold starts and expiry risk; use a paid monitored deployment and managed database lifecycle for a real SLA. |
| Separate preview, guest simulation and independent evaluator tenants | A judge can explore without credentials or risk to the dedicated pilot tenant; evaluator checks actual sandbox write-back separately. | Simulated outcomes are not real recovery outcomes; measure live results in a consented pilot. |

## 7. Operational monitoring and metrics

- **Contacted** is an opening chat generated, not proof that a customer read it; **resolved** is a carrier-confirmed action, including confirmed return decisions. Neither means delivered.
- **Recovery candidate** is a confirmed address update, reattempt or prepaid initiation. A prepaid initiation is PREPAID_PENDING, not a completed payment. Verified delivery/rescue and RTO/reattempt metrics use observed carrier outcomes and require the relevant terminal denominators; they are pilot proxies, not causal attribution.
- A read-only carrier worker checks up to five due confirmed candidates every two minutes for the configured pilot tenant only, with a 30-minute per-case cooldown and shared 30-rpm TMS limiter. A read failure records an audit event and does not change the confirmed action. Evaluator tenants are excluded.
- Operational views show response rate, median/p95 resolution, human queue, pending writes and potential freight exposure. Estimated exposure is not realized savings. Configured model token costs are tracked where pricing/usage is known; hosting, human labor and telecom are excluded, and unknown costs stay unavailable.
- Public [health endpoint](https://punar-delivery-recovery-8erg.onrender.com/health) reports database/encryption and configured model-probe readiness, not a production uptime guarantee.

## 8. Public contract and verification

- `POST /api/eval/conversations` — request `{"awb":"SANDBOX_AWB","tms_api_key":"SANDBOX_KEY"}`; returns `{"conversation_id":"UUID","messages":[{"text":"..."}]}`.
- `POST /api/eval/conversations/{id}/messages` — request `{"text":"..."}`; returns `{"messages":[{"text":"..."}]}`. The implementation's internal path parameter is named `cid`; the concrete URL and JSON fields are unchanged.
- Preserve these hooks and enable the evaluator flag for judging. No endpoint or tool implementation was changed by this documentation update.
- [Test evidence](docs/testing.md), [discovery](docs/discovery.md), [submission walkthrough](docs/submission.md), [operations runbook](docs/runbook.md), and [CI workflow](.github/workflows/ci.yml) explain how to reproduce checks and their limitations. Supplied-corpus replay is not independent held-out accuracy; recorded sandbox writes are not real deliveries. Production WhatsApp onboarding, live payments, unsolicited voice calls and refunds/discounts remain out of scope.
