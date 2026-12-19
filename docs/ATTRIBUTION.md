# Attribution

## Upstream Project

**DeftlyDrop** is a standalone derivative of **FileSync** (`https://github.com/polius/FileSync`), originally created and maintained by **Pol Alzina (`@polius`)** and licensed under the **MIT License** (`Copyright (c) 2025-2026 Pol Alzina`).

- **Upstream Repository:** https://github.com/polius/FileSync
- **Upstream Baseline Commit:** `39657b700940eaeb12bc17a5803083fb573066ea` (`v.5.3.0`)
- **Upstream Author:** Pol Alzina (`@polius`)

DeftlyDrop preserves Pol Alzina's original copyright notice and MIT License, and does not imply endorsement by Pol Alzina or the upstream FileSync project.

## DeftlyDrop Derivative Work

- **Product:** DeftlyDrop
- **Organization:** Deftly Solutions
- **Maintainer & Developer of New Contributions:** Shivam Jaiswal (`@exe-shivam`)
- **Repository:** https://github.com/exe-shivam/DeftlyDrop

### Distinction of Work

1. **Inherited from Upstream FileSync:**
   - Core WebRTC P2P signaling (`api/signaling.py` base), TURN secret provisioning (`api/init_secret.py`), post-quantum X-Wing + AES-256-GCM transport (`web/js/app/pq.js`), streaming SHA-256 (`web/js/app/crypto.js`), File System Access / Service Worker / OPFS sinks (`web/js/app/sink.js`), transfer engine (`web/js/app/transfer.js`), room state machine (`web/js/app/room.js`), and upstream unit/E2E tests.
2. **Modified Upstream Components:**
   - `api/main.py`, `api/signaling.py`, `nginx.conf`, `Dockerfile`, `deploy/*`, `web/index.html`, `web/css/app.css`, `web/js/app/main.js`, `web/js/app/view.js`, `web/js/app/zip.js`, `README.md`, `SECURITY.md`, `THIRD_PARTY_NOTICES.md`.
   - Removed CC BY-NC 2.5 xkcd comic assets (`web/assets/comic*.png`) for commercial compatibility.
3. **New DeftlyDrop Components:**
   - SQLite persistence & migrations (`api/db.py`, `api/migrations/`)
   - Mode B Workspace, Organization, Invitation & RBAC engine (`api/auth.py`, `api/workspaces.py`)
   - Transfer Governance, Quotas, Expiration & Templates (`api/governance.py`, `api/policies.py`)
   - Operational Intelligence, Audit Events & Webhook Notifications with SSRF protection (`api/audit.py`, `api/webhooks.py`, `api/analytics.py`)
   - Workspace & Admin Dashboard UI (`web/workspace.html`, `web/js/workspace/*`, `web/css/workspace.css`)
   - Extended test suites (`tests/test_auth.py`, `tests/test_workspaces.py`, `tests/test_governance.py`, `tests/test_security.py`, `tests/test_analytics.py`)
