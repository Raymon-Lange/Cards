"""WebSocket protocol tests against a real Server.py subprocess (fixture in conftest.py).

The fixture runs the server with BOT_DELAY=0.02 and RECONNECT_GRACE=1.
"""
import json
import os
import sys
import time
from contextlib import contextmanager

import pytest

from websockets.sync.client import connect

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

WS_URL = "ws://127.0.0.1:5551"
GRACE = 1.0


# ── helpers ───────────────────────────────────────────────────────────────────

def recv_json(ws, timeout=5):
    return json.loads(ws.recv(timeout=timeout))


def recv_until(ws, predicate, timeout=10):
    """Read messages until one satisfies predicate; return it."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        msg = recv_json(ws, timeout=max(0.1, deadline - time.time()))
        if predicate(msg):
            return msg
    raise AssertionError("expected message not received")


def no_message(ws, predicate, wait=0.4):
    """True if nothing matching predicate arrives within `wait` seconds."""
    deadline = time.time() + wait
    try:
        while time.time() < deadline:
            if predicate(recv_json(ws, timeout=max(0.01, deadline - time.time()))):
                return False
    except TimeoutError:
        pass
    return True


def is_state(m):
    return m["type"] == "state"


@contextmanager
def join(mode, name="Tester"):
    with connect(WS_URL) as ws:
        ws.send(f"join:{mode}:{name}")
        joined = recv_until(ws, lambda m: m["type"] == "joined")
        yield ws, joined


@contextmanager
def resume(token):
    with connect(WS_URL) as ws:
        ws.send(f"resume:{token}")
        yield ws, recv_json(ws)


def my_turn_state(ws):
    return recv_until(ws, lambda m: is_state(m) and m["view"]["currentTurn"] == m["view"]["playerId"],
                      timeout=20)["view"]


def choose(view):
    """A simple legal move from the server's legalTargets: field if possible, else discard."""
    me = view["me"]
    cards = ([me["goalTop"]] if me["goalTop"] else []) + [p[-1] for p in me["discard"] if p] + me["hand"]
    for card in cards:
        for target in card.get("targets", []):
            if target.startswith("field"):
                return f"move:{card['id']}:{target.split(':')[1]}:{card['source']}"
    return f"discard:{me['hand'][0]['id']}:0"


def play_to_end(*sockets, timeout=60):
    """Play scripted moves for every given socket until someone wins. Returns final views."""
    players = [{"ws": ws, "view": None, "acted": None} for ws in sockets]
    deadline = time.time() + timeout
    while time.time() < deadline:
        for p in players:
            try:
                while True:
                    msg = recv_json(p["ws"], timeout=0.01)
                    if is_state(msg) and (p["view"] is None or msg["view"]["version"] > p["view"]["version"]):
                        p["view"] = msg["view"]
            except TimeoutError:
                pass
        views = [p["view"] for p in players if p["view"]]
        if any(v["winner"] is not None for v in views):
            return views
        for p in players:
            v = p["view"]
            if v and v["ready"] and v["currentTurn"] == v["playerId"] and p["acted"] != v["version"]:
                p["ws"].send(choose(v))
                p["acted"] = v["version"]
    raise AssertionError("game did not finish")


# ── joining and playing ───────────────────────────────────────────────────────

def test_bad_first_message_is_refused(server_process):
    with connect(WS_URL) as ws:
        ws.send("move:Ace of Hearts:0")
        assert recv_json(ws)["type"] == "error"


def test_bot_game_sends_joined_and_hidden_state(server_process):
    with join("bot", "Ann") as (ws, joined):
        assert joined["playerId"] == 0 and joined["mode"] == "bot" and joined["token"]
        state = recv_until(ws, is_state)["view"]
        assert state["ready"] is True
        assert state["names"] == ["Ann", "Bot"]
        assert state["me"]["goalCount"] == 7
        assert "hand" not in state["opponent"]


