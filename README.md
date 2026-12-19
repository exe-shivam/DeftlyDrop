<div align="center">
<img src="web/assets/deftlydrop.svg" alt="DeftlyDrop Logo" width="72">
<h1 align="center">DeftlyDrop</h1>

**Private, self-hosted, post-quantum peer-to-peer file transfer &amp; managed team workspaces by Deftly Solutions.**

<p align="center">
<a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-blue.svg"></a>
</p>

</div>

DeftlyDrop is a standalone derivative of [FileSync](https://github.com/polius/FileSync) (originally created by Pol Alzina, MIT License), expanded by **Deftly Solutions** (maintainer: **Shivam Jaiswal**) with optional Mode B Managed Workspaces, transfer governance, quotas, SSRF-safe webhooks, operational analytics, and administrator audit logs.

---

## Two Product Modes

### Mode A — Private Transfer (`/` and `/<room>#<key>`)
- **Zero accounts required:** Open `/`, share the link or QR code, and transfer files directly browser-to-browser over WebRTC.
- **Post-quantum hybrid encryption:** Every file, filename, folder path, and room message is sealed with **AES-256-GCM** (`"FSC1"` frames) under keys derived from a hybrid **X-Wing (X25519 + ML-KEM-768)** handshake and a 256-bit URL fragment key (`#<key>`).
- **Streaming & resume:** Streams directly to disk via File System Access API / Service Worker backpressure with OPFS staging, automatic resume, and chunked SHA-256 verification.

### Mode B — Managed Workspaces (`/workspace` and `/api/v1/*`)
- **Workspaces & RBAC:** Organizations/workspaces with `owner`, `admin`, `member`, and `viewer` roles, one-time member invitations, and scoped API tokens.
- **Transfer Governance:** Reusable templates, max file-size caps, room expiration, single-use download limits, per-workspace and per-user byte quotas, and HMAC-signed Workspace Room Tickets verified by the signaling server.
- **Operational Intelligence & Audit:** Aggregate transfer metadata analytics, append-only administrator audit logs (with secret redaction), and SSRF-protected outbound webhooks (`X-DeftlyDrop-Signature`).
- **Privacy Guarantee:** Mode B stores **transfer metadata only** (counts, byte totals, status, timestamps). Plaintext file contents, encryption keys, and `#<key>` URL fragments **never** leave the browser or touch the database.

---

## Quick Start (Docker Compose)

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for full production instructions, firewall ports (`80`, `443`, `3478` TCP/UDP, `50000-50100` UDP), Caddy HTTPS, and `coturn` configuration.

```bash
git clone https://github.com/exe-shivam/DeftlyDrop.git
cd DeftlyDrop
docker compose -f deploy/docker-compose.yml up -d --build
```

- Private P2P Transfer: `http://localhost/`
- Managed Workspaces Console: `http://localhost/workspace`

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Dual-mode architecture and module boundaries
- [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md) — Threat model, cryptography, and residual risks
- [docs/WORKSPACES.md](docs/WORKSPACES.md) — Mode B workspaces, RBAC, templates, quotas, and webhooks
- [docs/TRANSFER_PROTOCOL.md](docs/TRANSFER_PROTOCOL.md) — X-Wing handshake, `"FSC1"` frame format, and signaling
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Docker Compose, Caddy HTTPS, coturn, and environment variables
- [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) — SQLite WAL backup and secret volume recovery
- [docs/TESTING.md](docs/TESTING.md) — Running Python, JS, lint, and E2E test suites
- [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md) & [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) — Upstream attribution and license notices
- [docs/ROADMAP.md](docs/ROADMAP.md) — Implemented, partial, and planned capabilities

## Attribution & License

Licensed under the [MIT License](LICENSE). Preserves original copyright `Copyright (c) 2025-2026 Pol Alzina` from upstream `polius/FileSync` (`v.5.3.0`).
