import socket
import logging
import os
from _thread import *
import threading
import pickle
import json
import functools
import secrets
import re
import time
from urllib.parse import parse_qs, urlsplit
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from Game import *
import stats_reporter
import sys

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve as ws_serve

# Configure logger to write to both server.log and stdout so Docker logs capture output
logger = logging.getLogger("GameServer")
logger.setLevel(logging.INFO)
# Our own handlers below; don't also emit through the root logger (Agent configures it)
logger.propagate = False
formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')

# Attempt to create a file handler using the LOG_PATH environment variable.
# If not set, default to a file named 'server.log' in the working directory.
raw_log_path = os.getenv('LOG_PATH', 'server.log')
logfile = os.path.expanduser(os.path.abspath(raw_log_path))
attempted_logfile = logfile
used_logfile = None

def _can_write_to_path(path: str) -> bool:
    """Return True if we can write to the provided path (create/append)."""
    try:
        dirname = os.path.dirname(path) or '.'
        if not os.path.exists(dirname):
            os.makedirs(dirname, exist_ok=True)
        # Open the file for append (this will create it if needed)
        with open(path, 'a') as f:
            f.write('')
        return True
    except Exception:
        return False

def _diagnose_path_issue(path: str) -> str:
    """Return a short diagnosis string to help users fix permission issues."""
    try:
        st = os.stat(path)
        owner_uid = st.st_uid
        owner_gid = st.st_gid
        return f"path exists, owned by uid={owner_uid}, gid={owner_gid}"
    except Exception:
        # Path not present, diagnose parent directory
        parent = os.path.dirname(path) or '.'
        try:
            st = os.stat(parent)
            return f"parent directory {parent} owned by uid={st.st_uid}, gid={st.st_gid}"
        except PermissionError as pe:
            return f"parent directory {parent} exists but cannot be stat-ed: {pe}"
        except FileNotFoundError:
            return f"parent directory {parent} does not exist"
        except Exception as e:
            return f"unable to determine owner or parent directory missing: {e}"

file_handler = None
# LOG_PATH set to "-" or empty means stdout only (used in Docker, where the
# runtime keeps and rotates stdout).
file_logging = raw_log_path.strip() not in ('', '-')
if not file_logging:
    pass
elif _can_write_to_path(logfile):
    try:
        file_handler = logging.FileHandler(logfile)
    except Exception as e:
        # Unexpected error while creating handler; fall back
        fallback_log = '/tmp/server.log'
        logger.warning(f"Warning: cannot open {logfile} for writing ({e}); falling back to {fallback_log}")
        if _can_write_to_path(fallback_log):
            try:
                file_handler = logging.FileHandler(fallback_log)
            except Exception:
                file_handler = None
        else:
            file_handler = None
else:
    fallback_log = '/tmp/server.log'
    diagnosis = _diagnose_path_issue(logfile)
    logger.warning(f"Warning: LOG_PATH '{logfile}' is not writable ({diagnosis}); falling back to {fallback_log}")
    if _can_write_to_path(fallback_log):
        try:
            file_handler = logging.FileHandler(fallback_log)
        except Exception:
            file_handler = None
    else:
        file_handler = None

stream_handler = logging.StreamHandler(sys.stdout)
stream_handler.setFormatter(formatter)
if file_handler:
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
logger.addHandler(stream_handler)

# Record which logfile we are actually using for later user-facing messages
if file_handler:
    try:
        used_logfile = getattr(file_handler, 'baseFilename', None)
    except Exception:
        used_logfile = None
else:
    used_logfile = None

# Emit an informative message after handlers exist
if used_logfile and used_logfile != attempted_logfile:
    logger.warning(f"Could not use LOG_PATH '{attempted_logfile}', using '{used_logfile}' instead")
elif used_logfile:
    logger.info(f"Logging to '{used_logfile}'")
elif not file_logging:
    logger.info("LOG_PATH is '-': logging to stdout only")
else:
    logger.warning("File logging disabled; logging to stdout only")

# NOTE: logger configured above

server = '0.0.0.0'
port = int(os.getenv('TCP_PORT', 5550))
ws_port = int(os.getenv('WS_PORT', 5551))
web_port = int(os.getenv('WEB_PORT', 8080))

GRACE_SECONDS = float(os.getenv('RECONNECT_GRACE', 60))  # how long a dropped browser seat is kept


