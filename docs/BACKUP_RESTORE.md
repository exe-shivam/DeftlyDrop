# Backup & Restore Guide — DeftlyDrop

## What Is Stored
- **Mode A:** Nothing is persisted on disk.
- **Mode B:** SQLite database at `DEFTLYDROP_DB_PATH` (`/data/deftlydrop.db` in Docker, stored in the `deftlydrop_data` volume) and the TURN/ticket signing key at `/keys/secret` (stored in the `keys` volume).

## Online SQLite Backup

Use SQLite's `.backup` command (safe with WAL mode while the container is running):

```bash
docker exec deftlydrop-app python3 -c "
import sqlite3
src = sqlite3.connect('/data/deftlydrop.db')
dst = sqlite3.connect('/data/deftlydrop.backup.db')
src.backup(dst)
dst.close(); src.close()
"
docker cp deftlydrop-app:/data/deftlydrop.backup.db ./deftlydrop.backup.db
```

## Restore

1. Stop the app container (`docker compose -f deploy/docker-compose.yml stop deftlydrop`).
2. Copy the backup into the `deftlydrop_data` volume as `/data/deftlydrop.db` (removing any stale `-wal`/`-shm` files).
3. Start the container (`docker compose -f deploy/docker-compose.yml start deftlydrop`).
