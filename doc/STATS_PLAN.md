# Phase D plan: Cards play stats to flightstats

> Approved 2026-12-11, reviewed in a grilling session the same day. Built on branch `stats-reporter`; not switched on yet. Replaces the Phase D sketch in `HOSTING_PLAN.md`.

## Context
cards.fire-hive.com is live and stable (Phases A–C done, logs agent deferred). Phase D sends one flightstats "run" per game a browser player finishes or abandons, so Cards shows up in the stats dashboard next to Vector Flight. The API is described in `vector-flight/stats/docs/api.md`. The aim is the simplest thing that gives useful numbers: losing the odd run is fine.

## Decisions
| Topic | Decision |
|---|---|
| Who reports | `Server.py`, which referees the game, not the browser. It knows the true winner, including bot wins, and sees every abandoned game. |
| Device id and timezone | The browser keeps an anonymous id in localStorage and sends it and its timezone offset in the WebSocket URL. |
| Location | POST over the LAN to `flightstats.lab`, copying the player's `CF-IPCountry`/`CF-Region-Code` from their WebSocket handshake. Checked: neither the central proxy nor the cards nginx strips them, and flightstats reads geo from those headers. Posting via `stats.fire-hive.com` would place every run at the home IP. |
| Seats reported | Browser seats only. TCP clients (pygame, `Agent.py`) are never reported: a human and a bot look the same there. |
| Opponent leaves (clicks Leave, or doesn't come back within the 60 s grace) | The leaver gets `quit`. The player who stayed gets `win` with `stats.forfeit = 1`. Counting true wins = wins − forfeits. |
| Server restart or deploy | Games in progress aren't reported: the server ended them, not the player. |
| Bounces (left before playing a card) | Reported like any other game. |
| Sending | One short thread per finished game: POST the run, retry after 5 s and 30 s, then log and drop it. No queue, no batching, no SIGTERM flush. |
| Bot policy | Sent as the run's `level` (stats must be numbers). `null` in pvp. |
| App sessions ("time in app") | Not sent. A run's `duration_ms` shows how long people play. |
| Play-stats toggle / privacy page | None. |

## Run contents
One run per reported browser seat:
- `id`: a new UUID
- `mode`: `bot` or `pvp`
- `level`: the `BOT_POLICY` value in bot games, `null` in pvp
- `outcome`: `win`, `loss` or `quit`
- `score` = 7 − own goal cards left (the goal pile starts with 7 cards)
- `stats`:
  - `cards_to_field`, `discards`
  - `goal_left`, `opp_goal_left`
  - `forfeit: 1` on forfeit wins only
- `started_at`: when the cards were dealt
- `duration_ms`: capped at 6 h
- `tz_offset_min`: from the browser

`device` = `{id, platform: "web", app_version: <short git sha>}`.

## Changes, Cards repo (`Cards/Cards/`)

**`stats_reporter.py`** (new, stdlib only):
- `report(device, geo, run)` does nothing if `FLIGHTSTATS_URL` or `FLIGHTSTATS_KEY` is unset, so tests and local dev aren't affected.
- Otherwise it starts a daemon thread that POSTs `{device, runs: [run]}` with `X-Game-Key`, plus the `CF-*` headers when known. It tries 3 times (after 0 s, 5 s and 30 s), then logs and drops the run.

**`Game.py`**: per-player counters `cards_to_field` and `discards`, bumped in `Board.play` after an accepted `move`/`discard`. `reset()` recreates the players, so a rematch starts at 0.

**`Server.py`**:
- `Seat` keeps `device_id`, `tz` and `geo`. They're read in `ws_handler` on join and on resume:
  - `?d=<id>&tz=<min>` from `ws.request.path`, with the id validated against `^[A-Za-z0-9_-]{8,64}$` and tz against -840..840
  - `cf-ipcountry`/`cf-region-code` from `ws.request.headers`
  - A seat without a valid id isn't reported.
- `Room` gets `started_at` and `reported`. They're set when the cards are dealt: in `join_game` (second pvp player), in `_join` (bot), and on a rematch.
- **End of game**: detected in `broadcast()`, because all three ways a move is made go through it: WS players, TCP players, and the bot via `bot.LocalTransport`. Under `room.lock`: if `board.winner` is set and the run isn't `reported`, build the runs and set `reported`. After releasing the lock, call `stats_reporter.report`.
- **Leaving**: when a seat leaves or its grace period expires on a dealt, unfinished, unreported game, the leaver gets `quit`. In pvp the other browser seat gets a forfeit `win`. Then the game is marked reported. A pvp room still waiting for an opponent isn't reported.
- A plain `remove_room` from a TCP disconnect or a server shutdown reports nothing.

**Web** (`web/src/net.ts`): `wsUrl()` appends `d=<localStorage "sm.device">&tz=<-getTimezoneOffset()>`. The id comes from `crypto.randomUUID()`, with a `getRandomValues` fallback because plain-http LAN pages aren't a secure context.

**Build and config**:
- `Dockerfile`: `ARG`/`ENV APP_VERSION`.
- `.github/workflows/deploy.yml`: passes `APP_VERSION` = the first 7 characters of `github.sha`.
- `.env.example`: `FLIGHTSTATS_URL=`, with prod set to `http://flightstats.lab/api/v1/ingest`, and `FLIGHTSTATS_KEY=`.
- `docker-compose.yml` already uses `env_file`, so it doesn't change.

**Docs**: a Phase D status line in `HOSTING_PLAN.md` and one line in the `CLAUDE.md` architecture section.

## Changes, flightstats (`vector-flight/stats`)
Add a `cards` game to `config/games.json`:
- name "Spite & Malice"
- modes `bot` and `pvp`
- stats:
  - `cards_to_field`, `discards`: sum and avg
  - `goal_left`, `opp_goal_left`: avg
  - `forfeit`: sum
- no `endless`, no `boards`

The ingest key comes from the Admin page, or from `FLIGHTSTATS_GAME_KEY_CARDS` in the flightstats `.env`.

## Rollout
1. Cards code and tests, then push. Stats stay off because `FLIGHTSTATS_URL` is unset in prod.
2. Push the flightstats `games.json` change; vector-flight CI deploys it.
3. From inside the cards container, check that `flightstats.lab` resolves and answers. If it doesn't, use `192.168.86.54`.
4. Add `FLIGHTSTATS_URL` and `FLIGHTSTATS_KEY` to `/home/deploy/cards/.env` and restart the container. Ask before editing either server's `.env`.

## Verification
- **`tests/test_stats_reporter.py`**, against a local fake HTTP server:
  - the payload matches the API schema
  - nothing is sent when the reporter is off
  - `CF-*` headers are forwarded
  - a 5xx is retried, and the run is dropped after 3 tries
- **Server tests** with `FLIGHTSTATS_URL` pointing at the fake server:
  - a bot win is reported as `loss`
  - a pvp game reports `win` for one seat and `loss` for the other
  - `leave::` mid-game: the leaver gets `quit`, the other seat a forfeit `win`
  - a waiting room that never started sends nothing
  - a seat without `d=` isn't reported
  - a rematch gives a fresh run
- **Vitest**: the `wsUrl` query and that the device id persists.
- **Full suites**: `python -m pytest -q tests/` and `scripts/run_web_tests.sh`.
- **End to end**, first against a local flightstats (`vector-flight/stats` `docker-compose.dev.yml`), then prod:
  - finish one bot game and quit another on cards.fire-hive.com
  - both show under "cards" in the flightstats admin with the right outcome, mode and level, and a country
