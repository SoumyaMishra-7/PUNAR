# PUNAR — Delivery recovery, without duplicate actions

**A multilingual, privacy-aware NDR recovery pilot for Dellivery.**

PUNAR turns failed cash-on-delivery attempts into customer conversations, validates explicit customer decisions, and writes the outcome back to the existing carrier TMS. Operations can monitor cases, take over a conversation, and verify actual delivery status.

[Public frontend (Vercel)](https://punar-nine.vercel.app/) · [Try without login](https://punar-delivery-recovery-8erg.onrender.com/login?demo=1) · [Operations console](https://punar-delivery-recovery-8erg.onrender.com/ops) · [Submission guide](docs/submission.md)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-persistence-4169E1?logo=postgresql&logoColor=white)
![CI](https://github.com/SoumyaMishra-7/PUNAR/actions/workflows/ci.yml/badge.svg)

## Live demo & evaluator entry points

| Entry point | URL | Access |
| --- | --- | --- |
| **Public frontend / homepage (Vercel)** | [Open PUNAR](https://punar-nine.vercel.app/) | Public; animated delivery journey and simulated multilingual chat |
| Render homepage fallback | [Open original homepage](https://punar-delivery-recovery-8erg.onrender.com/) | Public |
| **Interactive operations demo** | [Launch guest workspace](https://punar-delivery-recovery-8erg.onrender.com/login?demo=1) | No signup, password or operations API token required |
| Pilot operations console | [Open console](https://punar-delivery-recovery-8erg.onrender.com/ops) | Firebase-authenticated pilot owner or authorized team member |
| API documentation | [OpenAPI / Swagger](https://punar-delivery-recovery-8erg.onrender.com/docs) | Public schema |
| Health check | [Health endpoint](https://punar-delivery-recovery-8erg.onrender.com/health) | Public |
| Evaluator base URL | `https://punar-delivery-recovery-8erg.onrender.com` | Evaluator supplies its own sandbox API key to the start hook |

Vercel serves the public homepage from this repository. Render continues to host FastAPI, PostgreSQL-backed operations, authentication, customer chat and evaluator endpoints. The Vercel homepage links to Render for operational workflows to preserve secure same-origin sessions. The public guest workspace is isolated from the dedicated pilot tenant: a visitor can exercise simulated cases without accessing private customer data or triggering authentic carrier writes. The homepage preview is also simulated. **Real TMS assessment uses the evaluator hooks below or an authorized pilot session.** Never share the owner credentials, carrier keys or model keys.

### Three-minute walkthrough

1. Open the public homepage and change language in the interactive chat. Pick a slot and confirm.
2. Launch the guest workspace. Explore Overview, filter Shipments, open a case, review its timeline and test human takeover.
3. For authentic sandbox verification, the evaluator uses its own AWB and TMS key; the authorized pilot owner can separately create a sandbox NDR and demonstrate carrier read-back.
4. Review the reliability tests and explain why a scheduled reattempt is not a delivered shipment.

For the full walkthrough, wrong-reschedule role play, rollout measurements and deployment checklist, see [submission guide](docs/submission.md), [discovery](docs/discovery.md), [architecture](ARCHITECTURE.md), [test evidence](docs/testing.md) and [runbook](docs/runbook.md).

## Problem and objective

Dellivery ships for 2,000 D2C brands. About 18% of COD orders fail on the first attempt. The supplied client brief estimates ₹150–200 per resulting return-to-origin (RTO). A manual NDR desk reaches approximately 35% of customers. The pilot aims to make outreach faster and reduce unnecessary returns — not to replace the transport system or guarantee delivery.

The supplied 2,000 events contain 757 unreachable, 462 address issues, 270 future delivery requests, 266 refusals and 245 COD-not-ready cases. These are pilot inputs, not measured outcomes.

## What works

| Capability | Implementation |
| --- | --- |
| Ingestion | Paginated NDR polling, per-tenant deduplication |
| Recovery agent | English, Hinglish, native Hindi and Tamil; guarded optional Gemini/OpenAI interpretation |
| Customer actions | Reattempt, address + landmark and pincode validation, prepaid initiation, refusal/RTO, STOP |
| Safe writes | Stable persisted idempotency key, retries, rate limiting, confirmation, failure recovery |
| Customer channel | Responsive, WhatsApp-style web chat with explicit opt-out; capability URL |
| Operations | Live refresh, search/filter/pagination, chat timeline, takeover, human reply, resume, carrier-status check, create sandbox NDR |
| Policy | Brand-specific allowed actions, languages and greeting tone |
| Metrics | Contacted, resolved, pending writes, escalation, median/average resolution, verified delivery proxy, terminal RTO and reattempt success, potential freight exposure, cost coverage and provider diagnostics |
| Evaluation | Exact evaluator routes; offline intent and complete conversation replay; automated tests |
| Optional bonus | Pincode serviceability; native Hindi/Tamil; opt-in outbound Twilio **test** call to a verified number |

## Challenge acceptance checklist

| Rubric | Points | Implementation / evidence | Boundary |
| --- | ---: | --- | --- |
| M1 — Discovery and scoping | 10 | [Discovery note](docs/discovery.md): workflow, users, scope, measurable targets and risks | Targets, not achieved business lift |
| M2 — TMS integration | 15 | [TMS client](punar/tms.py), [failure tests](tests/test_failures.py): 30 rpm per key, pagination, retries, backoff and stable operation IDs | Single-process pilot |
| M3 — Conversation agent | 20 | [Agent](punar/agent.py), [guided choices](punar/quick.py), [LLM adapter](punar/llm.py): five NDR reasons, four languages, confirm, reminder, refusal/abuse close, free text and opt-out | Supplied replay is not a held-out test |
| M4 — Write-back and timeline | 15 | [Orchestrator](punar/main.py): persisted pending operations, carrier-confirmed outcome, reconciliation, timeline | A write-back is not verified delivery |
| M5 — Operations console | 15 | [Dashboard](punar/index.html): live queue, filters, conversations, takeover, metrics and carrier status | Authenticated pilot or isolated demo |
| M6 — Safety | 10 | [Security](docs/security.md), [LLM privacy tests](tests/test_llm.py): privacy-filtered prompts, encryption, STOP, no refund/discount promises | Production consent/retention controls remain future work |
| Engineering | 15 | [CI](.github/workflows/ci.yml), [test evidence](docs/testing.md), [Render blueprint](render.yaml), public repository and documented evaluator routes | Free-tier availability limits |
| G1 — Evaluation and cost | Extra | [Intent replay](scripts/evaluate.py), [full-flow replay](scripts/evaluate_flow.py), [metrics](punar/metrics.py) | Cost per verified rescue unavailable until eligible actual outcomes and costs exist |
| G2 — Brand configuration | Extra | [Brand policies](punar/policy.py): permitted actions, tone and languages | Pilot config |
| Bonus — Pincode and native scripts | Bonus | TMS serviceability validation; Hindi and Tamil scripts | Tested in sandbox/replay |
| Bonus — Outbound voice | Bonus | [Consent-gated test adapter](punar/voice.py) | Live Twilio call not verified; not claimed as a working live bonus |

The mandatory rubric totals 100 points, with good-to-have and bonus features judged separately under the provided brief. This is a requirements-to-evidence map, not a self-awarded score.

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the complete system diagram, actual database schema, Firebase authentication and workspace boundaries, and engineering trade-offs.

```mermaid
flowchart LR
    TMS["Dellivery TMS"] -->|Poll NDR pages| Client["Rate-limited TMS client"]
    Client --> Orch["Conversation orchestrator"]
    Customer["Customer web chat"] <-->|Messages| Orch
    Orch --> Rules["Policy / state machine"]
    Rules -->|Privacy-filtered terms| LLM["Optional LLM"]
    LLM -->|Validated structured intent| Rules
    Rules -->|Explicit confirmed action| Write["Persist operation ID"]
    Write -->|Idempotent write / retry| Client
    Client -->|Carrier update| TMS
    Orch <--> DB[("Encrypted state / PostgreSQL")]
    Write <--> DB
    DB <--> Ops["Operations console"]
    Orch -->|No reply + consent| Voice["Optional test voice call"]
```

**Key design choice:** LLMs may interpret ambiguous requests; the deterministic policy owns confirmation, allowed actions, safety and execution. No raw customer messages, addresses, phone numbers or keys are sent to the LLM. Only a constrained vocabulary projection is transmitted. Customer data and TMS keys are encrypted at rest with a deployment-owned key.

## Reliability: response lost after a successful carrier write

1. Validate the customer-confirmed action, then persist the exact payload and a UUID operation ID.
2. Send the request with that UUID as `Idempotency-Key`.
3. On timeout, 429 or transient server error, retry with the **same key** and exponential backoff.
4. If the retry budget is exhausted, keep the operation pending for reconciliation, not resolved.
5. Confirm to the customer only after the carrier acknowledges success. Permanent rejects go to operations.
6. STOP prevents further outreach and cancels local retries that were not verified; it cannot undo a carrier write that already succeeded.

The pilot intentionally runs one application process. Multiple replicas would require distributed locking/rate limiting and a durable job queue.

## Quick start (local)

Prerequisites: Python 3.11+; a dedicated sandbox tenant key for real carrier interactions.

```bash
git clone https://github.com/SoumyaMishra-7/PUNAR.git
cd PUNAR
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DATA_KEY=$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
export ALLOW_LEGACY_OPS_TOKEN=false
export EVAL_ENABLED=true
# Set TMS_API_KEY securely using your sandbox key.
uvicorn punar.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Windows PowerShell: activate with `.venv\Scripts\Activate.ps1`; set environment variables with `$env:NAME = "value"`. Save the generated DATA_KEY securely so you do not lose access to encrypted conversations after a restart. Use `.env.example` as a variable reference; this app reads process environment variables, not .env automatically.

Open <http://localhost:8000/login> to sign in or try a private guest simulation. HTTPS is required for deployed session cookies. An authenticated pilot owner can create real sandbox cases and generate expiring customer links. API documentation: <http://localhost:8000/docs>. Health: <http://localhost:8000/health>.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `TMS_API_KEY` | Dedicated sandbox tenant; enables polling and operator sandbox case creation |
| `FIREBASE_WEB_API_KEY`, `FIREBASE_PROJECT_ID` | Server-side Firebase email/password REST provider; set in Render, never embed in HTML |
| `PUNAR_OWNER_EMAIL` | Verified Firebase email allowed to administer the existing pilot tenant |
| `ALLOW_LEGACY_OPS_TOKEN` | Off by default; local legacy test automation only |
| `DATA_KEY` | Stable encryption key; required for durable state |
| `DATABASE_URL` | PostgreSQL connection; otherwise use local SQLite |
| `EVAL_ENABLED` | Enable exact assessment endpoints; disable outside assessment |
| `LLM_PROVIDER` / `LLM_MODEL` | Optional provider (gemini/openai) and available model ID |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | Matching provider credential; absent → deterministic fallback |
| `BRAND_POLICIES_JSON` | Optional brand policies; example in .env.example |
| `LLM_INPUT_INR_PER_MILLION` / `LLM_OUTPUT_INR_PER_MILLION` | Optional configured model pricing; unknown cost stays unavailable |
| `REMINDER_SECONDS` / `ESCALATE_SECONDS` | One reminder, then no-reply handoff; default 1800 each |
| `VOICE_ENABLED` and Twilio variables | Optional consented verified **test** phone only; off by default |

Never commit credentials, raw pilot data, or a real customer dataset.

## Customer chat: guided quick replies

The existing customer chat offers localized English, Hinglish, Hindi and Tamil buttons based on the NDR reason and brand policy. Customers can choose a date and morning/afternoon/evening, enter a corrected address and landmark, request prepaid payment, return the parcel or reach support. Free-text remains available, including Indian day-first dates (e.g. `24/12/26`), ISO dates and month names.

- A persistent language selector offers English, Hindi, Hinglish and Tamil (subject to brand policy). Auto mode starts with TMS preference and uses conservative script/keyword detection; ambiguous-input hints invite explicit selection. A manual preference locks the reply language until Auto is selected again. Pending carrier actions survive a language switch, and changing language never confirms or writes a carrier action.
- Human takeover disables guided actions immediately; the customer can continue sending messages to the operator.
- Dates are generated in India Standard Time: today through three days ahead, excluding Sundays. The carrier still validates the write.
- Guided actions use the existing proposal/validation workflow; a separate confirmation is mandatory. The server rejects stale, forged or policy-disallowed choices. Address serviceability is checked before confirmation.
- `GET /api/chat/{cid}` includes localized controls; `POST /api/chat/{cid}/choices` accepts a choice and its current revision. No changes to the evaluator routes or their text-only response.
- Provider failures fall back to deterministic parsing; a human takeover remains authoritative. Chat shows the pending carrier or operations review state without claiming an unconfirmed write.

## Assessment API contract

**Base URL:** `https://punar-delivery-recovery-8erg.onrender.com`. Set `EVAL_ENABLED=true` for assessment (the deployment blueprint enables it). These two public test hooks are separate from Firebase operations authentication. The evaluator provides its own dedicated sandbox tenant key; no operations token is needed. Do not use production keys or commit secrets.

Start from the TMS by AWB (key supplied by the evaluator):

```http
POST /api/eval/conversations
Content-Type: application/json

{"awb":"SANDBOX_AWB","tms_api_key":"SANDBOX_KEY"}
```

```json
{"conversation_id":"UUID","messages":[{"text":"We missed your delivery. Which day and slot works for you?"}]}
```

```http
POST /api/eval/conversations/{conversation_id}/messages
Content-Type: application/json

{"text":"Tomorrow evening please"}
```

Example successful response shape (message text varies by scenario):

```json
{"messages":[{"text":"Please confirm the requested delivery slot."}]}
```

The response is always a messages array when successful. The next explicit confirmation completes the carrier write synchronously when available, or returns an honest pending/reconciliation response. A prepaid initiation returns **PREPAID_PENDING**, not paid. The evaluator routes require EVAL_ENABLED=true.

## Testing and evidence

```bash
python -m unittest discover -s tests -v
python -m scripts.evaluate /path/to/sample_conversations.jsonl
python -m scripts.evaluate_flow /path/to/sample_conversations.jsonl
# Real sandbox only: creates five fresh NDRs and makes carrier writes.
python -m scripts.smoke_tms
```

| Check | Recorded development result |
| --- | --- |
| Automated tests | 69 run: 68 passed locally; 1 optional PostgreSQL integration skipped locally (24 December 2026); PostgreSQL configured in CI |
| Latest verified release CI | [GitHub Actions successful for release `9500412`](https://github.com/SoumyaMishra-7/PUNAR/actions/runs/51636454403) (24 December 2026 audit) |
| Supplied intent labels | 300/300 matches |
| Supplied state-machine replay | 300/300 against simulated TMS (EN 94, Hinglish 88, HI 69, TA 49) |
| Live sandbox outcomes | Reschedule, address, prepaid initiation, RTO and STOP verified again in final development smoke run |

Desktop release smoke checks verified the simulated chat, language-switch confirmation, reset, navigation, evidence counters and FAQ. Mobile visual validation remains pending; a Tamil glyph-rendering issue was observed in one message in the test browser.

The supplied examples informed implementation — they are not independent test data, and these results are not a hidden-test score or a production success rate. See [testing notes](docs/testing.md) for evidence and limitations.

## AI Usage Log — development and verification

AI assistance was used openly as an engineering accelerator during the five-day pilot. ChatGPT/Codex helped draft, implement, refactor and debug parts of the application, generate regression tests, and review architecture, security and deployment documentation. This is a retrospective log grouped by engineering workstream, not an invented timestamped prompt transcript. The repository and reproducible checks are the source of truth for what actually works.

| Workstream | How AI was used | Acceptance evidence / engineering control |
| --- | --- | --- |
| Discovery and system design | Helped organize the client brief and sample NDR/conversation patterns, explore scope, and compare integration and persistence options. | [Discovery note](docs/discovery.md) and [architecture decisions](ARCHITECTURE.md) separate client targets from measured outcomes. |
| Integration and reliability | Assisted with drafting and refining TMS adapter, retry/backoff, rate limiting, stable operation IDs and recovery from lost write responses. | [TMS implementation](punar/tms.py), [orchestrator](punar/main.py), [failure tests](tests/test_failures.py); explicit payload persistence and the same idempotency key are independently observable in code/test behavior. |
| Conversation and safety | Assisted multilingual intent/response scaffolding, confirmation state transitions, date/pincode validation and provider failure fallbacks; iterated on observed edge cases. | [Agent](punar/agent.py), [policy](punar/policy.py), [model adapter](punar/llm.py), [pilot tests](tests/test_pilot.py) and [privacy tests](tests/test_llm.py); deterministic validation and customer confirmation remain authoritative. |
| Operations, auth and deployment | Assisted UI implementation, guest isolation, Firebase/session design, documentation and Render/Vercel deployment troubleshooting. | [Auth](punar/auth.py), [auth tests](tests/test_auth.py), [deployment blueprint](render.yaml), [Vercel config](vercel.json), and the public guest demo. |
| Verification and review | Assisted test-case design, debugging, corpus replay scripts, code review and submission audit. | [Testing evidence](docs/testing.md) records 69 local tests (68 passed, one optional PostgreSQL check skipped locally), successful CI with PostgreSQL, 300/300 supplied-case replay and five sandbox outcomes. The 24 December submission audit additionally verified public page/guest access, backend health and non-mutating evaluator validation responses. |

**Engineering accountability:** AI suggestions and generated code are not evidence by themselves. Acceptance is based on the committed implementation, explicit requirements, automated regression tests, CI, sandbox carrier confirmations, and documented limitations. The supplied 300 conversations informed development; their replay is not independent model accuracy or a production delivery-success claim. Unverified features (such as a live Twilio call) remain identified as unverified. No fabricated benchmark, fabricated commit dates, or claims of unaided authorship are made.

**Development AI vs. runtime AI:** ChatGPT/Codex was used during development. In the application itself, the optional Gemini/OpenAI adapter interprets a privacy-filtered vocabulary and returns constrained, schema-validated intent. Raw customer messages, addresses, phone numbers and TMS credentials are not sent to that adapter. The model cannot authorize a shipment mutation; the deterministic state machine, brand policy, validation and confirmed customer choice control execution. Provider errors fall back to local rules. See [architecture](ARCHITECTURE.md) and [testing](docs/testing.md).

## Deploy

**Public frontend (Vercel):** import this GitHub repository, keep the root directory at the repository root, and use the versioned `vercel.json` configuration (Other framework, `node scripts/build_vercel.mjs`, output `dist-vercel`). Production is linked to `main`. No backend secrets or database credentials are required on Vercel; the build copies only the public homepage and branding assets. The existing Render service remains the evaluator base URL and hosts the authenticated application.

**Backend (Render):** [Open the Render Blueprint](https://dashboard.render.com/blueprint/new?repo=https://github.com/SoumyaMishra-7/PUNAR). It defines a free web service and free PostgreSQL in Singapore; Render generates the encryption key; the legacy operations token is disabled by default. Supply a dedicated TMS sandbox key and optionally Gemini credentials through the Render Environment page. The database provides persistent conversation state across service restarts. Render free web service may sleep; free Postgres expires after 30 days. Health monitoring can report availability but is not an uptime SLA. See the [runbook](docs/runbook.md).

## Operator evidence

The impact panel reports reply rate, p95 resolution, and RTO/reattempt success among carrier-terminal outcomes. A scheduled or prepaid-pending status is not a verified rescue. The read-only worker checks up to five due recovery candidates every two minutes, with a 30-minute per-case cooldown and the same 30 rpm limiter; it never writes a carrier action. The queue requests compact rows and only the selected case’s full history. INR 150–200 per recovery candidate is potential freight exposure, not realized savings. The diagnostic panel reports provider probe status, process-local request counts and voice configuration. Unknown costs/denominators remain unavailable rather than fabricated.

## Repository map

```text
punar/
  main.py      API, persistence, conversation orchestration, workers
  agent.py     Local multilingual extraction and response templates
  llm.py       Privacy-filtered provider adapter and schema validation
  tms.py       Rate-limited carrier client, retries and idempotent writes
  policy.py    Per-brand policy configuration
  metrics.py   Outcome and cost metrics
  voice.py     Optional consented sandbox voice fallback
  brand.css    Shared brand identity and animated logo intro
  brand-mark.b64  Original recovery-loop parcel logo (PNG source)
  auth.py      Firebase identity, sessions and workspace authorization
  demo.py      Isolated guest simulation
  quick.py     Structured, multilingual customer choices
  login.html   Sign-in, registration and guest access
  home.html    Public landing page and interactive simulated demo
  index.html   Operations console at /ops
  chat.html    Customer web chat
scripts/       Offline evaluation and opt-in live sandbox smoke test
tests/         Unit, HTTP contract, failure, privacy and database tests
ARCHITECTURE.md  System design, data model, identity and trade-offs
docs/          Discovery, architecture reference, test evidence and demo runbook
render.yaml    Reproducible free-tier backend deployment blueprint
vercel.json    Public frontend build and redirect configuration
```

## Final submission checklist

- [x] Public repository and public frontend URL.
- [x] Isolated no-login demo and authenticated pilot console.
- [x] Exact evaluator API paths and JSON request/response shapes documented.
- [x] Discovery, root-level architecture, security, test evidence and walkthrough documentation.
- [x] Development AI usage log and verification boundaries documented.
- [x] Secret-free environment template includes Firebase variables and disables legacy operations-token access by default.
- [x] Automated regression tests and CI workflow with PostgreSQL service.
- [x] Recorded supplied-corpus replay and sandbox smoke evidence, with limitations disclosed.
- [ ] Immediately before judging: confirm current `/health` readiness, database expiry, and a fresh evaluator-owned sandbox run. Do not rotate keys or alter the evaluator contract.
- [ ] Optional: independently verify a consented live Twilio test call if pursuing the voice bonus.

## Scope and limitations

- The health endpoint reports a synthetic provider readiness probe; actual voice requires separate credentials, consent and verification. The web chat is the pilot channel, not an actual WhatsApp integration.
- Shipment recovery is a carrier-confirmed action, not proof of successful delivery. Verified rescue uses observed delivered status among recovery candidates, not causal RTO reduction. Cost metric includes only configured/model-tracked costs.
- Deployment uses a single worker, Firebase-backed identity when configured, scoped RBAC and short-lived customer capabilities. Production needs upstream session revocation, enterprise MFA/SSO, consent management, durable queues, distributed rate limits, and monitored SLOs. No refunds, discounts, real payment handling or unconsented outbound calls.
- A customer chat URL is a high-entropy capability. Treat it as confidential; a production implementation should verify recipient identity.

Built for a five-day forward-deployed engineering placement: discovery → integration → customer resolution → reliable carrier write-back → operations feedback.

### Secure workspace and judge demonstration

- [Try live demo](https://punar-delivery-recovery-8erg.onrender.com/login?demo=1): one-hour private guest session with three synthetic cases; no provider calls or real carrier writes. Simulated results are **not** live TMS evidence.
- [Sign in](https://punar-delivery-recovery-8erg.onrender.com/login): Firebase email/password, verified email, password recovery. Real pilot access requires the configured verified owner email or an email-bound admin invitation. Newly registered organizations use isolated simulation; their data is never mixed with the pilot tenant.
- Server issues a random, hashed-at-rest Secure / HttpOnly / SameSite=Strict session cookie. The browser never receives Firebase ID/refresh tokens, TMS credentials, LLM keys, database credentials or the legacy operations token.
- Customer links expire after one hour. The signed capability is in a URL fragment (not sent in HTTP paths), then supplied as a header. Operators generate links from a case in their own workspace only.
- Admin invitations expire after 24 hours, are single-use, and bind to a verified email. Removing an operator revokes their local sessions. Accounts require Firebase configuration; guest/demo works independently.
- Evaluation hooks retain the exact documented JSON contract. Message calls require a conversation created through the evaluation start hook; evaluator tenants must be separate from the dedicated pilot. API validation errors do not reflect submitted credentials or message content.

See [security setup](docs/security.md) for configuration and limitations.
