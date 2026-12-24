# Runbook: deployment, walkthrough, and handover

## Before deployment
1. Confirm the main branch CI status (PostgreSQL test runs against an ephemeral CI service).
2. Create a dedicated TMS sandbox tenant from the official sandbox docs. Store its API key securely. The pilot pack is not committed because it contains customer-like information.
3. Create a Gemini key in Google AI Studio if using the LLM. Choose a model ID available to that account; use a free-eligible model if zero cost is required. Do not paste keys into a public issue or commit.
4. Open Render Blueprint from the README. Review only the two free resources (web, database); approve and fill required secret values. Render generates DATA_KEY. Configure Firebase authentication as described in security.md. Store DATA_KEY safely.

## After deployment
- Check /health returns status=ok, persistent_database=true and persistent_encryption=true. LLM configured means credentials present, not a verified API call.
- Add LLM_PROVIDER=gemini, LLM_MODEL, GEMINI_API_KEY to the service Environment page; save and redeploy. Test a deliberately ambiguous request like "tomorrow noon". In the ops timeline, inspect intent_classified source=llm. If fallback occurs inspect provider/model configuration without exposing credentials.
- Sign in as the verified pilot owner, or use the isolated guest demo. Create a sandbox case and open the signed customer link. Test address, reattempt, prepaid, refusal and STOP. Verify carrier outcomes using the dashboard's Check carrier action, or run the sandbox smoke script.
- Use an external availability monitor on /health if desired. Free Render can restart or sleep and cannot guarantee the 30-minute outreach SLA. The free PostgreSQL instance expires after 30 days; export/migrate before expiration.
- Optional voice: obtain Twilio credentials, Twilio caller number and your verified test destination number. Enable only with explicit consent; create a sandbox case with voice opt-in checked. For a controlled demo temporarily shorten reminder/escalation seconds. No reply → one reminder → one attempted voice call → HUMAN. Restore normal timings. Voice is not a conversational voice agent and never dials raw dataset numbers.

## 3-minute walkthrough
1. Explain client pain and 2,000-record discovery distribution.
2. Create a customer-unreachable sandbox NDR (Hinglish). Open chat; choose tomorrow + evening; approve in a second turn. Show timeline and carrier-confirmed reattempt.
3. Show address pincode validation or STOP. Show that an uncertain write is recorded and retries with the same key; run the lost-response test.
4. Take over a new conversation from the ops screen, reply, resume the AI. Show outcome metrics and explicitly distinguish carrier resolution from verified delivery.
5. Show the 300-case replay and automated test results, including scope limitations.

## Interview role-play: wrong reschedule
Acknowledge the customer's and ops team's inconvenience. Inspect the original message, confirmed proposal, operation ID and carrier timeline. Stop automated changes until the status is verified. Explain whether the issue was extraction, validation, confirmation or carrier response; correct only after the customer reconfirms, then document the incident and add a regression test. Do not blame the customer or fabricate a resolution.

## Week-one measurement
Input: eligible NDR count by reason/brand/language. Process: time to first contact, responses, median resolution, human escalation and opt-out compliance. Reliability: TMS rate-limit/server errors, uncertain writes, duplicate operations (target zero), retry latency. Outcome: actual delivery after reattempt, RTO rate versus comparable baseline, tracked model/provider cost per verified delivery. Use the client targets in discovery, not invented pilot results.

### Final pilot diagnostics
Open the live console, authenticate with the Firebase-backed owner account, and inspect Pilot impact and System diagnostics. GET /health reports a synthetic model probe: ok means expected structured inference returned; fallback/not_checked is not a successful inference claim. Process-local counts reset on restart. For actual voice testing, use only a consented verified test number, explicitly configure the documented Twilio variables and enable voice; otherwise leave it disabled. Confirm provider acceptance separately from actual call completion.