class Subscriber:
    """One open WebSocket connection that receives pushed updates."""

    def __init__(self, ws, pid):
        self.ws = ws
        self.pid = pid
        self.send_lock = threading.Lock()

    def send(self, message):
        try:
            with self.send_lock:
                self.ws.send(json.dumps(message))
        except Exception:
            pass  # a dead socket is cleaned up by its own handler thread


class Seat:
    """A browser player's place in a room. Survives reconnects via its token."""

    def __init__(self, room, pid):
        self.token = secrets.token_urlsafe(16)
        self.room = room
        self.pid = pid
        self.sub = None       # current connection, None while disconnected
        self.timer = None     # grace-period timer while disconnected
        self.left = False     # left on purpose (no grace period)
        # for play stats: the browser's anonymous id, its timezone offset and
        # Cloudflare's guess of its location (see _client_info)
        self.device_id = None
        self.tz = 0
        self.geo = {}


class Room:
    """One game: the board plus everything the server tracks around it."""

    def __init__(self, game_id, mode):
        self.id = game_id
        self.mode = mode                  # "pvp" or "bot"
        self.board = Board(game_id)
        self.lock = threading.Lock()      # guards board.play/to_view/pickling
        self.subscribers = []             # connected browsers
        self.seats = {}                   # pid -> Seat (browser players only)
        self.rematch = set()              # pids that asked for a rematch
        self.bot_generation = 0           # bumped on rematch so the old bot thread stops
        self.closed = False
        # play stats for the current deal (guarded by self.lock)
        self.started_at = None            # wall clock ms when the cards were dealt
        self.started_mono = None
        self.reported = False

    def start_run(self):
        """The cards were just dealt: a new run for play stats. Caller holds self.lock."""
        self.started_at = time.time() * 1000
        self.started_mono = time.monotonic()
        self.reported = False


# Shared state. games_lock protects these dicts, the counters and Room.subscribers/seats.
rooms = {}            # gameId -> Room
seats = {}            # token -> Seat
games_lock = threading.Lock()
next_game_id = 0
next_bot_game_id = 1_000_000    # separate range so bot games never disturb TCP/WS pairing
waiting_game_id = None          # an online game with one player waiting for an opponent


def _new_room(game_id, mode):
    rooms[game_id] = Room(game_id, mode)
    return rooms[game_id]


def join_game():
    """Pair the caller with a waiting player, or open a new online game. Returns (gameId, playerId).

    Shared by TCP and WebSocket clients, so a browser can play a pygame client.
    Caller must hold games_lock.
    """
    global next_game_id, waiting_game_id
    if waiting_game_id is not None and waiting_game_id in rooms:
        game_id, waiting_game_id = waiting_game_id, None
        room = rooms[game_id]
        with room.lock:
            room.board.startGame()
            room.start_run()
        logger.info(f"Game {game_id} is now ready")
        return game_id, 1
    game_id = next_game_id
    next_game_id += 1
    waiting_game_id = game_id
    _new_room(game_id, "pvp")
    logger.info(f"Creating a new game {game_id}")
    return game_id, 0


def remove_room(game_id, reason="left"):
    """Delete a game, forget its seats and tell any remaining browser players."""
    global waiting_game_id
    with games_lock:
        room = rooms.pop(game_id, None)
        if room is None:
            return
        room.closed = True
        for seat in room.seats.values():
            seats.pop(seat.token, None)
            if seat.timer:
                seat.timer.cancel()
        if waiting_game_id == game_id:
            waiting_game_id = None
        subs = list(room.subscribers)
    logger.info(f"Closing Game {game_id}")
    for sub in subs:
        sub.send({"type": "opponent_status", "status": reason})


def notify_others(room, pid, status):
    with games_lock:
        subs = [s for s in room.subscribers if s.pid != pid]
    for sub in subs:
        sub.send({"type": "opponent_status", "status": status})


# ── Play stats (doc/STATS_PLAN.md) ────────────────────────────────────────────
# One run per browser seat that sent a device id. TCP players are never reported.

def _runs(room, seat_list, outcome, forfeit=False):
    """Build (device, geo, run) for each seat. Caller holds room.lock."""
    level = os.getenv('BOT_POLICY', 'goal-seeking') if room.mode == "bot" else None
    return [(stats_reporter.make_device(seat.device_id), seat.geo,
             stats_reporter.make_run(room.board, seat.pid, room.mode, level, outcome(seat.pid),
                                     room.started_at, room.started_mono, seat.tz, forfeit))
            for seat in seat_list if seat.device_id]


