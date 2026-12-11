# Spite and Malice

A two-player Spite and Malice card game. You can play it in the browser, in a Pygame desktop client, or against an AI bot. One Python server (`Server.py`) holds the rules, checks every move, and pairs players. Browser and desktop players share the same queue, so they can play each other.

- **Browser client** (`web/`): Vite + TypeScript. Drag and drop or tap-to-play, works on phones held sideways, and supports reconnect, rematch, chat and sound.
- **Desktop client** (`Client.py`): Pygame GUI that talks to the server over TCP.
- **AI agent** (`Agent.py`): plays as a normal client, or inside the server for browser bot games.
- **Play online** at https://cards.fire-hive.com. The landing page, https://fire-hive.com/cards/, lives in the [portfolio](https://github.com/Raymon-Lange/portfolio) repo (`cards/`). Regenerate its animation with `python scripts/make_gif_display.py --out <portfolio>/cards/assets/gameplay.gif` (needs `pillow` and `numpy`; `scripts/make_gif.py` draws a hand-made version instead).

Requires Python 3.9+ and Node 22 for the browser client. Run all commands below from this folder (`Cards/Cards`).

## Quick start

### Docker (everything in one container)
```bash
docker compose -f docker-compose.dev.yml up --build
```
Then open `http://<host>:8080` in a browser. The container serves:

| Port | What |
|---|---|
| 5550 | TCP: desktop client and `Agent.py` |
| 5551 | WebSocket: the browser client (the page always connects to `<page host>:5551`) |
| 8080 | The browser page (set `WEB_PORT=8081` to use a different host port) |

### Local development
```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

export SDL_VIDEODRIVER=dummy   # headless: no display needed for the server
python3 Server.py              # TCP 5550 + WebSocket 5551
```

Then, in another terminal, play in one of these ways:
```bash
# Desktop client (needs a display, so don't set SDL_VIDEODRIVER=dummy here)
python3 Client.py

# Browser client with hot reload: http://localhost:5173
cd web && npm install && npm run dev

# Or build the browser client and let Server.py serve it on :8080
cd web && npm install && npm run build && cd ..
SERVE_WEB=1 python3 Server.py
```

The desktop client connects to `localhost:5550` (see `Network.py`).

## Server

`Server.py` runs three listeners in one process:
- **TCP `:5550`**: clients send plain-text commands and get back a pickled `Board`.
- **WebSocket `:5551`**: browsers send `join:<bot|pvp>:<name>` or `resume:<token>`, then the same commands. The server pushes a JSON view of the board after every change, and that view hides the opponent's hand and the deck.
- **HTTP `:8080`**: serves `web/dist`, only when `SERVE_WEB=1`.

Every `move`/`discard` is checked on the server, and illegal commands are rejected. If a browser drops, it keeps its seat for 60 seconds and can resume. A TCP disconnect ends the game straight away. For the design and protocol details, see [`doc/WEB_PORT.md`](doc/WEB_PORT.md).

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `TCP_PORT` | `5550` | TCP listener port |
| `WS_PORT` | `5551` | WebSocket listener port |
| `WEB_PORT` | `8080` | Static page port (with `SERVE_WEB=1`) |
| `SERVE_WEB` | unset | Set to `1` to serve `web/dist` |
| `RECONNECT_GRACE` | `60` | Seconds a dropped browser keeps its seat |
| `BOT_POLICY` | `goal-seeking` | Policy of the in-server bot: `greedy`, `random` or `goal-seeking` |
| `BOT_DELAY` | `0.8` | Seconds between the bot's moves |
| `LOG_PATH` | `server.log` | Log file; falls back to `/tmp/server.log` if it can't be written. `-` means stdout only (the Docker default) |
| `LOG_DIR` | `logs` | Folder for agent and bot log files. `-` means stdout only (the Docker default) |
| `SDL_VIDEODRIVER` | | Set to `dummy` when running without a display |

### Docker details

Use `docker compose -f docker-compose.dev.yml up --build` (above), or build and run the image yourself:
```bash
docker build -t cards-server .
docker run -p 5550:5550 -p 5551:5551 -p 8080:8080 --name cards-server cards-server
```

The Dockerfile builds the browser client in a Node stage, then runs `Server.py` as a non-root user with `SDL_VIDEODRIVER=dummy` and `SERVE_WEB=1`. To use a different host port, remap the TCP port or the page port, e.g. `-p 6000:5550` or `-p 8081:8080`. **Keep the WebSocket on host port 5551**, because the page expects it there.

Logging: in the container the server and bot log to stdout only (`LOG_PATH=-`, `LOG_DIR=-`), so `docker logs` shows everything and Docker rotates it. Set `LOG_PATH` to a path to also write a file. If that path can't be written, for example because of a host volume with the wrong owner, the server prints a warning and falls back to `/tmp/server.log`.

### Helper scripts

`scripts/manage_server.sh` builds, starts, stops, and shows status and logs for the container:
```bash
scripts/manage_server.sh build
scripts/manage_server.sh start      # builds the image if it's missing
scripts/manage_server.sh stop
scripts/manage_server.sh status
scripts/manage_server.sh logs
```
Options: `--name NAME`, `--image IMAGE`, `--port PORT` (host port for TCP 5550), `--web-port PORT` (host port for the page), `--log-path PATH`, `--dockerfile FILE`.

