"""Self-play environment for training an RL agent on Spite & Malice.

Wraps Game.Board directly (no server) with a small gym-like interface:
reset(), encode_state(pid), legal_actions(pid), step(action, pid).
See doc/RL_AGENT.md, Step 1.
"""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')

import numpy as np
from Game import Board

RANKS = ["Ace", "2", "3", "4", "5", "6", "7", "8", "9", "10", "Jack", "Queen", "King"]
SUITS = ["Hearts", "Diamonds", "Clubs", "Spades"]
ACTION_DIM = 60
MAX_STEPS = 500    # safety cap: a sensible game takes ~75 steps; random play can wander for 1000+

# Action indices (fixed):
#   0-19   hand[i]    -> field[j]    i = 0..4, j = 0..3   index = i*4 + j
#   20-23  goal top   -> field[j]                          index = 20 + j
#   24-39  discard[i] -> field[j]    i = 0..3              index = 24 + i*4 + j
#   40-59  hand[i]    -> discard[j]                        index = 40 + i*4 + j

REWARD_WIN = 1.0
REWARD_LOSE = -1.0
REWARD_FIELD_MOVE = 0.1
REWARD_DISCARD = 0.0


def _card(card):
    """Two floats for one card: rank and suit, scaled to 0..1. (-1, -1) for no card."""
    if card is None:
        return [-1.0, -1.0]
    return [RANKS.index(card.rank) / 12, SUITS.index(card.suit) / 3]


class SelfPlayEnv:
    def __init__(self, goal_size=7):
        self.goal_size = goal_size
        self.board = None
        self.steps = 0

    def reset(self):
        """Start a new game. Returns player 0's state."""
        self.board = Board(0, self.goal_size)
        self.board.startGame()
        self.steps = 0
        return self.encode_state(0)

    def _player(self, pid):
        return self.board.playerOne if pid == 0 else self.board.playerTwo

    def encode_state(self, pid):
        """30 floats describing what player `pid` can see."""
        me = self._player(pid)
        opp = self._player(1 - pid)
        s = []
        for i in range(5):                                   # my hand: 10
            s += _card(me.hand[i] if i < len(me.hand) else None)
        s += _card(me.goal[0] if me.goal else None)          # my goal top: 2
        s.append(len(me.goal) / self.goal_size)              # my goal size: 1
        for pile in me.discard:                              # my discard tops: 8
            s += _card(pile[-1] if pile else None)
        s.append(len(opp.goal) / self.goal_size)             # opponent goal size: 1
        for pile in self.board.field:                        # field piles: 8
            top = RANKS.index(pile[-1].rank) / 12 if pile else -1.0
            s += [len(pile) / 12, top]
        return np.array(s, dtype=np.float32)

    def _decode(self, action, pid):
        """Action index -> Board.play() command string, or None if no card is there."""
        me = self._player(pid)
        if action < 20:
            i, j = divmod(action, 4)
            return f"move:{me.hand[i]}:{j}:hand" if i < len(me.hand) else None
        if action < 24:
            j = action - 20
            return f"move:{me.goal[0]}:{j}:goal" if me.goal else None
        if action < 40:
            i, j = divmod(action - 24, 4)
            pile = me.discard[i]
            return f"move:{pile[-1]}:{j}:discard{i}" if pile else None
        i, j = divmod(action - 40, 4)
        return f"discard:{me.hand[i]}:{j}" if i < len(me.hand) else None

    def legal_actions(self, pid):
        """60 booleans: True where the action is allowed right now."""
        mask = np.zeros(ACTION_DIM, dtype=bool)
        for a in range(ACTION_DIM):
            cmd = self._decode(a, pid)
            if cmd is None:
                continue
            action, value, location = cmd.split(':', 2)
            mask[a] = self.board.isLegal(action, value, location, pid)
        return mask

    def step(self, action, pid):
        """Play `action` for player `pid`. Returns (next_state, reward, done).

        next_state and reward are from `pid`'s point of view.
        """
        cmd = self._decode(action, pid)
        if cmd is None or not self.board.play(cmd, pid):
            raise ValueError(f"illegal action {action} ({cmd}) for player {pid}")
        self.steps += 1

        winner = self.board.winner            # 1-based: 1 = player 0, 2 = player 1
        if winner is not None:
            reward = REWARD_WIN if winner == pid + 1 else REWARD_LOSE
            done = True
        else:
            reward = REWARD_FIELD_MOVE if cmd.startswith("move") else REWARD_DISCARD
            # Draw: too long, or the player to move is stuck (deck empty and no
            # card anywhere can be played; Game.Board has no rule for this).
            done = (self.steps >= MAX_STEPS
                    or not self.legal_actions(self.board.currentTurn).any())
        return self.encode_state(pid), reward, done


if __name__ == "__main__":
    # Smoke test: random legal moves for both players, a few games.
    import random
    from collections import Counter
    env = SelfPlayEnv()
    for game in range(5):
        env.reset()
        done, rewards = False, Counter()
        while not done:
            pid = env.board.currentTurn
            legal = np.flatnonzero(env.legal_actions(pid))
            _, r, done = env.step(int(random.choice(legal)), pid)
            rewards[(pid, r)] += 1
        print(f"game {game}: {env.steps} steps, winner={env.board.winner}, "
              f"state size={len(env.encode_state(0))}, rewards (player, value): {dict(rewards)}")
