# License Audit — DeftlyDrop

- **Audit Date:** 2026-12-19
- **Upstream Commit:** `39657b700940eaeb12bc17a5803083fb573066ea` (`polius/FileSync` `v.5.3.0`)
- **Project License:** MIT License (`Copyright (c) 2025-2026 Pol Alzina`; DeftlyDrop additions `Copyright (c) 2026 Deftly Solutions / Shivam Jaiswal`)

## 1. Upstream & Bundled Asset Audit

| Asset / Dependency | License | Commercial-Use Compatible? | Action Taken |
|---|---|---|---|
| `polius/FileSync` core code | MIT | Yes | Preserved `LICENSE` & Pol Alzina copyright |
| `@noble/post-quantum` 0.8.0 | MIT | Yes | Retained in `web/js/vendors/pq.js` |
| `@noble/ciphers`, `hashes`, `curves` 2.5.0 | MIT | Yes | Retained in `web/js/vendors/pq.js` |
| `uqr` 0.1.3 | MIT | Yes | Retained in `web/js/vendors/uqr.js` |
| `client-zip` 2.x | MIT | Yes | Retained in `web/js/vendors/client-zip.min.js` |
| Bootstrap Icons 1.11.3 | MIT | Yes | Retained in SVG sprite |
| Public Sans & Acme fonts | SIL OFL 1.1 | Yes | Retained in `web/assets/fonts/` |
| `web/assets/comic.png`, `comic-dark.png` (xkcd #949) | **CC BY-NC 2.5** | **NO (Non-Commercial)** | **Flagged for removal** before commercial distribution |
| `web/assets/filesync.png`, `icon.png`, `video-poster.png` | MIT (upstream brand assets) | Yes (but upstream trademark/brand) | Replace with DeftlyDrop brand assets |

## 2. Python & Node Dependencies

- **Python (`api/requirements.txt`):** `fastapi==0.168.1` (MIT), `uvicorn[standard]==0.57.0` (BSD-3-Clause), plus stdlib `sqlite3`, `hashlib`, `hmac`, `secrets`, `ipaddress`, `urllib.request`. All permissive and MIT-compatible.
- **Node (`package.json` devDependencies):** `esbuild`, `eslint`, `globals`, `@noble/*` — all MIT.

## 3. Verdict

**COMPLIANT** once `web/assets/comic*.png` (CC BY-NC 2.5) and upstream FileSync brand images are removed/replaced, and `LICENSE` + `docs/ATTRIBUTION.md` + `docs/THIRD_PARTY_NOTICES.md` are included.
