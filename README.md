# Secure Service-to-Service Integration (FastAPI)

**Stack:** Python · FastAPI · JWT · HMAC · Alembic · SQLite · PostgreSQL · Pytest

Vendor and order services that demonstrate the failure cases integrations actually hit: expired tokens, duplicate requests, retries and unsafe webhook targets.

```mermaid
flowchart LR
  C[Client with JWT] --> V[Vendor service]
  C --> O[Order service]
  O -->|validate vendor| V
  O --> DB[(SQLite or PostgreSQL)]
  O --> X[(Outbox)] --> W[Dispatch worker] -->|HMAC-signed webhook| R[Allow-listed receiver]
```

- JWT scopes and roles, PBKDF2 password hashing
- Idempotency keys, retry limit of three, SSRF allow-list
- Alembic migrations

Latest local run (December 2026, SQLite): **12 tests passed** against both running services. The same 12 tests pass against PostgreSQL in GitHub Actions. Docker Compose is not verified.

## Run



```bash
python -m pip install -r requirements.txt
export JWT_SECRET="$(python -c 'import secrets;print(secrets.token_hex(32))')"
export DATABASE_URL="sqlite:///./local.db"
alembic upgrade head
uvicorn vendor_service:app --host 127.0.0.1 --port 8002
# in a second terminal, with the SAME environment:
uvicorn order_service:app --host 127.0.0.1 --port 8003
# in a third terminal, SAME environment:
python issue_local_token.py
```

Use the locally generated token as `Authorization: Bearer <token>`. POST `/vendors`, then POST `/orders` with the `Idempotency-Key` header (unique per logical order). Local tokens are minted only by a developer CLI; a real deployment needs external identity management, audience/issuer checks and scoped authorization.

`WEBHOOK_ALLOWED_HOSTS` lists explicit HTTPS destination hostnames. All destinations are rejected unless allowlisted. Do not enable `ALLOW_LOCAL_WEBHOOK_TEST=1` outside a loopback-only test machine. Outbox records stay `pending` until `python dispatch_worker.py` delivers them; max three attempts are persisted. Failed messages remain `failed` for operator investigation, not automatically requeued. **This demo is NOT production-ready**: DNS pinning and network egress enforcement, supervised durable worker, transactions/concurrent idempotency, tenant isolation, secret management and permission-separated databases are still necessary.


## Tests
With both services running, set `WEBHOOK_ALLOWED_HOSTS=127.0.0.1`, `ALLOW_LOCAL_WEBHOOK_TEST=1`, `WEBHOOK_TEST_PORT=8765`, then run `python -m pytest -q tests`.

This is a learning project and is not production-ready.