@pytest.mark.parametrize("suffix, goal", [(":14", 14), (":21", 21), (":99", 7), (":x", 7), ("", 7)])
def test_bot_game_length(server_process, suffix, goal):
    with join("bot", "Ann" + suffix) as (ws, _):
        state = recv_until(ws, is_state)["view"]
        assert state["names"][0] == "Ann"
        assert state["me"]["goalCount"] == goal and state["opponent"]["goalCount"] == goal


def test_illegal_move_is_rejected_without_state_change(server_process):
    with join("bot") as (ws, _):
        my_turn_state(ws)   # on our turn the bot can't change anything
        ws.send("move:Not A Card:0")
        assert recv_until(ws, lambda m: m["type"] == "rejected")["reason"] == "illegal move"
        assert no_message(ws, is_state)
        # unknown commands are refused too (deal would let a client refill its hand)
        ws.send("deal::")
        assert recv_until(ws, lambda m: m["type"] == "rejected")["type"] == "rejected"


def test_bot_plays_its_turn_without_input(server_process):
    with join("bot") as (ws, _):
        view = my_turn_state(ws)
        ws.send(f"discard:{view['me']['hand'][0]['id']}:0")
        back = recv_until(ws, lambda m: is_state(m)
                          and m["view"]["currentTurn"] == 0
                          and any(m["view"]["opponent"]["discard"]), timeout=20)
        assert len(back["view"]["me"]["hand"]) == 5


def test_two_web_players_are_paired(server_process):
    with join("pvp", "A") as (ws1, j1), join("pvp", "B") as (ws2, j2):
        assert {j1["playerId"], j2["playerId"]} == {0, 1}
        assert j1["gameId"] == j2["gameId"]
        v1 = recv_until(ws1, lambda m: is_state(m) and m["view"]["ready"])["view"]
        v2 = recv_until(ws2, lambda m: is_state(m) and m["view"]["ready"])["view"]
        assert v1["names"] == ["A", "B"] and v1["playerId"] == 0 and v2["playerId"] == 1
        assert v1["opponent"]["handCount"] == len(v2["me"]["hand"])
        assert v2["opponent"]["handCount"] == len(v1["me"]["hand"])


def test_web_player_can_be_paired_with_tcp_client(server_process):
    from Network import Network
    with join("pvp", "Web") as (ws, joined):
        tcp = Network(max_retries=20, retry_delay=0.05)
        try:
            assert joined["playerId"] == 0 and tcp.getId() == "1"
            board = tcp.send("get")
            assert board.ready and board.names[0] == "Web"
            view = recv_until(ws, lambda m: is_state(m) and m["view"]["ready"])["view"]
            assert view["opponent"]["goalCount"] == 7
        finally:
            tcp.client.close()


def test_chat_uses_the_server_side_name(server_process):
    with join("pvp", "Alice") as (ws1, _), join("pvp", "Bob") as (ws2, _):
        ws1.send("chat:Mallory:hello there")
        msg = recv_until(ws2, lambda m: is_state(m) and m["view"]["chat"])
        last = msg["view"]["chat"][-1]
        assert (last["name"], last["text"]) == ("Alice", "hello there") and last["id"] >= 1


# ── leaving and reconnecting ──────────────────────────────────────────────────

def test_dropped_player_can_resume_within_grace(server_process):
    with join("pvp", "A") as (ws1, _):
        with join("pvp", "B") as (ws2, j2):
            before = recv_until(ws2, lambda m: is_state(m) and m["view"]["ready"])["view"]
        # B's socket is closed: A is told B is reconnecting, not that B left
        assert recv_until(ws1, lambda m: m["type"] == "opponent_status")["status"] == "reconnecting"
        with resume(j2["token"]) as (ws2b, joined):
            assert joined["type"] == "joined" and joined["resumed"] is True and joined["playerId"] == 1
            after = recv_until(ws2b, is_state)["view"]
            assert after["me"]["hand"] == before["me"]["hand"]
            assert recv_until(ws1, lambda m: m["type"] == "opponent_status")["status"] == "back"
            time.sleep(GRACE + 0.3)   # the expired timer must not end the resumed game
            ws1.send("chat:x:still here")
            assert recv_until(ws2b, lambda m: is_state(m) and m["view"]["chat"])