def _send_runs(runs):
    for device, geo, run in runs:
        stats_reporter.report(device, geo, run)


def _report_finished(room):
    """Report a game that was just won. Called after every change, see broadcast()."""
    with games_lock:
        seat_list = list(room.seats.values())
    with room.lock:
        winner = room.board.winner
        if winner is None or room.reported or room.started_at is None:
            return
        room.reported = True
        runs = _runs(room, seat_list, lambda pid: "win" if pid == winner - 1 else "loss")
    _send_runs(runs)  # never while holding room.lock


def _report_left(seat):
    """A browser player left an unfinished game: they quit, a browser opponent wins by forfeit."""
    room = seat.room
    with games_lock:
        others = [s for s in room.seats.values() if s is not seat]
    with room.lock:
        if room.reported or room.started_at is None or room.board.winner is not None:
            return
        room.reported = True
        runs = _runs(room, [seat], lambda pid: "quit")
        runs += _runs(room, others, lambda pid: "win", forfeit=True)
    _send_runs(runs)


DEVICE_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


def _client_info(ws):
    """(device_id, tz_offset_min, geo) from the browser's ?d=&tz= and Cloudflare's headers."""
    try:
        query = parse_qs(urlsplit(ws.request.path).query)
        headers = ws.request.headers
    except Exception:
        return None, 0, {}
    device_id = query.get("d", [""])[0]
    if not DEVICE_ID.fullmatch(device_id):
        device_id = None
    try:
        tz = int(query.get("tz", ["0"])[0])
    except ValueError:
        tz = 0
    if not -840 <= tz <= 840:
        tz = 0
    geo = {k: (headers.get(h) or "").strip()[:8]
           for k, h in (("country", "cf-ipcountry"), ("region", "cf-region-code"))}
    return device_id, tz, geo


def broadcast(game_id):
    """Push each browser player their own view of the game.

    Every change (web player, TCP player, bot) ends here, so it also notices a win for play stats.
    """
    with games_lock:
        room = rooms.get(game_id)
        subs = list(room.subscribers) if room else []
    if room is None:
        return
    _report_finished(room)
    for sub in subs:
        with room.lock:
            view = room.board.to_view(sub.pid)
        sub.send({"type": "state", "view": view})


# ── TCP / pickle clients (pygame Display.py, Agent.py) ────────────────────────

def threaded_client(conn, p, gameId):
    conn.send(str.encode(str(p)))

    logger.info(f"Player {p} connected to game {gameId}")
    if p == 1:
        broadcast(gameId)  # a waiting browser player sees the game start

    while True:
        try:
            data = conn.recv(4096).decode()

            with games_lock:
                room = rooms.get(gameId)
            if room is None or not data:
                break

            changed = False
            with room.lock:
                if data == "reset":
                    room.board.reset()
                    room.start_run()
                    changed = True
                    logger.info(f"Game {gameId} reset by Player {p}")
                elif data != "get":
                    changed = room.board.play(data, p) is not False
                    logger.info(f"Game {gameId}: Player {p} played {data}")
                payload = pickle.dumps(room.board)
            conn.sendall(payload)
            if changed:
                broadcast(gameId)
        except Exception as error:
            logger.error(f"An error occurred: {error}")
            break

    logger.info("Lost connection")
    remove_room(gameId)  # TCP clients have no reconnect: the game ends
    conn.close()


# ── WebSocket clients (browser) ───────────────────────────────────────────────
# Client -> server, text:
#   first message: "join:<pvp|bot>:<name>[:<goal size>]"  or  "resume:<token>"
#   (goal size 7, 14 or 21 for bot games; anything else, or none, means 7)
#   then: move/discard/chat (same "action:value:location" format as TCP),
#         "rematch::" after a game ends, "leave::" to quit for good.
# Server -> client, JSON: joined / state / rejected / opponent_status / error.

WS_ACTIONS = ("move", "discard", "chat")
GOAL_SIZES = (7, 14, 21)  # game lengths a bot game may ask for


def _clean_name(name, fallback):
    name = "".join(ch for ch in name if ch.isprintable()).strip()[:20]
    return name or fallback


