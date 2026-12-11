# Plan: host Spite & Malice on fire-hive.com

## Context
The web port is finished and merged, but it has only been run on the LAN (`doc/WEB_PORT.md` Q1). The goal is to run it in public on the hive, set up the same way as the other apps:
- **Game:** `https://cards.fire-hive.com`, on its own LXC that runs the server and the in-process bot.
- **Landing page:** a static page on the main site at `https://fire-hive.com/cards/`, in the portfolio repo, the same way `/flight/` is done.
- **Stats (later, after prod is up):** game results go to flightstats (`stats.fire-hive.com`) as a second game next to vector-flight.
- **Desktop client:** the pygame client stays LAN-only.

The hive "as-built" setup is done by hand. There's no IaC: the runbook is `hive-ops/docs/promote-to-hive.md`, and the gaps found later are in `hive-ops/docs/hive-as-built-2026-11-02.md` (TODO list, lines 1639–1643). flightstats (LXC 127) is the closest example to copy.

## Request path
```
browser ─https/wss─> Cloudflare (proxied A "cards") ─> central-proxy LXC 120 (.45, TLS, cert fire-hive.com-0001)
   ─http─> cards LXC 129 (.56) nginx :80
             ├─ /     → 127.0.0.1:3001 → container :8080 (Server.py SERVE_WEB, web/dist)
             └─ /ws   → 127.0.0.1:3002 → container :5551 (WebSocket, Upgrade headers)
   LAN only: 192.168.86.56:5550 → container :5550 (pygame TCP; the router forwards only 80/443, so it can't be reached from outside)
(Phase D) Cards container ─POST /api/v1/ingest─> flightstats (http://flightstats.lab, LAN)
```

## Step 0: save this plan
Copy this plan into the repo as `Cards/Cards/doc/HOSTING_PLAN.md`, next to `WEB_PORT.md`, and link it from `doc/WEB_PORT.md` Q1.

## Phase A: Cards repo (`Cards/Cards/`, code changes)
> **Status (2026-12-10): done** on branch `deploy/hive-hosting`, not merged. Checked: 97 Python tests on Python 3.12, 22 web unit tests, both image builds (the CI build bakes `/ws`, the default build keeps `:5551`), the image's healthcheck, a bot game over WebSocket in the container, no log files written, and both compose files validate. Also added: `LOG_PATH=-` / `LOG_DIR=-` mean stdout only. Merging to `main` before Phase B exists will push the image but fail the deploy steps.

1. **Run the `/hive-ops-deploy` audit** on the repo, then fix what it reports.
   - **`docker-compose.yml`:**
     - image `ghcr.io/raymon-lange/cards:${IMAGE_TAG:-latest}`
     - `env_file: .env`, json-file logging (10m×3), external `frontend` network, no `container_name`
     - ports `127.0.0.1:3001:8080`, `127.0.0.1:3002:5551`, `5550:5550`
     - no volumes: logs go to stdout only (Docker json-file rotation + Vector to Better Stack); the container keeps no data
     - healthcheck: python `urllib` GET `http://127.0.0.1:8080/`
     - pass `BOT_DELAY` and `RECONNECT_GRACE` through
     - Keep the current local-run setup as `docker-compose.dev.yml` (from `/hive-ops-local-dev`) so `docker compose up` still works on the laptop.
   - **`.env.example`:** `APP_NAME=cards`, `APP_DOMAIN=cards.fire-hive.com`, `COMPOSE_PROJECT_NAME`, `STORAGE_MODE`, `STORAGE_PATH`, `TZ`, `BOT_POLICY`, `BOT_DELAY`. (Stats vars come in Phase D.)
   - **Scripts:** copy `hive-ops/scripts/deploy.sh` to `scripts/deploy.sh` and add a `deploy.local.sh` stub.
2. **`Dockerfile`:**
   - Move the runtime stage to `python:3.12-slim` (3.9 is past end of life). 3.9 stays the minimum for local development.
   - Add `ARG VITE_WS_URL=` with an **empty default** to the node stage, so local and LAN builds keep connecting to `<host>:5551`. Only CI passes `--build-arg VITE_WS_URL=/ws`, so the GHCR image connects to `wss://cards.fire-hive.com/ws` (`web/src/net.ts:10-15` already handles a value that starts with `/`).
   - Exclude `tests/`, `doc/` and `.env` in `.dockerignore` (`site/` moves to portfolio).
