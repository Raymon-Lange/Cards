"""Checks for the parts of RLAgent.py you write yourself (select_action, bellman_target).

Run: python -m pytest -q tests/test_rl_agent.py
Skipped when torch isn't installed (it isn't in requirements.txt; see requirements-rl.txt).
"""
import os
import sys

import pytest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

torch = pytest.importorskip("torch")
np = pytest.importorskip("numpy")

from RLAgent import RLAgent  # noqa: E402

STATE = np.zeros(30, dtype=np.float32)


def agent_with_q(values):
    """An agent whose network ignores the state and always outputs `values`."""
    agent = RLAgent(30)
    fixed = torch.tensor(values, dtype=torch.float32)
    agent.policy_net.forward = lambda x: fixed.clone()
    return agent


def mask_of(legal):
    m = np.zeros(60, dtype=bool)
    m[legal] = True
    return m


# ── select_action (Lesson 7) ────────────────────────────────────────────────

def test_exploit_picks_highest_q():
    q = [0.0] * 60
    q[7] = 0.9
    q[12] = 0.5
    agent = agent_with_q(q)
    assert agent.select_action(STATE, mask_of([7, 12]), epsilon=0.0) == 7


def test_exploit_skips_illegal_even_if_best():
    # Lesson 7's example: the 0.9 is illegal, so the 0.5 wins.
    q = [0.0] * 60
    q[0], q[1], q[2], q[3] = 0.9, 0.2, 0.5, 0.7
    agent = agent_with_q(q)
    assert agent.select_action(STATE, mask_of([1, 2]), epsilon=0.0) == 2


def test_exploit_handles_all_negative_q():
    # Masking with 0 instead of a huge negative number would fail here.
    q = [-5.0] * 60
    q[30] = -2.0
    agent = agent_with_q(q)
    assert agent.select_action(STATE, mask_of([30, 31]), epsilon=0.0) == 30


def test_explore_only_returns_legal_actions():
    agent = agent_with_q([1.0] * 60)
    legal = [3, 41, 58]
    picks = {agent.select_action(STATE, mask_of(legal), epsilon=1.0) for _ in range(200)}
    assert picks <= set(legal)
    assert len(picks) > 1, "epsilon=1.0 should pick randomly, not always the same action"


def test_returns_plain_int():
    agent = agent_with_q([0.0] * 60)
    a = agent.select_action(STATE, mask_of([5]), epsilon=0.0)
    assert type(a) is int


# ── bellman_target (Lesson 4) ───────────────────────────────────────────────

def target(r, q_next, done):
    agent = RLAgent(30)
    out = agent.bellman_target(torch.tensor([r]), torch.tensor([q_next]), torch.tensor([done]))
    return float(out[0])


def test_target_field_move():
    assert target(0.1, 0.5, 0.0) == pytest.approx(0.595)


def test_target_discard_that_leads_somewhere_good():
    assert target(0.0, 0.8, 0.0) == pytest.approx(0.792)


def test_target_ignores_future_when_done():
    assert target(1.0, 0.7, 1.0) == pytest.approx(1.0)
    assert target(-1.0, 0.7, 1.0) == pytest.approx(-1.0)
