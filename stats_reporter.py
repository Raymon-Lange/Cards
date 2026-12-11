"""Report finished games to flightstats (see doc/STATS_PLAN.md).

Off unless FLIGHTSTATS_URL and FLIGHTSTATS_KEY are set, so tests and local
runs send nothing. Each run is POSTed on its own short-lived thread, retried a
couple of times, then dropped: losing the odd run is fine.
"""
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
import uuid

logger = logging.getLogger("GameServer.stats")

GOAL_SIZE = 7                       # Board.startGame deals 7 goal cards each
MAX_DURATION_MS = 6 * 3600 * 1000   # the API's limit for a run
RETRY_DELAYS = (5, 30)              # seconds before the 2nd and 3rd try
TIMEOUT = 10


def enabled():
    return bool(os.getenv("FLIGHTSTATS_URL") and os.getenv("FLIGHTSTATS_KEY"))


def make_device(device_id):
    device = {"id": device_id, "platform": "web"}
    version = os.getenv("APP_VERSION")
    if version:
        device["app_version"] = version[:64]
    return device


def make_run(board, pid, mode, level, outcome, started_at_ms, started_mono, tz_offset_min, forfeit=False):
    """One flightstats run for seat `pid`. Call with the room lock held."""
    me, opp = (board.playerOne, board.playerTwo) if pid == 0 else (board.playerTwo, board.playerOne)
    stats = {
        "cards_to_field": me.cards_to_field,
        "discards": me.discards,
        "goal_left": len(me.goal),
        "opp_goal_left": len(opp.goal),
    }
    if forfeit:
        stats["forfeit"] = 1
    duration = int((time.monotonic() - started_mono) * 1000)
    return {
        "id": str(uuid.uuid4()),
        "mode": mode,
        "level": level,
        "outcome": outcome,
        "score": GOAL_SIZE - len(me.goal),
        "stats": stats,
        "started_at": int(started_at_ms),
        "tz_offset_min": int(tz_offset_min),
        "duration_ms": min(max(duration, 0), MAX_DURATION_MS),
    }


def report(device, geo, run):
    """Send one run in the background. Returns the thread, or None when stats are off."""
    url, key = os.getenv("FLIGHTSTATS_URL"), os.getenv("FLIGHTSTATS_KEY")
    if not url or not key:
        return None
    headers = {"Content-Type": "application/json", "X-Game-Key": key}
    # flightstats reads the player's location from Cloudflare's headers. We post
    # over the LAN, so pass on what Cloudflare told us about the player.
    if geo.get("country"):
        headers["CF-IPCountry"] = geo["country"]
        if geo.get("region"):
            headers["CF-Region-Code"] = geo["region"]
    body = json.dumps({"device": device, "runs": [run]}).encode()
    thread = threading.Thread(target=_send, args=(url, body, headers, run["id"]),
                              name=f"stats-{run['id'][:8]}", daemon=True)
    thread.start()
    return thread


def _send(url, body, headers, run_id):
    for attempt, delay in enumerate((0,) + tuple(RETRY_DELAYS), start=1):
        if delay:
            time.sleep(delay)
        try:
            request = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                result = json.loads(response.read() or b"{}")
            if result.get("rejected"):
                logger.warning("Stats run %s rejected: %s", run_id, result["rejected"])
            else:
                logger.info("Stats run %s sent", run_id)
            return True
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:  # our request is wrong: retrying won't help
                logger.warning("Stats run %s refused: HTTP %s %s", run_id, e.code, e.read()[:200])
                return False
            error = f"HTTP {e.code}"
        except (OSError, ValueError) as e:  # URLError, timeouts and bad JSON included
            error = str(e)
        logger.warning("Stats run %s: try %d failed (%s)", run_id, attempt, error)
    logger.warning("Stats run %s dropped", run_id)
    return False
