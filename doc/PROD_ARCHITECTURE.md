# Production architecture: C1 / C2

This describes the infrastructure for running Spite & Malice in production on the hive. It follows [HOSTING_PLAN.md](HOSTING_PLAN.md).

The diagrams use the [C4 model](https://c4model.com):
- **C1 (System Context)** shows who uses the system and which outside systems it depends on.
- **C2 (Container)** shows the processes the system is made of and how they talk to each other. Because this document is about infrastructure, the containers are grouped by the host or LXC they run on.

The diagrams are written in Mermaid C4 and render on GitHub.

Status: **planned**. Flightstats reporting is Phase D and will be added once production is running. In the diagrams it is labelled "(Phase D)".

---

## C1: System Context

```mermaid
C4Context
  title C1 - Spite & Malice in production (fire-hive.com)

  Person(player, "Online player", "Plays in a desktop or phone browser, against the bot or another player")
  Person(lanPlayer, "LAN player", "Runs the pygame desktop client on the home network")
  Person(operator, "Operator", "Deploys and monitors the hive")

  System(cards, "Spite & Malice", "Game server, built-in bot and browser client at cards.fire-hive.com")

  System_Ext(cloudflare, "Cloudflare", "DNS, proxied A record, edge TLS, passes WebSockets through")
  System_Ext(hive, "Hive shared infrastructure", "central-proxy nginx, Pi-hole, Prometheus/Grafana, Tailscale")
  System_Ext(portfolio, "fire-hive.com main site", "Static landing page at /cards/")
  System_Ext(github, "GitHub + GHCR", "Source, Actions CI and the container image")
  System_Ext(betterstack, "Better Stack", "Uptime monitors, log shipping")
  System_Ext(flightstats, "flightstats", "stats.fire-hive.com play stats (Phase D)")

  Rel(player, portfolio, "Reads landing page", "HTTPS")
  Rel(player, cloudflare, "Plays game", "HTTPS + WSS")
  Rel(cloudflare, hive, "Forwards", "HTTPS")
  Rel(hive, cards, "Proxies", "HTTP + WS")
  Rel(lanPlayer, cards, "Plays", "TCP 5550, LAN only")
  Rel(operator, github, "Pushes to main")
  Rel(github, cards, "Deploys image", "Tailscale SSH")
  Rel(hive, cards, "Scrapes metrics")
  Rel(betterstack, cloudflare, "Probes cards.fire-hive.com")
  Rel(cards, flightstats, "Game results (Phase D)", "HTTP, X-Game-Key")

  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

### Actors and external systems

| Element | Role | Notes |
|---|---|---|
| Online player | Plays in a browser | Gets there from `fire-hive.com/cards/` or straight to `cards.fire-hive.com` |
| LAN player | Plays with the pygame client | Port 5550 is never forwarded. The pickle protocol isn't safe to put on the internet |
| Operator | Runs deploys and on-call | Pushes to `main`. Sets up the LXC, proxy and DNS by hand from `hive-ops/docs/promote-to-hive.md` |
| Cloudflare | Public DNS and edge | Proxied A record `cards` points at the home IP. The router forwards only 80 and 443 |
| Hive shared infrastructure | The central proxy and the platform services | central-proxy LXC 120 terminates TLS with the shared `fire-hive.com-0001` cert. Pi-hole gives `cards.lab`. The monitoring LXC 122 scrapes the agents |
| fire-hive.com main site | Landing page | `portfolio` repo, firehive LXC 110. A static `/cards/` folder, done the same way as `/flight/` |
| GitHub + GHCR | Build and release | Actions runs the tests, builds `ghcr.io/raymon-lange/cards`, then deploys over Tailscale |
| Better Stack | Outside view | An HTTPS uptime monitor, and logs shipped by the Vector logs agent |
| flightstats | Play stats (Phase D) | `games.json` slug `cards`. Results are sent server to server, so no CORS change is needed |

---

## C2: Containers (grouped by host)

```mermaid
C4Container
  title C2 - Spite & Malice production containers

  Person(player, "Online player", "Browser")
  Person(lanPlayer, "LAN player", "pygame client")

  System_Ext(cloudflare, "Cloudflare", "Edge, DNS, WS passthrough")

  Container_Boundary(browser, "Player's browser") {
    Container(spa, "Web client", "TypeScript, Vite build", "Renders the board, connects to wss://cards.fire-hive.com/ws (CI builds with VITE_WS_URL=/ws). Keeps its seat token in sessionStorage")
  }

  Container_Boundary(lxc120, "central-proxy - LXC 120 - 192.168.86.45") {
    Container(central, "Central nginx", "nginx", "server block for cards.fire-hive.com: TLS, Cloudflare real-IP, Upgrade headers, proxy_read_timeout 3600s")
  }

  Container_Boundary(lxc129, "cards - LXC 129 - 192.168.86.56") {
    Container(localNginx, "Local nginx", "nginx :80", "/ to 127.0.0.1:3001, /ws to 127.0.0.1:3002 (WS upgrade), /nginx_status")
    Container(server, "Cards server", "Python 3.12, Docker image ghcr.io/raymon-lange/cards", "Server.py: HTTP :8080 serves web/dist, WS :5551 for the game, TCP :5550 for pygame. Rooms, pairing queue, 60s reconnect grace")
    Container(bot, "Bot", "Python thread in the server process", "Agent via LocalTransport, BOT_POLICY=goal-seeking, BOT_DELAY")
    Container(agents, "Monitoring agents", "Docker", "node_exporter :9100, cadvisor :8080, nginx_exporter :9113, Vector logs agent")
  }

  Container_Boundary(lxc110, "firehive - LXC 110 - 192.168.86.21") {
    Container(landing, "Portfolio site", "nginx:alpine", "Static /cards/ landing page, Play button links to cards.fire-hive.com")
  }

  Container_Boundary(lxc122, "monitoring - LXC 122 - 192.168.86.50") {
    Container(prom, "Prometheus + Grafana", "Docker", "node, cadvisor and nginx jobs, blackbox probe of https://cards.fire-hive.com")
  }

  Container_Boundary(lxc127, "flightstats - LXC 127 - 192.168.86.54") {
    Container(stats, "flightstats", "Node 22, Express, SQLite", "POST /api/v1/ingest (Phase D)")
  }

  Rel(player, spa, "Uses")
  Rel(spa, cloudflare, "Page and game", "HTTPS, WSS /ws")
  Rel(player, cloudflare, "Landing page", "HTTPS fire-hive.com/cards/")
  Rel(cloudflare, central, "Forwards", "HTTPS 443")
  Rel(central, localNginx, "cards.fire-hive.com", "HTTP + WS upgrade")
  Rel(central, landing, "fire-hive.com", "HTTP")
  Rel(localNginx, server, "Proxies", "127.0.0.1:3001 to :8080, 127.0.0.1:3002 to :5551")
  Rel(lanPlayer, server, "Plays", "TCP 192.168.86.56:5550, pickle")
  Rel(server, bot, "Runs bot seat", "in-process, room.lock")
  Rel(prom, agents, "Scrapes", "HTTP, LAN")
  Rel(server, stats, "Game results (Phase D)", "HTTP flightstats.lab")

  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="2")
