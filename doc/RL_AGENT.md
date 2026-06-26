# Runbook: Self-Learning RL Agent for Spite & Malice

## Overview

Build a Deep Q-Network (DQN) agent that learns to play Spite & Malice by playing itself thousands of times. No server needed during training — `Game.Board` is used directly, which is 100× faster than going through TCP.

After training, the agent can plug into the existing `Agent.py` framework and play against humans over the server.

---

## Prerequisites

```bash
cd Cards/
source venv/bin/activate
pip install numpy torch
```

Add to `requirements.txt`:
```
numpy
torch
```

---

## Step 1 — Create `SelfPlayEnv.py`

This wraps `Game.Board` with a gym-like interface. Key methods:

| Method | Purpose |
|--------|---------|
| `reset()` | New game, deal cards, return encoded state |
| `step(action_idx)` | Apply action, return `(next_state, reward, done)` |
| `legal_actions()` | Return 60-dim boolean mask of valid moves |
| `encode_state(player_id)` | Encode board as flat numpy vector |

### State encoding (~30 floats)
- **My hand**: 5 slots × 2 values (rank_idx 0–12, suit_idx 0–3), `-1` if empty
- **My goal top**: 2 values; **goal pile size**: 1 value (normalized by 7)
- **My 4 discard tops**: 4 × 2 values (`-1` if pile empty)
- **Opponent goal size**: 1 value (normalized by 7 — partial info only)
- **4 field piles**: each as `(pile_size / 12, top_rank_idx / 12)` = 4 × 2 values

### Action space (60 actions, fixed indices)
| Index range | Action |
|-------------|--------|
| 0–19  | Move `hand[i]` → `field[j]` (`i`=0..4, `j`=0..3) |
| 20–23 | Move goal top → `field[j]` |
| 24–39 | Move `discard[i]` top → `field[j]` (`i`=0..3, `j`=0..3) |
| 40–59 | Discard `hand[i]` → `discard[j]` (`i`=0..4, `j`=0..3) |

Illegal actions are masked to `−inf` before `argmax` during action selection.

### Reward shaping
| Event | Reward |
|-------|--------|
| Win game | `+1.0` |
| Lose game | `−1.0` |
| Card moved to field pile | `+0.1` |
| Discard (end turn) | `0.0` |

### Skeleton
```python
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')

import numpy as np
from Game import Board

RANKS = ["Ace","2","3","4","5","6","7","8","9","10","Jack","Queen","King"]
SUITS = ["Hearts","Diamonds","Clubs","Spades"]
ACTION_DIM = 60

class SelfPlayEnv:
    def reset(self):
        self.board = Board(0)
        self.board.startGame()
        return self.encode_state(0)

    def encode_state(self, pid):
        # ... encode hand, goal, discards, field, opponent goal size
        pass

    def legal_actions(self, pid):
        mask = np.zeros(ACTION_DIM, dtype=bool)
        # mirror logic from Agent.find_moves() but map to action indices
        return mask

    def step(self, action_idx, pid):
        # decode action_idx → Board.play() command string
        # call self.board.play(cmd, pid)
        # compute reward, check winner
        # return next_state, reward, done
        pass
```

---

## Step 2 — Create `RLAgent.py`

### Network architecture
```
Input (state_dim) → Linear(128) → ReLU → Linear(128) → ReLU → Linear(60)
```

### Key components

```python
import torch
import torch.nn as nn
import numpy as np
from collections import deque
import random

class QNetwork(nn.Module):
    def __init__(self, state_dim, action_dim=60):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(state_dim, 128), nn.ReLU(),
            nn.Linear(128, 128),       nn.ReLU(),
            nn.Linear(128, action_dim)
        )
    def forward(self, x):
        return self.net(x)

class ReplayBuffer:
    def __init__(self, capacity=10_000):
        self.buf = deque(maxlen=capacity)
    def push(self, s, a, r, s_, done):
        self.buf.append((s, a, r, s_, done))
    def sample(self, n):
        return random.sample(self.buf, n)
    def __len__(self):
        return len(self.buf)

class RLAgent:
    def __init__(self, state_dim, lr=1e-3, gamma=0.99):
        self.policy_net = QNetwork(state_dim)
        self.target_net = QNetwork(state_dim)
        self.target_net.load_state_dict(self.policy_net.state_dict())
        self.optimizer = torch.optim.Adam(self.policy_net.parameters(), lr=lr)
        self.buffer = ReplayBuffer()
        self.gamma = gamma
        self.steps = 0

    def select_action(self, state, legal_mask, epsilon=0.1):
        if random.random() < epsilon:
            legal_idxs = np.where(legal_mask)[0]
            return int(np.random.choice(legal_idxs))
        with torch.no_grad():
            q = self.policy_net(torch.FloatTensor(state))
            q[~torch.BoolTensor(legal_mask)] = -1e9
            return int(q.argmax())

    def train_step(self, batch_size=64):
        if len(self.buffer) < batch_size:
            return
        batch = self.buffer.sample(batch_size)
        s, a, r, s_, done = zip(*batch)
        s     = torch.FloatTensor(s)
        a     = torch.LongTensor(a)
        r     = torch.FloatTensor(r)
        s_    = torch.FloatTensor(s_)
        done  = torch.FloatTensor(done)

        q_val  = self.policy_net(s).gather(1, a.unsqueeze(1)).squeeze()
        q_next = self.target_net(s_).max(1)[0].detach()
        target = r + self.gamma * q_next * (1 - done)

        loss = nn.MSELoss()(q_val, target)
        self.optimizer.zero_grad()
        loss.backward()
        self.optimizer.step()

        self.steps += 1
        if self.steps % 200 == 0:
            self.target_net.load_state_dict(self.policy_net.state_dict())

    def save(self, path):
        torch.save(self.policy_net.state_dict(), path)

    def load(self, path):
        self.policy_net.load_state_dict(torch.load(path))
        self.target_net.load_state_dict(self.policy_net.state_dict())
```