3. **`.github/workflows/deploy.yml`** from the hive-ops template:
   - runs pytest (`SDL_VIDEODRIVER=dummy`) and `npm test` in `web/`
   - deploys on **every push to `main`**; games in progress are dropped by the restart, which is accepted
   - builds with `--build-arg VITE_WS_URL=/ws` and pushes to GHCR (`ghcr.io/raymon-lange/cards`, `latest` + SHA). Docker Hub (`scripts/build_and_push_docker.sh`) is no longer used for deploys
   - joins Tailscale (`tag:ci`), copies `docker-compose.yml` and `scripts/` over scp, then runs `scripts/deploy.sh` over ssh
   - Repo secrets: `SSH_HOST`, `SSH_USER`, `SSH_PRIVATE_KEY`, `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_SECRET`.
4. **Docs:** update `doc/WEB_PORT.md` (Q1 hosting, `node:22`), the CLAUDE.md Docker section, and the README "Play online" link. Add `docs/promote-to-hive.md` for cards, which the audit skill generates.

## Phase B: hive-ops, the new LXC (manual, following promote-to-hive)
> **Status (2026-12-10): mostly done.**
> - Done: LXC 129 (`cards`, .56, 2 cores, 1 GB, 16 GB, TUN), the bootstrap (Docker, `deploy` user, key `~/.ssh/cards_deploy`, networks), local nginx, monitoring agents, Pi-hole `cards.lab`, the certificate SAN, the central-proxy block (backup at `/etc/nginx/central-proxy.bak-2026-12-10-cards`), `.env`, and Tailscale installed.
> - hive-ops branch `cards-lxc`: Prometheus targets and the Better Stack monitor (not pushed).
> - Left for the operator: `tailscale up`, the Cloudflare A record, GitHub secrets, a GHCR login or public package, the first deploy, `betterstack-sync.py --apply`, the logs agent token, and the as-built doc.