```

### Container details

| Container | Host | Image / runtime | Listens | Exposed to | Config |
|---|---|---|---|---|---|
| Web client | Player's browser | `web/dist`, built in the Dockerfile's node stage | none | n/a | `VITE_WS_URL=/ws`, passed by CI at build time |
| Central nginx | LXC 120 | host nginx | 80, 443 | Internet, through the router | `/etc/nginx/sites-available/central-proxy` |
| Local nginx | LXC 129 | host nginx | 80 | LAN and central proxy | `/etc/nginx/sites-available/cards` |
| Cards server | LXC 129 | `ghcr.io/raymon-lange/cards:<sha>` | 8080, 5551, 5550 in the container | 127.0.0.1:3001, 127.0.0.1:3002, LAN :5550 | `/home/deploy/cards/.env`: `BOT_POLICY`, `BOT_DELAY`, `RECONNECT_GRACE`, `SERVE_WEB=1`. Logs to stdout only, no volumes |
| Bot | LXC 129, inside the server | thread | none | none | `BOT_POLICY`, `BOT_DELAY` |
| Monitoring agents | LXC 129 | `monitoring/agents/docker-compose.nginx.yml` | 9100, 8080, 9113 | LAN (Prometheus) | hive-ops |
| Portfolio site | LXC 110 | `ghcr.io/raymon-lange/portfolio` | 3000 behind local nginx | central proxy | `portfolio/Dockerfile` adds `COPY cards` |
| flightstats | LXC 127 | `ghcr.io/raymon-lange/flightstats` | 3000 behind local nginx | LAN, and public as stats.fire-hive.com | `FLIGHTSTATS_GAME_KEY_CARDS` (Phase D) |

Host port 8080 on the cards LXC is taken by cadvisor. That's why the game's HTTP port is published on 127.0.0.1:3001 and not on 8080.

---

## Key flows

1. **Page load:** browser → Cloudflare → central nginx (TLS) → cards nginx `/` → `Server.py` static handler → `web/dist`.
2. **Game session:** the web client opens `wss://cards.fire-hive.com/ws` → Cloudflare → central nginx (Upgrade) → cards nginx `/ws` → WS :5551. It sends `join:<bot|pvp>:<name>` and gets back a seat `token`. After that the server pushes a JSON `Board.to_view` snapshot after every change.
3. **Reconnect:** the browser refreshes or the network drops → `resume:<token>` within `RECONNECT_GRACE` (60 s). This needs long `proxy_read_timeout` values at **both** nginx hops so idle games aren't cut off.
4. **Bot game:** the server seats the `Agent` in-process through `LocalTransport`, under `room.lock`. The bot makes no network traffic.
5. **Deploy:** every push to `main` (games in progress are dropped) → Actions runs pytest and the web unit tests → builds and pushes to GHCR → joins Tailscale (`tag:ci`) → scp copies the compose file and scripts → ssh runs `scripts/deploy.sh` (`compose pull && up -d`).
6. **Observe:** Prometheus scrapes the agents, the blackbox exporter and Better Stack probe `https://cards.fire-hive.com`, and Vector ships the logs.
7. **Stats (Phase D):** at game end, the server queues one run per human seat and POSTs it to `http://flightstats.lab/api/v1/ingest` after releasing `room.lock`.

## Trust boundaries and risks

- **The internet reaches the hive only on 80 and 443**, through Cloudflare and the central proxy. TCP 5550 (pickle) stays on the LAN. The container's 8080 and 5551 are bound to 127.0.0.1 and are reached only through the local nginx.
- **The server validates every command** (`Board.isLegal`), and the WS `max_size` is 4096 bytes. There are no accounts. A seat token is a bearer secret for 60 s after a disconnect.
- **The server keeps no state on disk.** A redeploy or restart ends every game in progress; this is accepted.
- **Out of scope:** abuse limits (room caps, per-IP limits, Origin allowlist). The server launches without them.
- **Single points of failure:** the central-proxy LXC, the home uplink, and the single Cards container. All of these are accepted for a hobby game.
- **Backups:** none needed for Cards: it has no volumes, and logs go to stdout (Docker rotation + Better Stack). In Phase D, play history lives in flightstats' SQLite.
