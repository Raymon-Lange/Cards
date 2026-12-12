# Plan: Web port of Spite & Malice

> **Status (2026-12-10):** M3 done apart from one last check: the full Docker run on the LXC (see below). Public hosting at cards.fire-hive.com is planned in [HOSTING_PLAN.md](HOSTING_PLAN.md); it replaces the LAN-only answer to Q1.
>
> M3 delivered: sounds (card drop, shuffle) with mute and volume, a "turn your phone sideways" hint, Vitest unit tests (`web/tests/unit`), a Playwright smoke test (`web/tests/e2e`, run via `scripts/run_web_tests.sh`), a multi-stage Docker build serving the page on 8080, and a "Play in browser" section on the marketing site.
>
> M3 notes:
> - `docker-compose.dev.yml` (was `docker-compose.yml`, which is now the production file) maps the page as `${WEB_PORT:-8080}`; the WebSocket must stay on host port 5551, because the page connects to `<page host>:5551`. `scripts/manage_server.sh` gained `--web-port`, and `--port` now maps to the container's 5550.
> - The built-in static server no longer logs every request.
>
> Earlier status: M1 and M2 done. You can play the bot or another person in the browser. A refresh or dropped connection resumes the same game within 60 s; rematch, leaving, names and chat all work. M3 (polish, sounds, Vitest/Playwright, Docker) is next.
>
> Also done along the way: the King-as-represented-rank display, the `goal-seeking` bot policy (default for the web bot, 68% vs greedy) and the fix for the deck running out (house rule: unfinished centre piles are reshuffled when the deck and dump are empty).
>
> Changes from the plan made during M2:
> - Games are `Room` objects with `Seat`s, replacing the separate `games` / `game_locks` / `subscribers` dicts.
> - A player still *waiting* for an opponent who disconnects leaves the queue straight away (no grace), so nobody gets paired with a ghost.
> - Opening deals and name changes bump `Board.version`. Without this, the first player sometimes stayed on "Waiting for an opponent".
> - The fresh deal is broadcast before the bot starts, so players always see the opening position.
> - Chat messages carry an `id` and the sender's `player`, for unread counts.
> - Pygame/TCP opponents can't send `rematch::`, so an online rematch against a pygame player won't start.
>
> Changes from the plan made during M1:
> - `Board.version` is bumped on every accepted change, and clients drop snapshots that aren't newer (broadcasts from several threads can arrive duplicated or out of order).
> - The web client copies no assets: `web/public/assets` is a symlink to `Cards/assets`, and Vite follows it on build.
> - The WebSocket accepts only `move`/`discard`/`chat` (no `deal`/`start`, which would let a client refill its hand).
> - Pairing now uses a "waiting game" slot instead of an odd/even counter. The test fixture waits for the server log rather than probing the port; the probe used to take a player slot, which broke `test_two_clients_receive_player_id_and_game_starts`.

## Context
The game runs today as a pygame desktop client that talks to `Server.py` over raw TCP using `pickle`. The goal is to make it playable in a browser, both **against the bot** and **online 2-player**. The pygame client and `Agent.py` must keep working.

What stops a browser from joining today:
1. **Browsers can't open raw TCP sockets or read `pickle`.** They can use WebSockets and JSON.
2. **The server doesn't check moves.** Rule checks happen only in the client, in `Board.playCard` (`Game.py:205`, using pygame rect collisions). `Board.play` (`Game.py:33`) applies any command it receives.
3. **Each player gets the full `Board`**, including the opponent's hand and the deck order.
4. **Any disconnect deletes the game** (`Server.py:160-167`). In a browser, a page refresh or a sleeping phone would cause that.
5. **The server has no bot.** `Agent.py` only runs as a separate process that connects over the network.

**We extend the existing server rather than writing a new one.** `Server.py` already uses one thread per connection, and the `websockets` library has a thread-based *sync* server (`websockets.sync.server`) that fits that model. `Server.py` gets a second listener (WebSocket on :5551) that shares the same `games` dict, lock and pairing. The TCP/pickle listener on :5550 is unchanged, and browser and pygame players can join the same game.

## Decisions (from the grilling session)
| # | Topic | Decision |
|---|---|---|
| Q1 | Hosting | Proxmox LXC running Docker, **home network only** for now: `http://<lxc-ip>:8080` and `ws://<lxc-ip>:5551`. No TLS or proxy. The client works out its WS URL from `location`, so a reverse proxy (e.g. Caddy) and `wss://` can be added later without code changes. |
| Q2 | Disconnects | **Seat token plus 60 s grace period** for WS clients. TCP clients keep today's behavior. |
| Q3 | Devices | **Desktop and phones, either way up.** One scaled layout (CSS `clamp()`); a phone held upright gets a portrait layout with five cards per row (the landscape cards were too small on an iPhone 14/15). Chat is a toggle drawer on small screens. |
| Q4 | Input | **Drag and drop plus tap-tap**, with legal targets highlighted in both modes. |
| — | Rules in the client | **No TS copy of the rules.** The server sends `legalTargets` per playable card, so the server is the only place the rules live. |
| Q5 | Game end | Win overlay with **Rematch** and **Menu**. Against the bot, rematch starts straight away; online, both players must press Rematch. Uses a real `Board.reset()`. |
| — | Names | A name field in the web menu (`localStorage`) is sent with the join message and used in chat and the overlay. Default is "Player N". |
| Q6 | Testing | pytest for Python, **Vitest** for TypeScript, plus **one Playwright smoke test**. |
| Q7 | Order | **M1 bot → M2 online → M3 polish.** Each milestone is playable and tested before the next starts. |

