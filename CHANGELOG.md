# Changelog

## [1.0.0-deftlydrop] - 2026-12-19

Initial DeftlyDrop release by **Deftly Solutions** (Shivam Jaiswal), derived from `polius/FileSync` (`v.5.3.0`, commit `39657b700940eaeb12bc17a5803083fb573066ea`).

### Added
- SQLite persistence layer with WAL mode and versioned migrations (`api/db.py`).
- Authentication, PBKDF2-HMAC-SHA256 passwords, HttpOnly cookie sessions, per-IP auth rate limiting, and scoped API tokens (`api/auth.py`).
- Mode B Workspaces, RBAC (`owner`, `admin`, `member`, `viewer`), member invitations, and custom share-page branding (`api/workspaces.py`).
- Transfer governance: policies, reusable templates, byte quotas, room expiration, single-use rooms, and HMAC-signed Workspace Room Tickets verified by `/ws` (`api/governance.py`, `api/signaling.py`).
- SSRF-safe outbound webhooks with HMAC-SHA256 signatures (`api/webhooks.py`).
- Aggregate usage analytics (`api/analytics.py`) and append-only audit logging with secret redaction (`api/audit.py`).
- Mode B Managed Workspace Console UI (`web/workspace.html`, `web/css/workspace.css`, `web/js/workspace/app.js`).
- Forensic audit, license audit, security model, architecture, deployment, backup/restore, and testing documentation.

### Removed
- Removed CC BY-NC 2.5 `web/assets/comic.png` and `web/assets/comic-dark.png` for commercial license compatibility.
