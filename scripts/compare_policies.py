#!/usr/bin/env python3
"""Play Agent policies against each other in-process (no server) and report win rates.

    cd Cards && SDL_VIDEODRIVER=dummy python3 scripts/compare_policies.py goal-seeking greedy --games 500

Seats alternate every game so neither policy always gets player 0.
"""
import argparse
import logging
import os
import random
import sys

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('LOG_DIR', os.path.join(os.path.dirname(__file__), '..', 'logs'))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from Agent import Agent, POLICIES, format_command  # noqa: E402
from Game import Board  # noqa: E402


class _NoNetwork:
    """Agent only needs getId() at construction; offline play never sends."""

    def __init__(self, pid):
        self.pid = pid

    def getId(self):
        return str(self.pid)


def play_game(policy_a, policy_b, a_is_player0, max_moves=5000):
    """Return 'a', 'b', or 'draw' (move cap hit or the deck ran dry)."""
    board = Board(0)
    board.startGame()
    seats = {0: policy_a, 1: policy_b} if a_is_player0 else {0: policy_b, 1: policy_a}
    agents = {pid: Agent(policy=pol, network=_NoNetwork(pid)) for pid, pol in seats.items()}

    for _ in range(max_moves):
        if board.winner is not None:
            winner_pid = board.winner - 1
            return 'a' if (winner_pid == 0) == a_is_player0 else 'b'
        pid = board.currentTurn
        agent = agents[pid]
        choice = agent.pick_move(agent.find_moves(board), board)
        if choice is None:
            return 'draw'
        action, value, location, source = choice
        try:
            ok = board.play(format_command(action, value, location, source), pid)
        except IndexError:
            return 'draw'  # deck exhausted
        if ok is False:
            raise RuntimeError(f"{seats[pid]} produced an illegal move: {choice}")
    return 'draw'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('policy_a', choices=POLICIES)
    parser.add_argument('policy_b', choices=POLICIES)
    parser.add_argument('--games', type=int, default=200)
    parser.add_argument('--seed', type=int, default=None)
    args = parser.parse_args()

    if args.seed is not None:
        random.seed(args.seed)
    logging.disable(logging.CRITICAL)  # agents log every move

    results = {'a': 0, 'b': 0, 'draw': 0}
    for i in range(args.games):
        results[play_game(args.policy_a, args.policy_b, a_is_player0=(i % 2 == 0))] += 1

    decided = results['a'] + results['b']
    print(f"{args.games} games: {args.policy_a} {results['a']}  –  {args.policy_b} {results['b']}"
          f"  (draws {results['draw']})")
    if decided:
        print(f"{args.policy_a} wins {100 * results['a'] / decided:.1f}% of decided games")


if __name__ == '__main__':
    main()
