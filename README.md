# PUNAR
Delivery recovery for the Dellivery NDR pilot.

## Run locally
Requires Python 3.11+. Install and start:
```bash
python -m venv .venv
pip install -r requirements.txt
export DATA_KEY=$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
export OPS_TOKEN=replace-with-a-strong-random-token
export TMS_API_KEY=your-sandbox-key
export EVAL_ENABLED=true
uvicorn punar.main:app --host 0.0.0.0 --port 8000
```
Keep DATA_KEY stable across restarts; without it encryption is ephemeral and existing cases cannot be decrypted. Keep keys in deployment secrets, never Git. Configure persistent storage for PUNAR_DB; run one process/worker, as current limiter and locks are process-local. Disable eval outside judging environments. The console is at / and customer chat uses a high-entropy conversation link. HTTPS is required when deployed.

## Capabilities
- Poll actual paginated NDR feed (even without webhook); retry transient failures with bounded exponential backoff and per-key rolling limit; persist stable idempotency keys for writes.
- Multilingual deterministic conversation policy with native Hindi/Tamil, structured confirmation, pincode serviceability, STOP, single reminder and ops handoff.
- Encrypted SQLite conversation state, append-only timeline, human takeover & chat, protected operations list and metrics.
- Exact evaluator hooks: POST /api/eval/conversations and POST /api/eval/conversations/{id}/messages; enable with EVAL_ENABLED=true.
- Unit tests: python -m unittest discover -s tests
- Offline extraction evaluation: python -m scripts.evaluate /path/to/sample_conversations.jsonl

See [discovery](docs/discovery.md) for data-derived findings. Original pilot pack is not committed (contains customer-like PII). 

## Current limitations
First pilot implementation uses a deterministic multilingual rules engine, not an LLM, and will need broader natural-language coverage before production. Unit tests and offline intent eval are distinct from live TMS end-to-end verification. No voice or production messaging channel; web chat is the pilot channel. Ops can take over and reply; manual TMS action UI, per-brand configuration, actual delivery rescue metric and cost tracking remain future work. Rescue rate stays null rather than confusing reschedules with successful deliveries. Single-process architecture is not production-scale; persistent encrypted storage, access control, delivery channel verification and database coordination need deployment hardening.

## Verification recorded during development
- 7 local unit tests passed (including simulated lost write response and stable idempotency key).
- 300/300 supplied conversation intents matched offline, and 55/55 supplied address outcomes matched extracted line1, landmark and pincode. These checks do not test all state-machine or hidden scenarios.
- A fresh development sandbox NDR was processed through both evaluator routes; a confirmed reattempt was read back from the TMS as REATTEMPT_SCHEDULED with the expected date and slot.