## Technology
- **Game rules:** the existing `Game.py`, plus validation, `to_view`, `legalTargets` and `reset`.
- **Transport:** `websockets` (sync API) inside `Server.py`. Commands keep the `action:value:location` text format; the server replies with JSON and **pushes** a broadcast after every change, so there's no polling.
- **Frontend:** Vite + TypeScript, plain DOM (no framework). Cards are `<img>` elements driven by pointer events, which covers mouse and touch.
- **Static hosting:** a `ThreadingHTTPServer` thread serves `web/dist` on :8080 when `SERVE_WEB=1`; the Vite dev server is used during development.
- **Assets:** the existing `assets/` PNGs, font and sounds, copied to `web/public/assets`.

## Wire protocol (WS :5551)
Client → server (text):
- `join:<mode>:<name>`, where mode is `pvp` or `bot`, or `resume:<token>`
- the existing game commands: `move:<card>:<n>`, `discard:<card>:<n>`, `chat:<name>:<text>`
- `rematch::`, `leave::`

Server → client (JSON):
- `{"type":"joined","playerId":p,"token":"…"}`
- `{"type":"state","view":{…}}` on every change
- `{"type":"rejected","reason":"…"}` for an illegal move
- `{"type":"opponent_status","status":"reconnecting"|"left"|"back"|"wants_rematch"}`

`view` = own hand (each card has `legalTargets`, e.g. `["field:2","discard:0"]`), own goal top card (with `legalTargets`) and count, own discard piles (top card has `legalTargets`), opponent goal top card and count, opponent discard piles, opponent **hand count only**, field piles, deck count, `currentTurn`, `winner`, `ready`, names, chat. A card is `{"rank","suit","id":"5 of Hearts"}`.

---

## M1: Play the bot in a browser

### Game.py
- `Board.isLegal(action, value, location, playerId)` checks rank only, not rects:
  - It must be the player's turn, the game must be `ready`, and there must be no `winner`.
  - `move`: the card must be in the hand, be the goal top (`goal[0]`) or be the top of one of the player's discard piles. An empty field pile takes an Ace or a King; otherwise `ranks.index(rank) == len(pile)` or the card is a King. This is the same rule as `Game.py:220`.
  - `discard`: the card must be in the hand and `0 ≤ location ≤ 3`.
- `Board.play` rejects illegal `move`/`discard` and returns `False`. The pygame client already checks moves locally, so it's unaffected.
- `Board.legalTargets(playerId) -> dict[cardId, list[str]]` is built on `isLegal`.
- `Board.to_view(playerId) -> dict` uses the format above.
- Note: `move()` removes items from `hand` while looping over it (`Game.py:152-157`), and duplicate card ids exist because there are 2 decks. Stop after the first match, as `discard` already does.