`scripts/build_and_push_docker.sh` finds the next `1.X` version, then builds and pushes the image:
```bash
scripts/build_and_push_docker.sh --image raymonlange/cards-server --yes
```
`--dry-run` shows the commands without running them, and `--git-tag` also creates a `v1.X` git tag. Production doesn't use this image: see below.

### Production (cards.fire-hive.com)

`docker-compose.yml` is the production file for the hive's cards LXC. On every push to `main`, `.github/workflows/deploy.yml` runs the Python and web tests, builds `ghcr.io/raymon-lange/cards` with `VITE_WS_URL=/ws`, then copies `docker-compose.yml` and `scripts/deploy.sh` to `/home/deploy/cards` over Tailscale and runs the deploy script. A deploy restarts the server, which ends any games in progress. Settings live in `/home/deploy/cards/.env` (see `.env.example`), which is written by hand on the LXC. The full setup is in `doc/HOSTING_PLAN.md` and `doc/PROD_ARCHITECTURE.md`.

Repository secrets for the workflow: `SSH_HOST`, `SSH_USER`, `SSH_PRIVATE_KEY`, `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_SECRET`.

## AI agent

The agent connects as an ordinary TCP client:
```bash
python3 Agent.py --policy goal-seeking --delay 0.3
```

| Policy | Behavior |
|---|---|
| `greedy` | Default for `Agent.py`. Prefers any move to the field. |
| `random` | Picks a random legal move. |
| `goal-seeking` | Looks for plays that empty its goal pile. Wins about 68% of games against `greedy`. Default for the browser bot. |

To play it yourself, start the server, then `Client.py` and `Agent.py`. They get paired with each other.

To compare policies offline (no server, seats alternate each game):
```bash
python3 scripts/compare_policies.py goal-seeking greedy --games 500
```

## Running tests

```bash
export SDL_VIDEODRIVER=dummy
python -m pytest -q tests/                          # all Python tests
python -m pytest -q tests/test_rules.py             # a single file
```

| File | Covers |
|---|---|
| `test_game.py` | Core `Game.py` logic |
| `test_rules.py` | Move validation, Kings, duplicate cards, per-player views, reset, deck refills |
| `test_server_integration.py` | Starts `Server.py` and pairs two TCP clients |
| `test_ws_integration.py` | WebSocket bot and online games, pairing with TCP, resume, rematch, leave, chat |
| `test_agent_goal_move.py`, `test_agent_pick_move.py`, `test_agent_goal_seeking.py` | Agent move selection (no server needed) |

The integration tests start their own server, so port 5550 must be free.

Helper scripts that create or reuse `./venv` and then run pytest (options: `--reuse-venv`, `--no-install`, extra pytest args):
```bash
scripts/run_server_tests.sh
scripts/run_game_tests.sh
```

Browser client tests:
```bash
cd web && npm test           # Vitest unit tests
scripts/run_web_tests.sh     # from Cards/: type-check, unit tests, build, Playwright smoke test
```
The Playwright test starts its own server on ports 15550, 15551 and 18080, so a dev server can keep running. Set `PYTHON=` to an interpreter that has `requirements.txt` installed.

## Rules

### Objective
Be the first to get rid of all the cards in your **goal pile** by playing them to the **field**.

### Setup
The game uses **two standard decks** (104 cards). Each player has:
- A **goal pile** of 7 cards. Only the top card is playable.
- A **hand** of up to 5 cards.
- Up to **4 discard stacks** for temporary card storage.

The **field** has up to **4 shared stacks** in the centre.

### How to play
- Start a field stack with an **Ace** (or a **King** used as an Ace).
- Field stacks build **upward in order**: Ace ➔ 2 ➔ 3 ➔ … ➔ Queen.
- Suits **do not** matter.

You can:
- Play cards from your **hand**, the **top of your goal pile**, or the **top of a discard stack** to the field.
- **Discard** one card from your hand to a discard stack, which ends your turn.

You **cannot**:
- Move cards between discard stacks.
- Move cards off a field stack.
- Play goal cards to discard stacks.

### Special rules
- **Kings are wild.** On the field a King stands for the next card the stack needs, and it is shown as that rank. You can also discard a King without giving it a value.
- **Empty hand:** if you play all five cards in your hand without discarding, you draw 5 more and keep going.
- **Completed stacks:** playing a Queen (or a King as a Queen) completes a stack. Its 12 cards are set aside and later shuffled back into the deck.
- **Running out of cards (house rule):** if the deck and the set-aside cards are both empty, the unfinished field stacks are shuffled back into the deck, so the game can continue.

### Turn flow
1. At the start of your turn, your hand is filled back up to 5 cards.
2. **Make as many plays as you can** to the field.
3. **Discard** one card to a discard stack to end your turn.
4. Players **alternate turns**.

### Starting player
The player whose top goal card is **lower** goes first, with Ace lowest and King highest. On a tie, the second player starts.

### Winning
The first player to **empty their goal pile** wins. In the browser you can then press **Rematch**: against the bot it starts straight away, and online both players must press it.

Have fun playing Spite and Malice, and happy coding!