def _start_bot(room):
    """(Re)start the server-side bot as player 1. Any older bot thread for this room stops."""
    from bot import start_bot  # imported lazily: Agent sets up its own log files

    with room.lock:
        room.bot_generation += 1
        generation = room.bot_generation
    start_bot(room.board, 1, room.lock,
              on_change=lambda: broadcast(room.id),
              is_alive=lambda: not room.closed and room.bot_generation == generation,
              policy=os.getenv('BOT_POLICY', 'goal-seeking'),
              delay=float(os.getenv('BOT_DELAY', 0.8)))


def _attach(room, pid, ws):
    """Create a seat + connection for a new browser player. Caller holds games_lock."""
    seat = Seat(room, pid)
    seats[seat.token] = seat
    room.seats[pid] = seat
    seat.sub = Subscriber(ws, pid)
    room.subscribers.append(seat.sub)
    return seat


def _join(ws, mode, name, goal_size=7):
    global next_bot_game_id
    if mode == "bot":
        with games_lock:
            game_id = next_bot_game_id
            next_bot_game_id += 1
            room = _new_room(game_id, "bot")
        with room.lock:
            room.board.names = [_clean_name(name, "Player 1"), "Bot"]
            room.board.goal_size = goal_size
            room.board.startGame()
            room.start_run()
        pid = 0
        with games_lock:
            seat = _attach(room, pid, ws)
    else:
        with games_lock:
            game_id, pid = join_game()
            room = rooms[game_id]
            with room.lock:
                room.board.setName(pid, _clean_name(name, f"Player {pid + 1}"))
            seat = _attach(room, pid, ws)

    logger.info(f"Web player {pid} joined game {room.id} ({mode})")
    seat.sub.send({"type": "joined", "playerId": pid, "gameId": room.id, "mode": mode, "token": seat.token})
    broadcast(room.id)
    if mode == "bot":
        _start_bot(room)  # after the opening deal has been sent, so the player sees it
    return seat


def _resume(ws, token):
    """Reattach a browser to its seat after a disconnect. Returns the seat or None."""
    with games_lock:
        seat = seats.get(token)
        if seat is None or seat.room.closed:
            return None
        if seat.timer:
            seat.timer.cancel()
            seat.timer = None
        old = seat.sub
        if old in seat.room.subscribers:  # half-open old socket (e.g. phone slept)
            seat.room.subscribers.remove(old)
        seat.sub = Subscriber(ws, seat.pid)
        seat.room.subscribers.append(seat.sub)
    if old is not None:
        try:
            old.ws.close()
        except Exception:
            pass
    room = seat.room
    logger.info(f"Web player {seat.pid} resumed game {room.id}")
    seat.sub.send({"type": "joined", "playerId": seat.pid, "gameId": room.id, "mode": room.mode,
                   "token": seat.token, "resumed": True})
    with room.lock:
        view = room.board.to_view(seat.pid)
    seat.sub.send({"type": "state", "view": view})
    notify_others(room, seat.pid, "back")
    return seat


def _expire(seat):
    with games_lock:
        if seat.sub is not None or seat.room.closed:
            return  # resumed in time, or the game ended anyway
    logger.info(f"Web player {seat.pid} did not return to game {seat.room.id}")
    _report_left(seat)
    remove_room(seat.room.id, "left")


def _disconnected(seat, sub):
    """A browser connection closed: keep the seat for GRACE_SECONDS unless it left on purpose."""
    room = seat.room
    with games_lock:
        if sub in room.subscribers:
            room.subscribers.remove(sub)
        if seat.sub is not sub or room.closed:
            return  # already replaced by a newer connection, or game over
        seat.sub = None
        # A player still waiting for an opponent just leaves the queue.
        end_now = seat.left or (room.mode == "pvp" and not room.board.ready)
        if not end_now:
            seat.timer = threading.Timer(GRACE_SECONDS, _expire, args=(seat,))
            seat.timer.daemon = True
            seat.timer.start()
    if end_now:
        _report_left(seat)
        remove_room(room.id, "left")
    else:
        logger.info(f"Web player {seat.pid} dropped from game {room.id}; holding seat {GRACE_SECONDS:.0f}s")
        notify_others(room, seat.pid, "reconnecting")


def _rematch(seat):
    """Online: both players must ask. Against the bot: start right away."""
    room = seat.room
    with room.lock:
        if room.board.winner is None:
            seat.sub.send({"type": "rejected", "reason": "the game is not over"})
            return
        room.rematch.add(seat.pid)
        start = room.mode == "bot" or room.rematch == {0, 1}
        if start:
            room.rematch.clear()
            room.bot_generation += 1  # stop the old bot before the board changes
            room.board.reset()
            room.start_run()
    if start:
        logger.info(f"Game {room.id}: rematch")
        broadcast(room.id)  # the fresh deal first...
        if room.mode == "bot":
            _start_bot(room)  # ...then the bot may start playing
    else:
        notify_others(room, seat.pid, "wants_rematch")


