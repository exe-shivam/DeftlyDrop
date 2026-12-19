# Roadmap & Implementation Status — DeftlyDrop

## Implemented
- **Mode A (Private Transfer):** Zero-account P2P rooms, `#<key>` fragment secrets, QR sharing, X-Wing (X25519 + ML-KEM-768) + AES-256-GCM `"FSC1"` frames, streaming SHA-256, Service Worker / File System Access / OPFS resume, folder transfer, `client-zip` bundles, room chat & passwords.
- **Mode B (Managed Workspaces):** SQLite WAL persistence & migrations, PBKDF2-SHA256 auth & HttpOnly sessions, scoped API tokens, workspaces & RBAC (`owner`/`admin`/`member`/`viewer`), one-time invitations, transfer templates, byte quotas, room expiration, single-use rooms, HMAC-signed room tickets verified by `/ws`, custom share-page metadata, SSRF-safe webhooks, aggregate usage analytics, append-only audit logs, and `/workspace` console UI.

## Partial / Planned
- **Email Notification Adapter:** Webhook delivery (`api/webhooks.py`) is implemented; SMTP email delivery for invitations/notifications is planned for a future release.
- **Multi-Worker Signaling:** `_PeerRegistry` is single-worker in-memory; Redis pub/sub horizontal scaling is deferred until multi-node demand requires it.
