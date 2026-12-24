# Authentication and access boundaries

## Configure Firebase (one-time)
1. Create a dedicated PUNAR Firebase project in the Firebase console. Enable Authentication → Sign-in method → Email/Password. No Firebase database or service account is needed.
2. In Render → existing PUNAR web service → Environment, set `FIREBASE_PROJECT_ID`, `FIREBASE_WEB_API_KEY` (Project settings → General → Web API Key), and `PUNAR_OWNER_EMAIL` to the owner's own email. Do not commit values. Keep `ALLOW_LEGACY_OPS_TOKEN=false`. Remove obsolete OPS_TOKEN after confirming owner checkout.
3. Deploy, open /login, register using the exact owner email, verify via Firebase email, then sign in. The owner sees the existing dedicated TMS tenant. Other new accounts receive separate simulated organization workspaces. Admins can create an email-bound operator invitation and remove operators.
4. Configure Firebase's password policy and email templates; restrict the project API key to Identity Toolkit as appropriate. A Firebase Web API key is a project identifier rather than an admin credential, but this implementation keeps it on the server regardless.

## Boundaries
- HTTPS-only opaque session cookie; token hash stored in PostgreSQL, verified on each operation. Eight-hour account session, one-hour guest session. Same-origin writes and no credential reflection in API errors.
- The owner is explicitly allowlisted by verified Firebase identity; no open signup can access the dedicated TMS. Demo keys are synthetic identifiers and intercepted before any external TMS/LLM/voice calls. Guest cases expire after 24 h, each workspace is limited to 10 simulation cases. Guest creation and selected actions have in-process rate limits.
- Customer links are bearer capabilities with signed expiry and case ID; URL fragments do not appear in access logs. Share privately. A bare case UUID does not authorize access. Reissue expired links as an operator.
- Exact evaluator API contract preserved; start registers an evaluation grant tied to the conversation. The configured production/pilot tenant is excluded; evaluator supplies its independent sandbox key. Existing evaluator IDs need to be re-created through the start hook when upgrading.
- Firebase email/password verification occurs via provider REST calls with matching project audience/issuer. No service keys or Firebase tokens are sent to browser. User passwords are transmitted to Firebase only over HTTPS and not persisted by PUNAR.

## Limitations
Pilot-grade access system; no MFA/SSO or upstream Firebase revocation polling, no external tenant provisioning for self-registered organizations, rate limits are process-local. The public demo exercises real agent rules, database, audit and simulated carrier actions, not a live TMS or paid LLM. For production: enforce MFA where supported, distributed rate limiting, retention/consent policy, upstream revocation and dedicated tenant onboarding. Never treat demo outcomes as measured real rescue rates.
