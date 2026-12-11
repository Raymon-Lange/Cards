"""stats_reporter against a fake flightstats endpoint (no game server)."""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import stats_reporter  # noqa: E402
from Game import Board  # noqa: E402
from fake_flightstats import FakeFlightstats  # noqa: E402


@pytest.fixture
def fake(monkeypatch):
    fake = FakeFlightstats()
    monkeypatch.setenv("FLIGHTSTATS_URL", fake.url)
    monkeypatch.setenv("FLIGHTSTATS_KEY", "fs_pub_test")
    monkeypatch.setattr(stats_reporter, "RETRY_DELAYS", (0.05, 0.05))
    yield fake
    fake.close()


def dealt_board():
    board = Board(1)
    board.startGame()
    return board


def a_run(**kw):
    args = dict(board=dealt_board(), pid=0, mode="bot", level="goal-seeking", outcome="loss",
                started_at_ms=time.time() * 1000 - 5000, started_mono=time.monotonic() - 5, tz_offset_min=-360)
    args.update(kw)
    return stats_reporter.make_run(**args)


def test_run_matches_the_ingest_schema():
    board = dealt_board()
    board.playerOne.goal.pop()           # seat 0 has played 1 goal card...
    board.playerOne.cards_to_field = 3
    board.playerOne.discards = 2
    run = a_run(board=board, outcome="win")
    assert run["mode"] == "bot" and run["level"] == "goal-seeking" and run["outcome"] == "win"
    assert run["score"] == 1
    assert run["stats"] == {"cards_to_field": 3, "discards": 2, "goal_left": 6, "opp_goal_left": 7,
                            "goal_size": 7}
    assert run["tz_offset_min"] == -360 and 4500 <= run["duration_ms"] <= 6000
    assert isinstance(run["started_at"], int) and len(run["id"]) == 36
    assert set(run) == {"id", "mode", "level", "outcome", "score", "stats", "started_at",
                        "tz_offset_min", "duration_ms"}


def test_seat_one_is_seen_from_its_own_side():
    board = dealt_board()
    board.playerTwo.goal.clear()
    run = a_run(board=board, pid=1, outcome="win", forfeit=True)
    assert run["score"] == 7 and run["stats"]["goal_left"] == 0 and run["stats"]["opp_goal_left"] == 7
    assert run["stats"]["forfeit"] == 1


def test_score_counts_from_the_board_goal_size():
    board = dealt_board()
    board.goal_size = 14  # as if 14 had been dealt: 7 played already
    run = a_run(board=board, outcome="win")
    assert run["score"] == 7 and run["stats"]["goal_size"] == 14


def test_duration_is_capped_at_six_hours():
    assert a_run(started_mono=time.monotonic() - 7 * 3600)["duration_ms"] == 6 * 3600 * 1000


def test_device_carries_the_app_version(monkeypatch):
    monkeypatch.delenv("APP_VERSION", raising=False)
    assert stats_reporter.make_device("abc12345") == {"id": "abc12345", "platform": "web"}
    monkeypatch.setenv("APP_VERSION", "1a2b3c4")
    assert stats_reporter.make_device("abc12345")["app_version"] == "1a2b3c4"


def test_off_without_url_or_key(monkeypatch):
    monkeypatch.delenv("FLIGHTSTATS_URL", raising=False)
    monkeypatch.setenv("FLIGHTSTATS_KEY", "fs_pub_test")
    assert stats_reporter.report({"id": "abc12345", "platform": "web"}, {}, a_run()) is None


def test_posts_one_run_with_key_and_location(fake):
    run = a_run()
    device = {"id": "abc12345", "platform": "web"}
    stats_reporter.report(device, {"country": "NL", "region": "NH"}, run).join(5)
    [(got_device, headers, got_run)] = fake.runs()
    assert got_device == device and got_run == run
    assert headers["x-game-key"] == "fs_pub_test"
    assert headers["cf-ipcountry"] == "NL" and headers["cf-region-code"] == "NH"


def test_no_location_headers_when_unknown(fake):
    stats_reporter.report({"id": "abc12345", "platform": "web"}, {"country": "", "region": "TX"}, a_run()).join(5)
    [(_, headers, _)] = fake.runs()
    assert "cf-ipcountry" not in headers and "cf-region-code" not in headers


def test_server_errors_are_retried(fake):
    fake.statuses = [503, 429]
    assert stats_reporter.report({"id": "abc12345", "platform": "web"}, {}, a_run()).join(5) is None
    assert len(fake.requests) == 3


def test_dropped_after_three_tries(fake):
    fake.statuses = [500, 500, 500, 500]
    stats_reporter.report({"id": "abc12345", "platform": "web"}, {}, a_run()).join(5)
    assert len(fake.requests) == 3


def test_client_errors_are_not_retried(fake):
    fake.statuses = [401]
    stats_reporter.report({"id": "abc12345", "platform": "web"}, {}, a_run()).join(5)
    assert len(fake.requests) == 1


def test_unreachable_server_is_dropped_quietly(monkeypatch):
    monkeypatch.setenv("FLIGHTSTATS_URL", "http://127.0.0.1:9/api/v1/ingest")
    monkeypatch.setenv("FLIGHTSTATS_KEY", "fs_pub_test")
    monkeypatch.setattr(stats_reporter, "RETRY_DELAYS", (0, 0))
    thread = stats_reporter.report({"id": "abc12345", "platform": "web"}, {}, a_run())
    thread.join(5)
    assert not thread.is_alive()
