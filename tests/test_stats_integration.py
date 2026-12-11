"""Play stats from a real Server.py to a fake flightstats (doc/STATS_PLAN.md)."""
import os
import sys
import time
from contextlib import contextmanager

import pytest
from websockets.sync.client import connect

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from conftest import run_server  # noqa: E402
from fake_flightstats import FakeFlightstats  # noqa: E402
from test_ws_integration import GRACE, is_state, play_to_end, recv_json, recv_until  # noqa: E402

WS_URL = "ws://127.0.0.1:5551"


@pytest.fixture(scope="module")
def fake():
    fake = FakeFlightstats()
    yield fake
    fake.close()


@pytest.fixture(scope="module")
def stats_server(fake):
    yield from run_server({"FLIGHTSTATS_URL": fake.url, "FLIGHTSTATS_KEY": "fs_pub_test",
                           "APP_VERSION": "abc1234", "BOT_POLICY": "greedy"})


@pytest.fixture(autouse=True)
def clean(stats_server, fake):
    fake.clear()
    yield
    time.sleep(0.1)  # let the server finish with this test's rooms


@contextmanager
def join(mode, device="device-0001", tz=-300, name="T", headers=None):
    url = f"{WS_URL}/?d={device}&tz={tz}" if device else WS_URL
    with connect(url, additional_headers=headers or {}) as ws:
        ws.send(f"join:{mode}:{name}")
        joined = recv_until(ws, lambda m: m["type"] == "joined")
        yield ws, joined


def ready(ws):
    return recv_until(ws, lambda m: is_state(m) and m["view"]["ready"])["view"]


def never_from_goal(view):
    """Play to the field from hand and discard piles, never the goal pile, so this seat can't win.

    (Only discarding can stall the game: the bot then waits for cards stuck in our discard piles.)
    """
    me = view["me"]
    for card in [p[-1] for p in me["discard"] if p] + me["hand"]:
        for target in card.get("targets", []):
            if target.startswith("field"):
                return f"move:{card['id']}:{target.split(':')[1]}:{card['source']}"
    return f"discard:{me['hand'][0]['id']}:0"


def lose_to_bot(ws, timeout=60):
    """Never play a goal card, so the bot wins. Returns the final view."""
    deadline, acted, latest = time.time() + timeout, None, -1
    while time.time() < deadline:
        msg = recv_json(ws, timeout=max(0.1, deadline - time.time()))
        if not is_state(msg) or msg["view"]["version"] <= latest:
            continue
        view = msg["view"]
        latest = view["version"]
        if view["winner"] is not None:
            return view
        if view["currentTurn"] == view["playerId"] and acted != view["version"] and view["me"]["hand"]:
            ws.send(never_from_goal(view))
            acted = view["version"]
    raise AssertionError("the bot did not win")


def by_device(runs):
    return {device["id"]: (headers, run) for device, headers, run in runs}


def test_bot_win_is_a_loss_for_the_player(fake):
    with join("bot", headers={"CF-IPCountry": "NL", "CF-Region-Code": "NH"}) as (ws, _):
        final = lose_to_bot(ws)
        assert final["winner"] == 1
        [(device, headers, run)] = fake.wait_for_runs(1)
    assert device == {"id": "device-0001", "platform": "web", "app_version": "abc1234"}
    assert headers["x-game-key"] == "fs_pub_test"
    assert headers["cf-ipcountry"] == "NL" and headers["cf-region-code"] == "NH"
    assert (run["mode"], run["level"], run["outcome"], run["score"]) == ("bot", "greedy", "loss", 0)
    assert run["tz_offset_min"] == -300 and run["duration_ms"] > 0
    stats = run["stats"]
    assert stats["cards_to_field"] >= 0 and stats["discards"] > 0
    assert stats["goal_left"] == 7 and stats["opp_goal_left"] == 0 and "forfeit" not in stats


def test_pvp_game_reports_a_win_and_a_loss(fake):
    with join("pvp", "device-aaaa") as (ws1, _), join("pvp", "device-bbbb", tz=60) as (ws2, _):
        views = play_to_end(ws1, ws2)
        winner = views[0]["winner"]
        runs = by_device(fake.wait_for_runs(2))
    seat_device = ["device-aaaa", "device-bbbb"]
    win, loss = runs[seat_device[winner]][1], runs[seat_device[1 - winner]][1]
    assert (win["outcome"], loss["outcome"]) == ("win", "loss")
    assert win["mode"] == loss["mode"] == "pvp" and win["level"] is None
    assert win["score"] == 7 and win["stats"]["goal_left"] == 0 and "forfeit" not in win["stats"]
    assert runs["device-bbbb"][1]["tz_offset_min"] == 60
    time.sleep(0.3)
    assert len(fake.runs()) == 2  # reported once, not on every later broadcast


def test_leaving_is_a_quit_and_a_forfeit_win(fake):
    with join("pvp", "device-stay") as (ws1, _), join("pvp", "device-quit") as (ws2, _):
        ready(ws1)
        ws2.send("leave::")
        runs = by_device(fake.wait_for_runs(2))
    assert runs["device-quit"][1]["outcome"] == "quit"
    stayed = runs["device-stay"][1]
    assert stayed["outcome"] == "win" and stayed["stats"]["forfeit"] == 1


def test_not_coming_back_is_a_quit(fake):
    with join("pvp", "device-stay") as (ws1, _):
        with join("pvp", "device-gone"):
            ready(ws1)
        assert recv_until(ws1, lambda m: m["type"] == "opponent_status")["status"] == "reconnecting"
        assert recv_until(ws1, lambda m: m["type"] == "opponent_status", timeout=GRACE + 3)["status"] == "left"
        runs = by_device(fake.wait_for_runs(2))
    assert runs["device-gone"][1]["outcome"] == "quit"
    assert runs["device-stay"][1]["stats"]["forfeit"] == 1


def test_leaving_a_bot_game_reports_only_the_player(fake):
    with join("bot") as (ws, _):
        recv_until(ws, is_state)
        ws.send("leave::")
        [(_, _, run)] = fake.wait_for_runs(1)
    assert run["outcome"] == "quit" and "forfeit" not in run["stats"]
    time.sleep(0.3)
    assert len(fake.runs()) == 1


def test_a_room_that_never_started_is_not_reported(fake):
    with join("pvp", "device-wait"):
        pass
    time.sleep(0.5)
    assert fake.runs() == []


def test_a_browser_without_a_device_id_is_not_reported(fake):
    with join("bot", device=None) as (ws, _):
        recv_until(ws, is_state)
        ws.send("leave::")
    time.sleep(0.5)
    assert fake.runs() == []


def test_a_rematch_is_a_new_run(fake):
    with join("bot") as (ws, _):
        lose_to_bot(ws)
        [(_, _, first)] = fake.wait_for_runs(1)
        ws.send("rematch::")
        recv_until(ws, lambda m: is_state(m) and m["view"]["winner"] is None)
        ws.send("leave::")
        second = fake.wait_for_runs(2)[1][2]
    assert first["outcome"] == "loss" and second["outcome"] == "quit"
    assert second["id"] != first["id"] and second["stats"]["discards"] == 0