---

## Step 3 — Create `train_self_play.py`

```python
import argparse, os, random
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')

from SelfPlayEnv import SelfPlayEnv
from RLAgent import RLAgent

def train(episodes, model_out, load_model=None):
    env = SelfPlayEnv()
    state_dim = len(env.reset())
    learner  = RLAgent(state_dim)
    opponent = RLAgent(state_dim)   # frozen copy, updated every 50 eps

    if load_model:
        learner.load(load_model)
    opponent.policy_net.load_state_dict(learner.policy_net.state_dict())

    wins = 0
    for ep in range(1, episodes + 1):
        state = env.reset()
        done = False
        epsilon = max(0.05, 1.0 - ep / (episodes * 0.8))

        while not done:
            current_pid = env.board.currentTurn
            mask = env.legal_actions(current_pid)

            if current_pid == 0:   # learner's turn
                action = learner.select_action(state, mask, epsilon)
            else:                  # opponent's turn (frozen)
                opp_state = env.encode_state(1)
                action = opponent.select_action(opp_state, mask, epsilon=0.0)

            next_state, reward, done = env.step(action, current_pid)

            if current_pid == 0:
                learner.buffer.push(state, action, reward, next_state, done)
                learner.train_step()

            state = next_state

        if env.board.winner == 1:
            wins += 1

        # Periodically update opponent and save
        if ep % 50 == 0:
            opponent.policy_net.load_state_dict(learner.policy_net.state_dict())
        if ep % 100 == 0:
            os.makedirs("models", exist_ok=True)
            path = f"models/rl_agent_{ep}.pth"
            learner.save(path)
            print(f"Episode {ep:5d} | win rate: {wins/100:.1%} | ε={epsilon:.3f} | saved {path}")
            wins = 0

    learner.save(model_out)
    print(f"Training done. Final model saved to {model_out}")

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--episodes',   type=int, default=5000)
    parser.add_argument('--model-out',  default='models/rl_agent_final.pth')
    parser.add_argument('--load-model', default=None)
    args = parser.parse_args()
    train(args.episodes, args.model_out, args.load_model)
```

---

## Step 4 — Connect Trained Agent to the Live Server (optional)

After training, modify `Agent.py` to add an `rl` policy:

```python
# In Agent.__init__:
if policy == 'rl':
    from RLAgent import RLAgent
    from SelfPlayEnv import SelfPlayEnv
    self.env = SelfPlayEnv()
    state_dim = len(self.env.reset())
    self.rl_agent = RLAgent(state_dim)
    self.rl_agent.load(args.model)   # pass via --model flag

# In Agent.pick_move():
if self.policy == 'rl':
    state = self.env.encode_state(int(self.player_id))
    mask  = self.env.legal_actions(int(self.player_id))
    # sync env board state with live board before selecting action
    self.env.board = board
    return self.rl_agent.select_action(state, mask, epsilon=0.0)
```

Run the trained agent:
```bash
python3 Agent.py --policy rl --model models/rl_agent_final.pth
```

---

## Running the Training

```bash
# Quick smoke test (10 episodes)
export SDL_VIDEODRIVER=dummy
python3 train_self_play.py --episodes 10

# Full training run (~5000 episodes, takes a few minutes on CPU)
python3 train_self_play.py --episodes 5000

# Resume from checkpoint
python3 train_self_play.py --episodes 5000 --load-model models/rl_agent_2000.pth
```

**Expected results:**
- Early episodes: win rate ~50% (both agents random/untrained)
- After 1000 episodes: win rate should climb to 55–65%
- After 5000 episodes: win rate 65–75%+ against frozen opponent

---

## Verify Nothing Is Broken

```bash
python -m pytest -q tests/
```

---

## File Summary

| File | Status | Purpose |
|------|--------|---------|
| `SelfPlayEnv.py` | Create | Board wrapper + state encoding |
| `RLAgent.py` | Create | DQN network + replay buffer |
| `train_self_play.py` | Create | Self-play training loop |
| `Agent.py` | Modify (optional) | Add `rl` policy to live agent |
| `requirements.txt` | Modify | Add `numpy`, `torch` |