def test_seat_expires_after_grace(server_process):
    with join("pvp") as (ws1, _):
        with join("pvp") as (_, j2):
            pass
        assert recv_until(ws1, lambda m: m["type"] == "opponent_status")["status"] == "reconnecting"
        assert recv_until(ws1, lambda m: m["type"] == "opponent_status", timeout=GRACE + 3)["status"] == "left"
    with resume(j2["token"]) as (_, msg):
        assert msg == {"type": "error", "reason": "expired"}


def test_leave_ends_the_game_immediately(server_process):
    with join("pvp") as (ws1, _), join("pvp") as (ws2, _):
        ws2.send("leave::")
        assert recv_until(ws1, lambda m: m["type"] == "opponent_status", timeout=0.8)["status"] == "left"


def test_waiting_player_who_drops_leaves_the_queue(server_process):
    with join("pvp", "Ghost"):
        pass
    time.sleep(0.2)
    # the next two players are paired with each other, not with the ghost
    with join("pvp", "A") as (ws1, j1), join("pvp", "B") as (ws2, j2):
        assert j1["playerId"] == 0 and j2["playerId"] == 1
        assert recv_until(ws1, lambda m: is_state(m) and m["view"]["ready"])["view"]["names"] == ["A", "B"]


def test_bot_game_survives_a_refresh(server_process):
    with join("bot") as (ws, joined):
        recv_until(ws, is_state)
    with resume(joined["token"]) as (ws2, msg):
        assert msg["resumed"] is True and msg["mode"] == "bot"
        assert recv_until(ws2, is_state)["view"]["ready"]


# ── rematch ───────────────────────────────────────────────────────────────────

def test_rematch_is_refused_while_playing(server_process):
    with join("bot") as (ws, _):
        recv_until(ws, is_state)
        ws.send("rematch::")
        assert recv_until(ws, lambda m: m["type"] == "rejected")["reason"] == "the game is not over"


def test_bot_rematch_starts_a_fresh_game_with_a_fresh_bot(server_process):
    with join("bot", "Ann") as (ws, _):
        final = play_to_end(ws)[0]
        ws.send("rematch::")
        fresh = recv_until(ws, lambda m: is_state(m) and m["view"]["winner"] is None)["view"]
        assert fresh["version"] > final["version"]
        assert fresh["me"]["goalCount"] == 7 and fresh["opponent"]["goalCount"] == 7
        assert fresh["names"] == ["Ann", "Bot"]
        # the new bot plays: after our discard it must hand the turn back
        view = fresh if fresh["currentTurn"] == 0 else my_turn_state(ws)
        ws.send(f"discard:{view['me']['hand'][0]['id']}:0")
        recv_until(ws, lambda m: is_state(m) and m["view"]["currentTurn"] == 0
                   and m["view"]["version"] > view["version"] + 1, timeout=20)


def test_online_rematch_needs_both_players(server_process):
    with join("pvp", "A") as (ws1, _), join("pvp", "B") as (ws2, _):
        play_to_end(ws1, ws2)
        ws1.send("rematch::")
        assert recv_until(ws2, lambda m: m["type"] == "opponent_status")["status"] == "wants_rematch"
        assert no_message(ws1, lambda m: is_state(m) and m["view"]["winner"] is None)
        ws2.send("rematch::")
        for ws in (ws1, ws2):
            fresh = recv_until(ws, lambda m: is_state(m) and m["view"]["winner"] is None)["view"]
            assert fresh["ready"] and fresh["me"]["goalCount"] == 7
            assert fresh["names"] == ["A", "B"]
