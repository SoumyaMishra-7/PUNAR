# Verification — phase 2
## Local suite
Run python -m unittest discover -s tests -v. 26 tests passed during development.
- HTTP: lost response after carrier commit (same idempotency key), 429 Retry-After, bounded 5xx retries, permanent 400 rejection, pagination.
- Flow: no writes before confirmation, concurrent confirmation single write, persisted operation retry, STOP during uncertain write, same-customer opt-out on another shipment, tenant separation, one reminder then escalation, no agent write after human takeover, date/slot and address validation.
- Privacy/model: external request contains allowlisted language features only; no raw identity values; unsupported intent, model timeout, malformed output, no model invocation on sensitive or safety paths; model cannot propose RTO.
- Storage: encrypted SQLite state. PostgreSQL adapter is implemented but requires deployment smoke test.
## Supplied sample offline check
python -m scripts.evaluate /path/to/sample_conversations.jsonl: 300/300 intent labels matched. This is extraction-only, not 100% real customer outcomes or hidden evaluator success. The supplied examples guided implementation; they are not a holdout.
## Remaining verification
Live model provider calls require a valid provider key and model ID. Live deployment and Postgres smoke test still required. Test the live evaluator paths for address changes, prepaid, refusal, STOP, invalid pincode and forced response loss; measure latency and successful delivery separately from action resolution.

## Phase 2 live TMS checks
Fresh development sandbox shipments: address correction read back expected pincode; refusal read back RTO_CONFIRMED; STOP read back opted_out=true. Prepaid write read back PREPAID_PENDING and PAYMENT_LINK_SENT (not paid); agent now explicitly communicates payment pending. Earlier phase verified reattempt.

Full state-machine replay with mock TMS: python -m scripts.evaluate_flow /path/to/sample_conversations.jsonl — 300/300 exact expected actions/fields/behaviours on provided examples, not independent or hidden test accuracy.

## Final development rerun
- 39 tests passed locally; 1 Postgres integration test skipped because no disposable Postgres server was available locally. CI creates an ephemeral Postgres 16 service to run that test.
- All 300 provided conversations matched expected actions/fields/behavior against the simulated carrier after the final policy changes.
- Five fresh sandbox cases were created on a dedicated test tenant and exercised via the two exact evaluator HTTP endpoints. Carrier shipment reads verified all five outcomes: reattempt, corrected pincode, PREPAID_PENDING, RTO_CONFIRMED, opted_out=true. No production shipment was used.
- Frontend script syntax checked with Node. Full browser interaction, real model credential, hosted Postgres/Render and actual consented Twilio call remain to be verified after configuration.
