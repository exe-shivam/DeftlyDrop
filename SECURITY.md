# Security

DeftlyDrop preserves the post-quantum transport and threat model of upstream [FileSync](https://github.com/polius/FileSync) and adds server-side governance controls for Mode B Managed Workspaces. See [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md) for the full threat model.

## Post-quantum claim

DeftlyDrop's **secure links** encrypt file contents, file metadata, and room messages end-to-end with **AES-256-GCM** under keys derived from a **hybrid X-Wing handshake (X25519 + ML-KEM-768)** and a **256-bit room key** in the URL fragment (`#<key>`). Browsers never send URL fragments to the server.

A link without the key shows as **Room ID only** in the UI: it is PQ-encrypted against passive recording, but **unauthenticated** against an active signaling MITM. Secure links are never silently downgraded.

## Mode B Privacy Boundary

- Mode B workspaces store **metadata only** (room IDs, byte totals, file counts, status, timestamps, and audit events).
- Workspace administrators **cannot** decrypt or access encrypted file contents transferred between peers.
- Outbound webhooks enforce strict SSRF protections (HTTPS-only by default, DNS resolution checks blocking loopback, RFC1918, link-local/cloud metadata, CGNAT, and redirects disabled).

## Reporting

Please report suspected vulnerabilities privately through GitHub's security advisory feature on `https://github.com/exe-shivam/DeftlyDrop`.