1. **Create the LXC in Proxmox:**
   - VMID **129** (128 is taken by the stopped `flightstats-perf` LXC), hostname `cards`, Ubuntu 24.04, unprivileged, `nesting=1,keyctl=1`
   - 1–2 cores, 1 GB RAM, 8 GB disk
   - static IP **192.168.86.56** (confirmed free, outside the router's DHCP pool)
   - TUN lines in `/etc/pve/lxc/129.conf` before the first start
2. **Bootstrap:** install Docker, create the `deploy` user (in the docker and sudo groups), deploy key `~/.ssh/cards_deploy`, `docker network create frontend backend`, Tailscale, and `docker login ghcr.io` (read:packages PAT, tracked in `monitoring/cred-exporter/credentials.json`).
3. **Local nginx** (`/etc/nginx/sites-available/cards`):
   - remove the default site
   - `/` → `127.0.0.1:3001`
   - `/ws` → `127.0.0.1:3002` with `proxy_http_version 1.1`, `Upgrade`/`Connection "upgrade"` and `proxy_read_timeout 3600s`
   - `/nginx_status`
4. **DNS:** Pi-hole `cards.lab → .56`, and a Cloudflare A record `cards` (proxied; Cloudflare passes WebSockets through).
5. **Central proxy:**
   - a new `cards.fire-hive.com` 443 block with the same Upgrade headers and long read timeout (copy the n8n block's WS lines), plus `cloudflare-realip.conf`
   - add the hostname to the :80 redirect, then check with `grep` that it appears exactly twice
   - certbot `--cert-name fire-hive.com-0001` with all the existing `-d` plus `cards.fire-hive.com`
6. **First deploy:** write `.env` by hand at `/home/deploy/cards/.env`, then push to `main` to trigger CI.
7. **Monitoring:**
   - agents compose (`monitoring/agents/docker-compose.nginx.yml`)
   - Prometheus node, cadvisor and nginx jobs plus relabels
   - blackbox target `https://cards.fire-hive.com`
   - Better Stack monitor in `betterstack/monitors.json` → `betterstack-sync.py --apply`
   - logs-agent
8. **Records:** add a changelog row and an LXC table row to the as-built doc.

## Phase C: portfolio (`portfolio/`, fire-hive.com)
> **Status (2026-12-11): done on branches.** Cards branch `landing-to-portfolio`: `site/` deleted, gif generators in `scripts/` with `--out`, and the in-game waiting text no longer says "on your network". Portfolio branch `cards-landing`: page at `cards/`, Play buttons link to the game, canonical/og/Umami tags, nginx `/cards` redirect, Dockerfile, sitemap and project card.

- **Move** `Cards/Cards/site/{index.html,style.css,script.js,assets}` to `portfolio/cards/` and delete them from Cards. Portfolio is the only home for the page.
- Move the gif generators (`site/make_gif.py`, `make_gif_display.py`) to `Cards/Cards/scripts/` with an output-path option; regenerated gifs are committed to portfolio.
- Point the "Play in browser" buttons (`site/index.html:36,:202`) at `https://cards.fire-hive.com` and remove the "Soon" badge.
- Add `COPY cards /usr/share/nginx/html/cards` to `portfolio/Dockerfile`.
- Add `/cards/` to `sitemap.xml` and a card to `projects.html`, linking `projects/cards.md`.
- The Cards README links to `https://fire-hive.com/cards/` instead of carrying its own page.

## Phase D (after prod is up and stable): stats to flightstats
Deferred: do this only once cards.fire-hive.com is live and verified.

1. **Stats reporter (Cards repo):** new file `stats_reporter.py`, standard library only.
   - **Switch:** `report(run)` puts the run on a queue. If `FLIGHTSTATS_URL` is unset it does nothing, so tests and local dev aren't affected.
   - **Sending:** a daemon thread batches runs and POSTs `{device, runs}` with `X-Game-Key`. It retries with backoff on 429/5xx and drops the run on 400/401. The rules follow `vector-flight/stats/docs/api.md`.
   - **Hook in `Server.py`:** one helper, called after `board.play` in both the WS path (~`Server.py:476`) and the TCP `threaded_client`.
     - It notices `board.winner` going from `None` to set and reports **after** releasing `room.lock`.
     - In `remove_room`, a game with no winner is reported as `quit`.
     - `_rematch` starts a fresh run.
   - **What a run contains:**
     - One run per **human** seat. The bot seat isn't reported.
     - `mode` is `bot` or `pvp`, `outcome` is `win`, `loss` or `quit`.
     - `score` = cards that seat played from its goal pile.
     - `stats`: turns, cards to field, discards, goal cards left (own and opponent), plus `bot_policy` as a mode detail.
     - `duration_ms` and `started_at` (tracked on `Room`).
     - `device` = `{id: per-seat uuid, platform: "web" or "desktop"→"web", app_version: git tag}`.
   - **Tests:** `tests/test_stats_reporter.py` with a local fake HTTP server. It covers the payload shape, the switch-off when unset, a win/loss/quit from a scripted game, and that nothing is sent while the room lock is held.

### flightstats side (`vector-flight/stats`)
- Add a `cards` entry to `stats/config/games.json`: slug `cards`, name "Spite & Malice", modes `bot`/`pvp`, the declared stats above, no `endless`, no boards.
- On the flightstats LXC, set `FLIGHTSTATS_GAME_KEY_CARDS=fs_pub_…` in `.env` and redeploy. Put the same key in the cards LXC `.env` as `FLIGHTSTATS_KEY`.
- No CORS change, because the data is sent server to server.
- **Known limitation:** the location dashboard will be empty for Cards. Location comes from Cloudflare headers on the ingest request, and these requests come from the server rather than the player's browser.

- Add `FLIGHTSTATS_URL` / `FLIGHTSTATS_KEY` to the cards LXC `.env` and redeploy; Stats is off until then.

## Decisions (grilling, 2026-12-10)
| Question | Decision |
|---|---|
| Image registry | GHCR, like every other hive app |
| Games running during a deploy | Dropped; CI deploys on every push to `main` |
| Server log files | stdout only, no `./logs` volume, no persistent data, no backups |
| Landing page home | `portfolio/cards/` only; deleted from Cards |
| `VITE_WS_URL` | Empty default in the Dockerfile; CI sets `/ws` |
| Monitoring | Full hive standard |
| LXC IP | 192.168.86.56 confirmed free |
| Python in the image | `python:3.12-slim` |

## Out of scope
- Abuse limits (room caps, per-IP limits, WebSocket Origin allowlist). The server launches without them.
- Keeping games alive across deploys or restarts.

## Order
Step 0 (save plan) → A (compose/Dockerfile/CI) → B (LXC + proxy, first deploy) → C (landing page live last, so Play never points at a dead link) → D (stats, once prod is stable).

## Verification
- **Locally:**
  - `python -m pytest -q tests/` and `scripts/run_web_tests.sh` pass.
  - `docker compose -f docker-compose.dev.yml up --build` works.
- **On the LXC:**
  - `curl -I http://cards.lab/` returns 200.
  - `docker compose ps` shows the container healthy.
  - The pygame client connects to `192.168.86.56:5550` from the LAN, and `nc` to the public IP on 5550 fails.
- **Public:**
  - `https://cards.fire-hive.com` loads, and DevTools shows `wss://cards.fire-hive.com/ws` connected.
  - Check on a laptop and a phone (on cellular, off the LAN): a bot game; a pvp game between two browsers; refresh mid-game resumes; rematch works.
  - Leave a game idle for more than 2 minutes and confirm the WS stays connected, which tests the timeouts.
- **Stats (Phase D):** with `FLIGHTSTATS_URL` pointed at a local flightstats first, then prod, the runs show up in the flightstats admin under the "cards" game with the right win/loss and mode.
- **Monitoring:** Prometheus targets are UP, the blackbox probe is green and the Better Stack monitor is green.
- **Main site:** `https://fire-hive.com/cards/` renders and its Play button opens the game.
