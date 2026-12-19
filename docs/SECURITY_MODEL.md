# DeftlyDrop Security Model

## 1. Threat Model & Trust Boundaries

1. **Untrusted Network & Clients:** All WebSocket messages, HTTP API payloads, SDP/ICE signals, and uploaded metadata are treated as untrusted.
2. **Signaling Server Boundary:**
   - Sees: peer IP addresses, SDP, ICE candidates, room IDs, connection timing, and (in Mode B) workspace room metadata (byte counts, timestamps, status).
   - Never sees: `#<key>` URL fragment secrets, X-Wing session keys, AES-256-GCM plaintext payloads, or file contents.
3. **Administrator Isolation:** Workspace owners/admins can manage members, quotas, expiration policies, and view aggregate usage metadata and audit logs, but **cannot** decrypt or access encrypted file contents transferred between peers.

## 2. Cryptographic Guarantees (Mode A & Mode B)

- **Key Establishment:** Hybrid X-Wing (X25519 + ML-KEM-768) per `PeerLink` (`web/js/app/pq.js`).
- **Authenticated Encryption:** AES-256-GCM (`"FSC1"` frames) with 21-byte AAD header, directional keys, and strict monotonic sequence numbers.
- **Link Authentication:** Full links (`/<room>#<key>`) mix the 256-bit fragment key into HKDF-SHA-256 and DTLS fingerprint MACs. Keyless links (`/<room>`) are PQ-encrypted against passive recording but unauthenticated (`Room ID only`) and never silently downgraded from secure links.
- **Quantum Caveat:** Symmetric primitives (AES-256, SHA-256, HKDF-SHA-256, HMAC-SHA-256) are quantum-resistant at 256-bit sizes; X-Wing is an IETF draft hybrid construction combining standardized ML-KEM-768 (FIPS 203) with X25519. DeftlyDrop never claims absolute privacy or unconditional quantum-proof security.

## 3. Mode B Security Controls

- **Password Storage:** PBKDF2-HMAC-SHA256 (600,000 iterations, 16-byte random salt, constant-time `hmac.compare_digest`).
- **Session & API Tokens:** 256-bit CSPRNG tokens (`secrets.token_urlsafe(32)`), stored as SHA-256 digests in SQLite; cookies set `HttpOnly`, `SameSite=Lax`, and `Secure` over HTTPS.
- **RBAC Enforcement:** Server-side role checks (`owner` > `admin` > `member` > `viewer`) on every workspace endpoint; cross-workspace access returns `403`/`404`.
- **Policy & Quota Enforcement:** File-size limits, room expiration, and workspace/user quotas are validated server-side before issuing room tickets and recording transfer metadata.
- **Webhook SSRF Protection:** Outbound webhook URLs must use `https://` (or `http://` only when explicitly enabled for local testing), resolve DNS, and reject loopback (`127.0.0.0/8`, `::1`), RFC1918 private, link-local (`169.254.0.0/16`, `fe80::/10`), CGNAT (`100.64.0.0/10`), multicast, and unspecified addresses. HTTP redirects are disabled.
- **Filename & ZIP Safety:** Control characters, path traversal (`..`), and drive prefixes are stripped client-side (`cleanFileName`, `cleanFolderPath`, `zipEntryNamer`).
- **Rate Limiting:** Per-IP/per-user auth rate limiting on `/api/v1/auth/*` + Nginx WebSocket rate limiting + per-connection/per-pair WebSocket limits.

## 4. Residual Risks

- Endpoint compromise (malicious browser extensions, OS malware, compromised JS delivery) can access plaintext before encryption or after decryption.
- Keyless links (`Room ID only`) remain vulnerable to an active signaling MITM.
- Single-worker in-memory `_PeerRegistry` does not share live WebSocket state across multiple Uvicorn workers without an external pub/sub bus.