### Server.py
- Move the pairing block (`Server.py:179-193`) into `join_game()`. Bot games use a **separate ID counter** (e.g. starting at 1_000_000) so they don't upset TCP pairing.
- Add a per-game `threading.Lock` (`game_locks`) around every `board.play` from TCP, WS and bot threads.
- `ws_handler(ws)` runs in a daemon thread via `websockets.sync.server.serve(…, "0.0.0.0", 5551)` before the TCP accept loop. It keeps `subscribers[gameId] = [(ws, pid)]` and a `broadcast(gameId)` that sends each subscriber its own `to_view(pid)`.
- Fix `Server.py:147` (`board.reset()` doesn't exist). It is replaced by `Board.reset()` in M2.
- Add `websockets` to `requirements.txt`.

### Bot: `bot.py` + `Agent.py`
- `Agent.__init__(…, network=None)` (`Agent.py:36`) doesn't create a `Network` when one is passed in. `find_moves`, `pick_move` and `play_loop` (`Agent.py:98-249`) are unchanged.
- `LocalTransport(board, pid, lock, on_change)` provides `getId()` and `send(cmd)`. `send` runs `board.play` under the lock (unless the command is `get`), then calls `on_change()` (the broadcast), then returns `copy.deepcopy(board)`.
- `start_bot(gameId, policy="greedy")` runs `Agent(…).play_loop(loop_delay=0.8)` in a daemon thread. The policy name is a parameter so a later RL agent (see `MISSION.md` / `doc/RL_AGENT.md`) can plug in.

### Web client: `Cards/web/`
```
web/ index.html, vite.config.ts, package.json, tsconfig.json
     public/assets/…            (copied from Cards/assets)
     src/main.ts                menu (name, Play vs bot, Play online), screen switching
     src/net.ts                 WS wrapper: URL from location (ws://host:5551), join/resume, send, onMessage
     src/cards.ts               card → image path (assets/{Suit}/{Suit}{Rank}.png, back = backs/BackBlue.png)
     src/render.ts              view → DOM: opponent row (goal, 4 discards, hand backs) / field (4 piles + deck count) / own row (goal, 4 discards, hand)
     src/input.ts               pointer events: drag (elementFromPoint on drop) and tap-tap; highlights from legalTargets; snap back if rejected
     src/style.css              green felt, CSS grid, PressStart2P font
```
- Overlays: "Your turn" / "Bot's turn" and the win message.

### M1 verification
- `pytest`: the existing tests pass. Check that `test_game.py:315-332` (discard/move commands) are legal under the new validation and adjust the setup if not.
- New unit tests: `isLegal` (wrong turn, wrong rank, King wild, Ace on an empty pile, card not owned, duplicate ids); `to_view` hides the opponent's hand and the deck; `legalTargets` matches what `isLegal` accepts.
- New `tests/test_ws_integration.py`, using the existing server subprocess fixture and the `websockets.sync.client` API: `join:bot` gets `state`; an illegal move gets `rejected` with no change; the bot moves without input when it's its turn.
- Manual: `python3 Server.py` and `cd web && npm run dev`, then play a full game against the bot.

## M2: Online and robust
- **PvP:** `join:pvp` uses `join_game()`, shared with TCP, so a browser player can be paired with pygame `Display.py`. TCP clients still poll; WS clients get pushes.
- **Reconnect:** on join, issue `secrets.token_urlsafe()`, stored as `seats[token] = (gameId, pid)` and in the client's `sessionStorage`. When a WS client disconnects, mark the seat disconnected, broadcast `opponent_status:reconnecting` and start a 60 s `threading.Timer`. `resume:<token>` within that time re-subscribes and sends state. When the timer fires, delete the game (as today) and send `left`. `net.ts` reconnects automatically with backoff.
- **Rematch:** `Board.reset()` puts a fresh `Deck`, players and field in place and calls `startGame()`. Against the bot, rematch resets straight away and starts a new bot thread (`play_loop` exits once there's a winner). Online, each `rematch::` sets a flag; when both are set, reset and broadcast. `leave::` frees the seat.
- **Names and chat:** names are stored on the Board (`names[pid]`) and appear in the view; the chat panel sends `chat:`.
- **Verification:** WS integration tests for two WS clients pairing, WS + TCP `Network` pairing, resume with a token within the grace period, timeout cleanup and the rematch handshake. Manual: two browser tabs; one browser plus pygame; refresh in the middle of a game.

## M3: Polish and ship
- Phones held sideways: CSS custom properties for card size via `clamp()`, a portrait layout (5 cards per row), a chat drawer, and testing in the DevTools device view.
- Sounds: `carddrop.wav` when a card is placed, `cardsShuffling.wav` on deal. Mute and volume are stored in `localStorage`.
- Tests: Vitest for `cards.ts`, `render.ts` (jsdom, sample view) and `net.ts` (fake socket). One Playwright smoke test: start `Server.py`, open the page, choose Play vs bot, make one legal move, check the board updates. All run from `scripts/run_web_tests.sh`.
- Docker: a multi-stage `Dockerfile` (a `node:22` stage runs `npm ci && npm run build`, then the Python stage copies `web/dist`). Set `SERVE_WEB=1` and `EXPOSE 5550 5551 8080`. Update the `docker-compose.yml` ports. Deploy on the Proxmox LXC with `docker compose up --build`.
- Docs: add a web section to `CLAUDE.md` (commands, ports, protocol); link "Play in browser" from `site/index.html`.

## Critical files
- Modify: `Cards/Game.py`, `Cards/Server.py`, `Cards/Agent.py`, `Cards/requirements.txt`, `Cards/Dockerfile`, `Cards/docker-compose.yml`, `CLAUDE.md`, `Cards/site/index.html`
- New: `Cards/bot.py`, `Cards/web/**`, `Cards/tests/test_ws_integration.py`, `Cards/scripts/run_web_tests.sh`, `Cards/doc/WEB_PORT.md`

## End-to-end verification
1. `export SDL_VIDEODRIVER=dummy && python -m pytest -q tests/` (all green).
2. `cd web && npx vitest run && npx playwright test` (via `scripts/run_web_tests.sh`).
3. On the LXC: `docker compose up --build`, open `http://<lxc-ip>:8080` from a laptop and from a phone held sideways, play against the bot, play online between both devices, refresh in the middle of a game to check resume, and rematch.
