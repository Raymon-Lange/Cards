# Plan: LLM Policy for Spite & Malice Agent (Claude Sonnet)

## Context

The existing `Agent.py` already supports `greedy` and `random` policies. The user wants a third `llm` policy where Claude Sonnet picks moves by reasoning about the game state. This slots cleanly into the existing architecture: `find_moves()` already enumerates all legal moves as `(action, card_str, location, source)` tuples — Claude just needs to pick from that numbered list, which guarantees no illegal moves and makes response parsing trivial.

## Files to Change

- **`Cards/requirements.txt`** — add `anthropic`
- **`Cards/Agent.py`** — add `llm` to argparse choices, add `format_board_for_llm()` and `_pick_move_llm()` methods, dispatch from `pick_move()`

## Implementation

### 1. `requirements.txt`

Add one line:
```
anthropic
```

### 2. `Agent.py` — `format_board_for_llm(board, moves)` method

Serialize game state into human-readable text. Key sections:
- **Your hand** — list all cards
- **Your goal pile** — top card + count remaining (goal of the game is to empty it)
- **Your discard piles** — top card of each (0–3), or "empty"
- **Opponent's goal pile** — top card + count (shows urgency)
- **Opponent's discard piles** — tops only
- **Field piles** — each of the 8 shared center stacks: top card + count, or "empty (start with Ace or King)"
- **Deck size** — cards remaining
- **Numbered move list** — e.g. `"1. Play AceHearts (from goal) → field pile 3"`, `"2. Discard 7Clubs → your discard pile 0"`

Helper: `def _fmt_card(card): return f"{card.rank} of {card.suit}"` for readable card names in the board description.

### 3. `Agent.py` — `_pick_move_llm(moves, board)` method

```python
def _pick_move_llm(self, moves, board):
    import anthropic, json
    client = anthropic.Anthropic()   # reads ANTHROPIC_API_KEY from env
    board_text = self.format_board_for_llm(board, moves)

    system = """You are an expert Spite & Malice card game player.
Rules:
- Goal: empty your goal pile (top card index 0) before your opponent empties theirs
- Field piles: shared center stacks built Ace->2->3...->Queen->King (King completes and clears a stack)
- Kings are wildcards on non-empty field piles
- Each turn ends by discarding one hand card; server auto-deals back to 5 cards
- Priority: play from goal pile first > hand > discard piles"""

    prompt = f"{board_text}\n\nRespond with ONLY a JSON object: {{\"move_number\": N, \"reasoning\": \"brief reason\"}} where N is 1-{len(moves)}."

    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=256,
            system=system,
            messages=[{"role": "user", "content": prompt}]
        )
        result = json.loads(response.content[0].text.strip())
        idx = result["move_number"] - 1
        if 0 <= idx < len(moves):
            choice = moves[idx]
            logger.info(f"LLM chose move {result['move_number']}: {result['reasoning'][:100]}")
            return choice
    except Exception as e:
        logger.warning(f"LLM pick failed ({e}); falling back to greedy")

    return self._pick_move_greedy(moves)
```

### 4. `Agent.py` — Refactor `pick_move()` dispatch

Extract the existing greedy body into `_pick_move_greedy(moves)`. Update `pick_move()` to dispatch:

```python
def pick_move(self, moves, board):
    if not moves:
        return None
    if self.policy == 'random':
        ...  # existing random logic
    if self.policy == 'llm':
        return self._pick_move_llm(moves, board)
    return self._pick_move_greedy(moves)  # default: greedy
```

### 5. `argparse` in `main()`

Change `choices=['greedy', 'random']` to `choices=['greedy', 'random', 'llm']`.

Also update `CLAUDE.md` run example to add `llm` to the policy list.

## Usage

```bash
# Set your API key
export ANTHROPIC_API_KEY=sk-ant-...
export SDL_VIDEODRIVER=dummy

# Run the LLM agent
python3 Agent.py --policy llm --delay 1.0
```

The `--delay 1.0` gives Claude time to respond (default 0.3 is tight for API calls).

## Verification

1. Start server: `export SDL_VIDEODRIVER=dummy && python3 Server.py`
2. Run LLM agent: `python3 Agent.py --policy llm --delay 1.0 --loglevel INFO`
3. Confirm log lines like `LLM chose move 2: Play goal pile Ace onto empty field pile` appear each turn
4. Run existing tests to confirm no regressions: `python -m pytest -q tests/`
5. Optionally play against it via the GUI client (`python3 Client.py`)
