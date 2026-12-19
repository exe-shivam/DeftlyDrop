# Baseline Test Results — `polius/FileSync`

Recorded on **2026-12-19** against unmodified upstream commit `39657b700940eaeb12bc17a5803083fb573066ea` (`v.5.3.0`).

| Check | Exact Command | Exit Code | Result | Notes |
|---|---|---|---|---|
| Python Lint | `/tmp/deftlydrop-venv/bin/ruff check api tests` | `0` | **PASS** | `All checks passed!` |
| Python Unit & WS Tests | `SECRET_KEY=ci-not-a-real-secret /tmp/deftlydrop-venv/bin/python -m pytest tests -q --cov=api --cov-report=term-missing` | `0` | **PASS** | `141 passed, 1 warning in 2.29s`, 97% coverage (`api/init_secret.py` 100%, `api/main.py` 100%, `api/signaling.py` 97%) |
| JS Lint | `npm run lint` (`eslint .`) | `0` | **PASS** | 0 errors, 0 warnings |
| JS Unit Tests | `npm test` (`node --test --test-force-exit "tests/js/*.test.mjs"`) | `0` | **PASS** | `83 passed, 0 failed, 0 skipped` in 5036ms |
| Playwright E2E | — | — | **NOT RUN (baseline)** | Requires Docker Compose stack; will be verified in Phase 6/8 |
| Docker Build | — | — | **NOT RUN (baseline)** | Will be built and tested in Phase 8 |
