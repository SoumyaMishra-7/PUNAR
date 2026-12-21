# PUNAR — Dellivery pilot discovery

## Users and current workflow
The 40-person Gurugram NDR desk manually calls spreadsheet-listed customers; only ~35% are reached, often after return marking. The ops head needs a live queue and intervention; the TMS engineer owns shipment truth; brands bear ₹150–200 in reverse freight. Customers need language-appropriate resolution and consent.

## Pilot evidence
All 2,000 NDR records: unreachable 757 (37.85%), address issue 462 (23.1%), future delivery 270 (13.5%), refusal 266 (13.3%), COD not ready 245 (12.25%). All 300 conversation labels: reattempt 97, address 55, prepaid 31, RTO 26, no reply 21, abuse/close 20, redirect 18, no promise 17, opt-out 15. Languages EN 94, Hinglish 88, Hindi 69, Tamil 49. These are supplied examples, not measured pilot outcomes.

## Scope and acceptance
Poll paginated NDR feed even if webhook is later added; 30 requests/min per key, transient errors, stable Idempotency-Key on every write. Reach within 30 minutes (pilot target), collect and confirm explicit outcome, validate pincode through TMS, date today through +3 IST excluding Sunday, only morning/afternoon/evening. TMS sends payment link when switching prepaid; never solicit payment credentials. If refusal confirmed, mark RTO; abuse closes without arguing. STOP opts out, once acknowledged then silence. One reminder, then manual desk escalation. Console shows actual conversation timeline and permits takeover. No refund/discount/free delivery promises.

## Metrics and non-scope
Four-week client goals: RTO rate 31% to <24%, reattempt success >70%, median resolution <2h; finance asks for cost/rescue around ₹10. Week 1 measure reach within SLA, confirmed TMS actions, successful delivery after action, opt-out compliance, API errors, duplicate writes (target zero), human escalation and incremental cost. Resolution is not necessarily a rescue; actual delivered outcomes must be verified in TMS. Out-of-scope: courier routing, actual money handling, refunds, production WhatsApp onboarding. Voice is optional, only with consent.

## Risks and mitigations
Lost write response: retry using persisted same operation ID. Throttling: per-key rolling limiter; scale requires shared limiter. Dropped webhooks: polling reconciles. Privacy: no raw PII in logs or third-party models, encrypt action data and keys. Ambiguous intent: clarify, confirm, or escalate. Human takeover: serialize against agent action. Pilot single-process deployment; production would need multi-worker coordination and stronger identity/retention controls.
