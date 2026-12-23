# Submission and walkthrough

- Public repository: https://github.com/SoumyaMishra-7/PUNAR
- Live console: https://punar-delivery-recovery-8erg.onrender.com/
- M1: discovery.md; M2: TMS client and failure tests; M3: multilingual agent and guided choices; M4: persisted operation timeline and carrier reconciliation; M5: ops console; M6: safety policy and privacy tests.
- Evaluator: POST /api/eval/conversations and POST /api/eval/conversations/{id}/messages, enabled by EVAL_ENABLED. Preserve their exact JSON contract; no ops token required for evaluator hooks.
- G1: reproducible 300-conversation replay and cost metrics with unknown-cost handling. G2: brand config. Bonus: pincode serviceability and native script; optional consented test voice adapter (not a verified live call).
- Before submission: check /health, GitHub Actions, operator access, expiry of free PostgreSQL, and the two evaluator endpoints on a fresh sandbox tenant. Share credentials only via a private approved channel.

## 3-minute demo
Create an unreachable sandbox case; open the conversation in the target language; choose date and slot; review and confirm; show carrier read-back and timeline. Repeat with an invalid pincode and demonstrate STOP or takeover. Explain why confirmed actions and delivered parcels are separate metrics.

## Wrong reschedule role-play
Acknowledge the mistake, stop automation for the affected case, inspect the original customer confirmation and persisted operation, verify actual carrier state, then agree on a corrected slot with the customer and ops. Never blindly retry or silently edit the history. Review the parsing/confirmation fault and add a regression test.

## Week-one rollout
Track first-reply/contact rate, verified reattempt success, RTO among terminal outcomes, opt-outs, p50/p95 resolution time, failed/uncertain carrier writes, human handoffs, language-level accuracy and cost per verified delivery. Compare with a matched manual baseline; do not attribute savings causally without a suitable control. Start with a small consented pilot and expand only after ops acceptance.