def ws_handler(ws):
    seat = None
    sub = None
    try:
        first = ws.recv()
        if not isinstance(first, str):
            return
        if first.startswith("resume:"):
            seat = _resume(ws, first[len("resume:"):])
            if seat is None:
                ws.send(json.dumps({"type": "error", "reason": "expired"}))
                return
        else:
            parts = first.split(":", 3)
            if len(parts) < 2 or parts[0] != "join" or parts[1] not in ("pvp", "bot"):
                ws.send(json.dumps({"type": "error", "reason": "expected join:<pvp|bot>:<name> or resume:<token>"}))
                return
            size = parts[3] if len(parts) > 3 else ""
            goal_size = int(size) if size in map(str, GOAL_SIZES) else 7
            seat = _join(ws, parts[1], parts[2] if len(parts) > 2 else "", goal_size)
        seat.device_id, seat.tz, seat.geo = _client_info(ws)
        sub = seat.sub
        room = seat.room
        pid = seat.pid

        for message in ws:
            if room.closed:
                break
            if not isinstance(message, str):
                continue
            action = message.split(":", 1)[0]
            if action == "leave":
                seat.left = True
                break
            if action == "rematch":
                _rematch(seat)
                continue
            if action not in WS_ACTIONS or message.count(":") < 2:
                sub.send({"type": "rejected", "reason": f"unknown command {action!r}"})
                continue
            if action == "chat":
                text = message.split(":", 2)[2].strip()[:200]
                if not text:
                    continue
                # use the server-side name; don't trust the client's
                message = f"chat:{room.board.names[pid]}:{text}"
            with room.lock:
                ok = room.board.play(message, pid)
            if ok is False:
                sub.send({"type": "rejected", "reason": "illegal move"})
                continue
            logger.info(f"Game {room.id}: web player {pid} played {message}")
            broadcast(room.id)
    except ConnectionClosed:
        pass
    except Exception:
        logger.exception("WebSocket handler error")
    finally:
        if seat is not None and sub is not None:
            _disconnected(seat, sub)


def start_ws_server():
    ws_server = ws_serve(ws_handler, server, ws_port, max_size=4096)
    threading.Thread(target=ws_server.serve_forever, name="ws-server", daemon=True).start()
    logger.info(f"WebSocket server listening on {server}:{ws_port}")
    return ws_server


def start_web_server():
    """Serve the built browser client (web/dist) when SERVE_WEB=1."""
    web_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "dist")
    if os.getenv("SERVE_WEB") != "1":
        return None
    if not os.path.isdir(web_root):
        logger.warning(f"SERVE_WEB=1 but {web_root} does not exist; run 'npm run build' in web/")
        return None
    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass  # one line per card image would drown the game log

    handler = functools.partial(QuietHandler, directory=web_root)
    httpd = ThreadingHTTPServer((server, web_port), handler)
    threading.Thread(target=httpd.serve_forever, name="web-server", daemon=True).start()
    logger.info(f"Serving web client from {web_root} on http://{server}:{web_port}")
    return httpd


# ── Main ──────────────────────────────────────────────────────────────────────

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
# Allow immediate reuse of the address after restart; prevents "address already in use" errors
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

try:
    s.bind((server, port))
except socket.error as e:
    logger.error(f"Socket binding error: {e}")
    sys.exit()

# Listen for incoming connections; missing listen() causes accept() to fail with EINVAL/Invalid argument
s.listen(5)

ws_server = start_ws_server()
web_server = start_web_server()
logger.info("Waiting for a connection, Server Started")

try:
    while True:
        try:
            conn, addr = s.accept()
        except OSError as e:
            logger.error(f"Socket accept error: {e}")
            break
        logger.info(f"Connected to: {addr}")

        with games_lock:
            gameId, p = join_game()

        start_new_thread(threaded_client, (conn, p, gameId))
except KeyboardInterrupt:
    logger.info("Shutting down server (KeyboardInterrupt)")
finally:
    try:
        s.close()
        ws_server.shutdown()
        if web_server:
            web_server.shutdown()
    except Exception:
        pass
