# Security Baseline — `polius/FileSync`

Recorded on **2026-12-19** against upstream commit `39657b700940eaeb12bc17a5803083fb573066ea`.

## 1. Existing Cryptographic & Transport Controls (To Preserve)

1. **X-Wing Hybrid Handshake (`web/js/app/pq.js`):**
   - X25519 + ML-KEM-768 (`@noble/post-quantum` 0.8.0) per `PeerLink` over the `ctl` data channel.
   - Transcript binds `initiatorId`, `responderId`, `linkId`, both nonces, `pk`, `ct`, and optional 256-bit room key (`#<key>`).
   - Confirmation tags (`HMAC-SHA-256`) verify both sides before transitioning to `secure`.
2. **AES-256-GCM Sealed Frames (`"FSC1"`):**
   - 21-byte header authenticated as AAD; nonce `0^32 || u64be(seq)`; directional keys; strict monotonic sequence counter; per-transfer derived keys.
   - Plaintext control frames after handshake, bad tags, sequence replays, or offset mismatches abort as `insecure-peer`.
3. **Secure vs. Unauthenticated Links:**
   - Full link (`/<room>#<43-char-base64url-key>`): end-to-end authenticated and PQ-encrypted; never silently downgraded.
   - Keyless link (`/<room>`): PQ-encrypted against passive recording, **unauthenticated** against an active signaling MITM; clearly labeled `Room ID only` in UI.
4. **Signaling Hardening (`api/signaling.py`):**
   - Protocol v2 enforcement (`register.v == 2`).
   - Peer ID ownership via SHA-256 hashed client secret token (`_TOKEN_RE` 16–128 chars) + 120s grace period.
   - 32 KiB max message size, 100 msg/s global rate limit, 50 msg/10s per-pair signal limit, 30/60s `peer-unavailable` oracle budget, 10,000 max WS connections.
5. **Web & Container Hardening (`nginx.conf`, `Dockerfile`, `deploy/docker-compose.yml`):**
   - Strict CSP (`default-src 'self'`, `script-src 'self'`, `style-src 'self'`, `object-src 'none'`).
   - `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `COOP: same-origin`.
   - `coturn` configured with `--denied-peer-ip` for RFC1918, loopback, link-local, CGNAT, and IPv6 ULA/link-local ranges.

## 2. Security Requirements for DeftlyDrop Additions

- **Zero Regression on Mode A:** Private transfer rooms must retain identical zero-account, host-blind, X-Wing + AES-256-GCM guarantees.
- **No Plaintext Files or Keys on Server:** Mode B (Managed Workspaces) may store transfer *metadata* (filenames if opted-in or anonymized/hashed size/status/timestamps/room IDs — never file bytes, never `#<key>` room secrets, never passwords in plaintext).
- **Admin Isolation:** Workspace administrators must never automatically gain access to encrypted file contents.
- **Server-Side Enforcement:** All workspace quotas, max file sizes, expiration policies, and RBAC checks must be enforced server-side (and bound into signed workspace room tokens/policies), never trusted solely from frontend payloads.
- **SSRF Protection:** Any outbound webhook/notification URLs must validate scheme (`https://` or `http://` with explicit opt-in), resolve DNS, and reject private, loopback, link-local, multicast, and cloud metadata (`169.254.169.254`) IP ranges, disabling unsafe redirects.
- **Password & Token Security:** Workspace user passwords hashed with Argon2id/scrypt/PBKDF2-SHA256 with per-user salt; API/session tokens hashed with SHA-256 at rest; cookies `HttpOnly`, `SameSite=Lax`, `Secure` when HTTPS.
