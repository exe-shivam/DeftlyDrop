# Deployment Guide — DeftlyDrop

## Prerequisites
- Docker Engine & Docker Compose v2
- Host networking enabled for `coturn` (Linux native, or Docker Desktop Host Networking enabled)

## Required Firewall Ports

| Port | Protocol | Purpose |
|---|---|---|
| `80`, `443` | TCP | Web UI, `/workspace`, `/api/v1/*`, `/ws` |
| `3478` | TCP + UDP | STUN/TURN signaling |
| `50000–50100` | UDP | TURN media relay range |

## Option A: Local HTTP Test

```bash
docker compose -f deploy/docker-compose.yml up -d --build
```

## Option B: Production HTTPS (Caddy + Coturn)

1. Point your domain's `A`/`AAAA` DNS record to your server.
2. Edit `deploy/Caddyfile` and replace `yourdomain.com` with your domain.
3. Start the stack:

```bash
docker compose -f deploy/docker-compose-ssl.yml up -d --build
```

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` / `SECRET_FILE` | `/keys/secret` | 256-bit secret for TURN HMAC and Workspace Room Tickets |
| `DEFTLYDROP_DB_PATH` | `./data/deftlydrop.db` (`/data/deftlydrop.db` in Docker) | SQLite database path for Mode B |
| `DEFTLYDROP_ADMIN_EMAIL` / `DEFTLYDROP_ADMIN_PASSWORD` | unset | Optional initial admin bootstrap |
| `DEFTLYDROP_EXPOSE_STATS` | `0` | Set `1` to include signaling stats in `/api/health` |
| `DEFTLYDROP_ALLOW_HTTP_WEBHOOKS` | `0` | Keep `0` in production (HTTPS-only webhooks) |
| `TURN_HOST`, `TURN_PORT`, `TURN_EXTERNAL_IP` | auto / `3478` / unset | Override advertised STUN/TURN endpoint |
