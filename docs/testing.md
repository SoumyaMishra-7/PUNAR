# Verification and evidence

## Reproduce
```bash
python -m unittest discover -s tests -v
python -m scripts.evaluate /path/to/sample_conversations.jsonl
python -m scripts.evaluate_flow /path/to/sample_conversations.jsonl
# Dedicated sandbox only: creates five shipments and writes actions.
python -m scripts.smoke_tms
```

## Recorded pilot replay (23 December 2026)

Historical run: 62 tests, 61 passed and one PostgreSQL test skipped locally. Latest recorded local run (24 December 2026): **69 tests, 68 passed, one PostgreSQL integration skipped**; the CI workflow includes a disposable PostgreSQL 16 service. GitHub Actions passed for the homepage release (`91def42`).
Both intent matching and deterministic full-flow replay matched all 300 supplied examples.

| Language | Passing / total |
| --- | ---: |
| English | 94/94 |
| Hinglish | 88/88 |
| Hindi | 69/69 |
| Tamil | 49/49 |
| Total | 300/300 |

| NDR reason | Passing / total |
| --- | ---: |
| Unreachable | 101/101 |
| Address issue | 70/70 |
| COD not ready | 37/37 |
| Refused | 45/45 |
| Future delivery | 47/47 |

The replay checks expected action, structured fields and behaviour with a simulated carrier and fixed date. Supplied examples informed development; this is not a held-out benchmark, live LLM accuracy or delivery success rate. Raw pilot inputs are deliberately excluded from the public repo.

## Failure coverage
- Lost response after successful carrier commit, stable idempotency key, 429 Retry-After, pagination, permanent rejection, bounded 5xx retries and persisted reconciliation.
- Concurrent confirmations (including 12 guided requests), stale revisions, invalid dates, slot and serviceability checks, explicit confirmation.
- STOP across shipments, tenant isolation, one reminder, human takeover, encrypted state, privacy-filtered model requests, malformed model response and fallback.
- Optional voice: one consented test attempt for customers who never replied, no repeat on uncertain response, no calls to arbitrary phone numbers.
- Terminal carrier outcome denominators and unknown cost handling; synthetic provider probe checks a structured result without customer data.

## Live development evidence
Earlier dedicated sandbox smoke verified all five evaluator flows: reschedule, corrected pincode, prepaid initiation (PREPAID_PENDING, not paid), RTO_CONFIRMED and opted_out=true. A subsequent deployed check verified Tamil guided scheduling and Indian day-first free-text scheduling. These are sandbox actions, not actual deliveries.

The deployment health endpoint exposes a synthetic model probe status (ok means expected structured inference returned; fallback means it did not). This is a readiness check, not a multilingual model benchmark. The ops diagnostics expose process-local inference counts. Voice is disabled unless configured and consented; no actual Twilio call is claimed. Cost per verified delivery remains unavailable until model pricing is configured and a delivery is confirmed.

## Language preference and human handoff
New regression tests cover manual language lock, auto detection, ambiguous signals, brand restrictions, opt-out, unchanged pending payload, stale confirmation, immediate human handover snapshot and no carrier action during language change. Customer chat responses include an authoritative snapshot; evaluator JSON remains unchanged.

## Final operational hardening
Regression coverage: tenant-scoped background read-back, cooldown on failed reads, terminal-only verified-rescue denominator, customer reply rate, p95 resolution, compact queue access and preservation of selected history. No read-back performs a carrier mutation.

## Homepage and submission UI (24 December 2026)
The public homepage includes a multilingual simulated chat, sticky navigation, animated delivery journey, evidence counters and FAQ. Desktop smoke checks verified English-to-Tamil language switching while preserving the proposed slot, confirmation, reset, active navigation, count-up values and FAQ expansion. Mobile visual testing remains pending; one Tamil message showed a font-rendering issue in the desktop test browser. No real TMS action is performed by the homepage demo.
