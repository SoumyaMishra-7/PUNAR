# Submission and walkthrough

- Public repository: https://github.com/SoumyaMishra-7/PUNAR
- Public homepage (Vercel): https://punar-nine.vercel.app/
- Original Render homepage (fallback): https://punar-delivery-recovery-8erg.onrender.com/
- Public interactive judge demo (no account or secret): https://punar-delivery-recovery-8erg.onrender.com/login?demo=1
- Authenticated live console: https://punar-delivery-recovery-8erg.onrender.com/ops
- API base URL: https://punar-delivery-recovery-8erg.onrender.com
- Health: https://punar-delivery-recovery-8erg.onrender.com/health
- M1: discovery.md; M2: TMS client and failure tests; M3: multilingual agent and guided choices; M4: persisted operation timeline and carrier reconciliation; M5: ops console; M6: safety policy and privacy tests.
- Evaluator: POST /api/eval/conversations and POST /api/eval/conversations/{id}/messages, enabled by EVAL_ENABLED. Preserve their exact JSON contract; no ops token required for evaluator hooks.
- G1: reproducible 300-conversation replay and cost metrics with unknown-cost handling. G2: brand config. Bonus: pincode serviceability and native script; optional consented test voice adapter (not a verified live call).
- Before submission: check /health, GitHub Actions, operator access, expiry of free PostgreSQL, and the two evaluator endpoints on a fresh sandbox tenant. Share credentials only via a private approved channel.

## 3-minute demo
1. Open the public homepage and use the embedded multilingual chat preview.
2. Open the public guest demo for an isolated workspace with synthetic shipments. Select a case, open the customer chat, choose a date/slot and confirm; inspect the simulated timeline and human takeover.
3. For real sandbox evidence, sign in as the verified pilot owner, create a fresh NDR, open its customer chat, confirm the outcome, and inspect the carrier read-back. The automated evaluator can independently exercise its own sandbox tenant via the exact API hooks.
4. Explain why a confirmed action is not a delivered parcel. Show the replay evidence and the lost-response regression test.

## Wrong reschedule role-play
Acknowledge the mistake, stop automation for the affected case, inspect the original customer confirmation and persisted operation, verify actual carrier state, then agree on a corrected slot with the customer and ops. Never blindly retry or silently edit the history. Review the parsing/confirmation fault and add a regression test.

## Week-one rollout
Track first-reply/contact rate, verified reattempt success, RTO among terminal outcomes, opt-outs, p50/p95 resolution time, failed/uncertain carrier writes, human handoffs, language-level accuracy and cost per verified delivery. Compare with a matched manual baseline; do not attribute savings causally without a suitable control. Start with a small consented pilot and expand only after ops acceptance.


## Final acceptance mapping

| Area | Evidence | Boundary |
| --- | --- | --- |
| Discovery (10) | [Discovery](discovery.md) | Targets are client goals, not achieved business lift |
| TMS integration (15) | [Architecture](architecture.md), failure tests | Single-process shared limiter; stable idempotency IDs |
| Conversation (20) | [Testing](testing.md), four languages, guided controls | 300 supplied examples; hidden set unknown |
| Write-back (15) | Carrier-confirmed actions, reconciliation and audit timeline | Scheduled does not mean delivered |
| Ops console (15) | Filters, reply rate, p95, carrier status, human takeover | Sandbox only; Firebase owner session or isolated demo |
| Safety (10) | Privacy-filtered inference, opt-out, consent and confirmation tests | No refunds, real payment processing or arbitrary outbound calls |
| Engineering (15) | Public repo, CI, Vercel frontend, Render backend, managed PostgreSQL | Free-tier availability and DB expiry require monitoring |
| Bonus | Pincode check and native scripts; voice adapter | Live outbound call needs user-owned verified Twilio setup |

### Submission handoff
Use the repository and Vercel public homepage above for submission. Supply the separate Render API base URL for automated evaluation; login, guest demo, authenticated console and customer chat remain on Render to preserve same-origin authentication. The automated evaluator can use its own TMS key via the exact public test hooks; the real pilot ops dashboard uses Firebase-backed authentication and role-based access. No operations token is needed for the isolated guest demo. Never paste sandbox credentials in a public README. Preserve the live deployment and monitor DB expiration. The real voice call is optional and unverified, not a claimed working bonus. Actual cost per rescue remains unknown until explicitly configured costs and terminal delivery outcomes are available.
