# Testing Guide — DeftlyDrop

## Python Lint & Test Suite

```bash
ruff check api tests
SECRET_KEY=ci-not-a-real-secret python -m pytest tests -q --cov=api --cov-report=term-missing
```

Covers:
- `tests/test_main.py`, `tests/test_signaling.py`, `tests/test_ws.py` (upstream signaling, TURN HMAC, rate limits, oracle budget, ICE rewriting)
- `tests/test_db.py` (SQLite WAL mode, migrations, foreign-key cascades)
- `tests/test_auth.py` (registration, login, sessions, logout, auth rate limits)
- `tests/test_workspaces.py` (RBAC, invitations, cross-workspace isolation, audit logs)
- `tests/test_governance.py` (templates, quotas, managed room tickets over `/ws`, analytics)
- `tests/test_security_mode_b.py` (SSRF webhook URL blocking, audit secret redaction, API token scoping)

## JavaScript Lint & Unit Tests

```bash
find web -type f \( -name '*.js' -o -name '*.mjs' \) -print0 | xargs -0 -n1 node --check
npm run lint
npm test
```

## Playwright E2E Smoke (Docker Compose)

```bash
docker build -t deftlysolutions/deftlydrop:latest .
docker compose -f deploy/docker-compose.yml up -d --wait
cd e2e && npm ci && npx playwright install --with-deps chromium
node run.mjs --smoke --base-url=http://localhost --size=20M
node security.mjs --base-url=http://localhost
docker compose -f deploy/docker-compose.yml down -v
```
