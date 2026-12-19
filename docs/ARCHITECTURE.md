# DeftlyDrop Architecture

DeftlyDrop is a private, self-hosted, browser-based file-transfer platform by **Deftly Solutions**, built on the post-quantum peer-to-peer core of upstream **FileSync** (`polius/FileSync`).

## 1. Dual-Mode Design

### Mode A: Private Transfer (`/` and `/<room>#<key>`)
- **Zero-account, host-blind P2P:** Anyone can open `/` to start an ephemeral `xxx-xxxx-xxx` room with a 256-bit fragment key (`#<key>`).
- **Cryptographic Transport:** Hybrid X-Wing (X25519 + ML-KEM-768) handshake per `PeerLink` + AES-256-GCM `"FSC1"` sealed frames with strict monotonic sequence counters and streaming SHA-256 verification.
- **No Server Persistence:** Private rooms touch only the in-memory signaling registry (`api/signaling.py`) and ephemeral coturn TURN credentials.

### Mode B: Managed Workspace (`/workspace` and `/api/v1/*`)
- **Optional Business Governance:** Organizations/workspaces, member invitations, RBAC (`owner`, `admin`, `member`, `viewer`), transfer templates, expiration policies, file-size caps, and per-user/per-workspace quotas.
- **Privacy Boundary:** Mode B stores **transfer metadata only** (room ID, timestamps, byte counts, status, policy ID). Plaintext file bytes, filenames (unless explicitly opted-in by template), room passwords, and `#<key>` URL fragments **never** leave the browser or touch the database.
- **Server-Side Enforcement:** Managed rooms obtain a signed, short-lived **Workspace Room Ticket** (HMAC-SHA256) from `/api/v1/workspaces/{id}/rooms`. The signaling server (`api/signaling.py`) verifies the ticket and enforces workspace membership, room expiration, and active status.

## 2. Backend Module Boundaries (`api/`)

| Module | Responsibility |
|---|---|
| `api/main.py` | FastAPI app initialization, CORS, security headers middleware, router mounting, health/diagnostics |
| `api/signaling.py` | WebSocket `/ws` signaling, `_PeerRegistry`, rate limiting, oracle mitigation, TURN HMAC, ICE relay rewriting, managed room ticket verification |
| `api/db.py` | SQLite connection pool/context, WAL mode, PRAGMA foreign_keys, versioned schema migrations |
| `api/auth.py` | User registration/login, PBKDF2-HMAC-SHA256 password hashing, HttpOnly cookie sessions, API token hashing |
| `api/workspaces.py` | Workspace CRUD, member invitations, RBAC enforcement, custom share-page branding |
| `api/governance.py` | Transfer policies, max file size, expiration, per-user/per-workspace quotas, reusable templates |
| `api/analytics.py` | Transfer metadata recording, aggregate usage analytics, connection/TURN diagnostics |
| `api/audit.py` | Append-only administrator audit log with secret redaction |
| `api/webhooks.py` | SSRF-safe outbound webhook delivery with HMAC-SHA256 signatures |
| `api/init_secret.py` | Idempotent 256-bit secret provisioning for TURN & ticket signing |

## 3. Frontend Architecture (`web/`)

- **Mode A Transfer App (`web/index.html`, `web/js/app/*`, `web/sw.js`):** Unbundled ES modules with strict CSP (`script-src 'self'`), Service Worker streaming sink, OPFS resume, and `client-zip` bundles.
- **Mode B Workspace Dashboard (`web/workspace.html`, `web/js/workspace/*`, `web/css/workspace.css`):** Responsive workspace management console with light/dark themes, keyboard navigation, accessible controls, and real backend API integration.
