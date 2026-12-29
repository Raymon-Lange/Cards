"""DQN agent for Spite & Malice: Q-network, replay buffer, action choice and training step.

See doc/RL_AGENT.md, Step 2, and the lessons in ../lessons/.
The two methods marked "YOUR TURN" are left for you to write.
Check them with:  python -m pytest -q tests/test_rl_agent.py
"""
import random
from collections import deque

import numpy as np
import torch
import torch.nn as nn


class QNetwork(nn.Module):
    """State (30 floats) in, one Q-value per action (60) out. Lesson 2."""

    def __init__(self, state_dim, action_dim=60):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(state_dim, 128), nn.ReLU(),
            nn.Linear(128, 128), nn.ReLU(),
            nn.Linear(128, action_dim),
        )

    def forward(self, x):
        return self.net(x)


class ReplayBuffer:
    """The last `capacity` experiences (s, a, r, s_, done). Lesson 6."""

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
        self.target_net = QNetwork(state_dim)                                   # Lesson 5
        self.target_net.load_state_dict(self.policy_net.state_dict())
        self.optimizer = torch.optim.Adam(self.policy_net.parameters(), lr=lr)  # Lesson 3
        self.buffer = ReplayBuffer()
        self.gamma = gamma
        self.steps = 0

    def select_action(self, state, legal_mask, epsilon=0.1):
        """Return one action index (an int from 0 to 59) for `state`. Lesson 7.

        state:      numpy array of 30 floats (SelfPlayEnv.encode_state)
        legal_mask: numpy array of 60 booleans, True = allowed (SelfPlayEnv.legal_actions)
        epsilon:    chance of a random legal action instead of the network's best

        Must never return an illegal action.
        """
        # YOUR TURN.
        # Hints: random.random(), np.flatnonzero(legal_mask), np.random.choice,
        #        torch.no_grad(), self.policy_net(torch.FloatTensor(state)),
        #        torch.BoolTensor(legal_mask), ~ (flip), q.argmax().
        # Return a plain int: int(...).
        raise NotImplementedError("select_action: your turn")

    def bellman_target(self, r, q_next, done):
        """The Bellman target for a batch. Lesson 4.

        r:      tensor of rewards, shape (64,)
        q_next: tensor of the best Q-value in each next state, from target_net, shape (64,)
        done:   tensor of 1.0 (episode ended) or 0.0, shape (64,)
        Returns a tensor of shape (64,).
        """
        # YOUR TURN: one line. Use self.gamma.
        raise NotImplementedError("bellman_target: your turn")

    def train_step(self, batch_size=64):
        """One gradient-descent step on a random batch from the buffer. Lessons 3-6."""
        if len(self.buffer) < batch_size:
            return None
        s, a, r, s_, done = zip(*self.buffer.sample(batch_size))
        s = torch.FloatTensor(np.array(s))
        a = torch.LongTensor(a)
        r = torch.FloatTensor(r)
        s_ = torch.FloatTensor(np.array(s_))
        done = torch.FloatTensor(done)

        q_val = self.policy_net(s).gather(1, a.unsqueeze(1)).squeeze(1)  # Q of the action taken
        q_next = self.target_net(s_).max(1)[0].detach()                 # best guess, next state
        target = self.bellman_target(r, q_next, done)

        loss = nn.MSELoss()(q_val, target)
        self.optimizer.zero_grad()
        loss.backward()
        self.optimizer.step()

        self.steps += 1
        if self.steps % 200 == 0:
            self.target_net.load_state_dict(self.policy_net.state_dict())
        return loss.item()

    def save(self, path):
        torch.save(self.policy_net.state_dict(), path)

    def load(self, path):
        self.policy_net.load_state_dict(torch.load(path))
        self.target_net.load_state_dict(self.policy_net.state_dict())
