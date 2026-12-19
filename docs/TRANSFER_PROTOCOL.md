# Transfer & Cryptographic Protocol

DeftlyDrop preserves the v2 post-quantum transport protocol from upstream FileSync (`web/js/app/pq.js`, `web/js/app/link.js`, `web/js/app/transfer.js`).

## 1. Signaling (`/ws`)

- `C->S`: `{"type": "register", "id": "<peer_id>", "token": "<claim_token>", "v": 2, "ticket"?: "<signed_room_ticket>"}`
- `S->C`: `{"type": "registered", "id": "<peer_id>", "version": "<ver>", "ice": {"iceServers": [...], "ttl": 3600}}`
- `C->S` / `S->C`: `signal`, `ice`, `ping` / `pong`, `peer-unavailable`, `error`

## 2. Per-Link X-Wing Handshake (`ctl` DataChannel)

1. `initiator -> responder`: `{t: "fsc-link-hello", v: 2, n, pk}` (1216-byte X-Wing public key)
2. `responder -> initiator`: `{t: "fsc-link-accept", v: 2, n, ct}` (1120-byte X-Wing ciphertext)
3. Both sides derive directional AES-256-GCM keys and confirmation keys via HKDF-SHA-256 over the X-Wing shared secret, the optional 256-bit `#<key>` URL fragment secret, and the full handshake transcript.
4. Both sides exchange `{t: "fsc-link-confirm", tag}` (HMAC-SHA-256).

## 3. Sealed Frame Format (`"FSC1"`)

```text
"FSC1" (4B) | type (u8) | seq (u32be) | pos (u64be) | len (u32be) | AES-256-GCM(payload)
```

- 21-byte header authenticated as AAD; nonce `0^32 || u64be(seq)`.
- Strict monotonic sequence numbers per direction; tampering or replay aborts as `insecure-peer`.
- Streaming SHA-256 (`web/js/app/crypto.js`) verifies every file end-to-end on arrival.
