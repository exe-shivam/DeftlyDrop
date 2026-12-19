# Upstream Forensic Audit — `polius/FileSync`

- **Upstream Repository:** `https://github.com/polius/FileSync`
- **Original Author:** Pol Alzina (`@polius`)
- **Audited Commit SHA:** `39657b700940eaeb12bc17a5803083fb573066ea`
- **Branch:** `main`
- **Latest Upstream Tag:** `v.5.3.0` (tags `v.1.0.0` through `v.5.3.0`)
- **Upstream License:** MIT License (`Copyright (c) 2025-2026 Pol Alzina`)
- **Audit Date:** 2026-12-19

---

## 1. Architecture Overview

Upstream FileSync is a zero-account, browser-to-browser file-transfer application backed by a minimal Python FastAPI signaling server and a Nginx static/reverse-proxy container:

1. **Web Frontend (`web/`):**
   - Unbundled ES modules (`web/js/app/*.js`), custom CSS (`web/css/app.css`), Service Worker (`web/sw.js`) for streaming downloads with backpressure (`ServiceWorker` sink, `showSaveFilePicker` / File System Access API, OPFS staging for resume, or Blob fallback over HTTP).
   - **Cryptography (`web/js/app/pq.js`, `web/js/app/crypto.js`, `web/js/vendors/pq.js`):**
     - Post-quantum hybrid **X-Wing** (X25519 + ML-KEM-768 via `@noble/post-quantum` 0.8.0) handshake per `PeerLink` over WebRTC `ctl` data channel.
     - **AES-256-GCM** (`@noble/ciphers` 2.5.0) sealed frames (`"FSC1" | u8 type | u32 seq | u64 pos | u32 len | ciphertext || tag`) with 21-byte AAD header, directional keys, and strict monotonic sequence numbers.
     - **256-bit room key** in URL fragment (`#<key>`, 43-char base64url) mixed into HKDF-SHA-256 and DTLS fingerprint MAC (`linkMac`), never sent to the server.
     - Streaming `Sha256` (`crypto.js` + `hash-worker.js`) for chunk-by-chunk integrity verification.
   - **Networking & Transfers (`net.js`, `link.js`, `signaling.js`, `room.js`, `transfer.js`, `protocol.js`, `zip.js`):**
     - WebRTC `RTCPeerConnection` with one `ctl` channel and per-transfer `x:<id>` data channels.
     - Folder transfer, clipboard paste, room chat with delete, and streaming ZIP bundle (`client-zip`).
     - Automatic transfer resumption from last durable byte written.

2. **Backend Signaling (`api/`):**
   - `api/main.py`: FastAPI app (`docs_url=None, redoc_url=None, openapi_url=None`), `/api/health` (optional stats when `FILESYNC_EXPOSE_STATS=1`), mounts `/ws`.
   - `api/signaling.py`: Single-worker in-memory `_PeerRegistry` with token-hash ownership (`_hash_token`), 120s claim grace period, per-connection & per-pair rate limits, room-existence oracle budget (`peer-unavailable` cap), coturn REST HMAC-SHA1 ephemeral credentials (`_turn_credentials`), and Docker-internal `typ relay` ICE candidate rewriting (`_maybe_rewrite_signal_payload`).
   - `api/init_secret.py`: Idempotent 256-bit TURN secret generator (`/keys/secret`).

3. **Infrastructure & Deployment (`Dockerfile`, `nginx.conf`, `deploy/`, `docker/`):**
   - Multi-stage `python:3.15-alpine` + `nginx` + `tini` + `su-exec` container.
   - `deploy/docker-compose.yml` (HTTP) and `deploy/docker-compose-ssl.yml` + `deploy/Caddyfile` (HTTPS), plus `coturn:4.19.2-alpine` on `network_mode: host`.
   - GitHub Actions: `checks.yml`, `release.yml`, `scan.yml`, `dependabot-automerge.yml`.

---

## 2. Existing Feature Inventory

| Area | Upstream Capability | Status |
|---|---|---|
| Private P2P Room | Ephemeral `xxx-xxxx-xxx` rooms, `#<256-bit key>`, QR code | Complete |
| PQ Transport | X-Wing (X25519 + ML-KEM-768) + AES-256-GCM `"FSC1"` frames | Complete |
| Room Password | PBKDF2/HMAC challenge-response inside encrypted `ctl` channel + room-wide rate limit | Complete |
| Streaming Transfers | File System Access API, Service Worker backpressure stream, OPFS resume, Blob fallback | Complete |
| Folder & Zip | Recursive folder transfer + streaming `client-zip` Download All | Complete |
| Chat & Presence | In-memory host-relayed chat, message delete, rename, peer status | Complete |
| Signaling | Token-claimed peer IDs, rate limits, oracle mitigation, TURN HMAC, relay IP rewrite | Complete |
| Tests & CI | 141 Python tests (97% cov), 83 JS unit tests, Playwright E2E + security suite | Complete |

---

## 3. Identified Limitations & Gaps (for DeftlyDrop)

1. **Commercial Licensing Blocker:** `web/assets/comic.png` and `web/assets/comic-dark.png` (xkcd #949) are **CC BY-NC 2.5** (non-commercial only). `THIRD_PARTY_NOTICES.md` explicitly warns to remove them for commercial use.
2. **No Business / Managed Workspace Mode (Mode B):** Upstream has no organizations, workspaces, member invitations, RBAC, workspace-level transfer policies (expiration, max file size, quotas), transfer metadata history, or administrator audit logs.
3. **No Server-Side Persistence:** Everything in `api/` is purely in-memory (`_PeerRegistry`). There is no SQLite/migration layer for optional workspace management, policies, quotas, or audit events.
4. **No Operational Intelligence / Diagnostics API:** `/api/health` only exposes basic peer/connection counts when `FILESYNC_EXPOSE_STATS=1`. There are no workspace usage analytics, TURN usage/health diagnostics, or structured audit trails.
5. **No Custom Share Pages, Templates, or Notifications:** Businesses cannot configure branded share-page metadata, reusable transfer policy templates, recipient-specific permissions, or email/webhook notifications.
6. **Nginx / Security Headers & Brand Identity:** Everything is branded `FileSync` (`polius/filesync`, `filesync-*` storage keys, `filesync-*.zip` bundle names) and uses upstream Docker Hub references (`poliuscorp/filesync`).
7. **Relay Candidate / SSRF Guarding:** `_maybe_rewrite_signal_payload` and future webhook/notification URLs need strict SSRF protections (blocking private/loopback/link-local/metadata IPs on outbound webhooks).
