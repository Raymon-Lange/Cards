"""
Generate gameplay.gif by rendering the real Display.py code headlessly.

- SDL_VIDEODRIVER=dummy  → no screen needed
- Scripts moves via Board.play() (same path the server uses)
- Captures each frame with pygame.surfarray → PIL → animated GIF

Usage:
    python scripts/make_gif_display.py [--out PATH]
Writes gameplay.gif in the current folder unless --out is given. The landing
page lives in the portfolio repo: write to <portfolio>/cards/assets/gameplay.gif.
"""

import argparse
import os, sys

_ap = argparse.ArgumentParser(description="Render gameplay.gif from the real Display.py code")
_ap.add_argument('--out', default='gameplay.gif', help='where to write the GIF (default: ./gameplay.gif)')
OUT = os.path.abspath(_ap.parse_args().out)   # resolved before the chdir below

os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'

# Must run from Cards/ so asset paths resolve
CARDS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
os.chdir(CARDS_DIR)
sys.path.insert(0, CARDS_DIR)

import pygame
import numpy as np
from PIL import Image

from Display import Display
from Game import Board, Deck

RANKS = Deck().ranks   # ["Ace","2",…,"King"]


# ── Greedy move picker (mirrors Agent.py logic) ────────────────────────────

def find_field_move(player, field):
    """Return (card_str, field_idx) for the best field play, or None."""
    sources = list(player.hand)
    if player.goal:
        sources.append(player.goal[0])
    for dp in player.discard:
        if dp:
            sources.append(dp[-1])

    for card in sources:
        for i, pile in enumerate(field):
            if len(pile) == 0:
                if card.rank in ('Ace', 'King'):
                    return str(card), i
            else:
                top_idx = len(pile) - 1
                card_idx = RANKS.index(card.rank)
                if card_idx - top_idx == 1 or card.rank == 'King':
                    return str(card), i
    return None


def find_discard_move(player):
    """Return (card_str, discard_idx) for a hand card we can discard, or None."""
    if not player.hand:
        return None
    # prefer empty slot
    for i, dp in enumerate(player.discard):
        if not dp:
            return str(player.hand[0]), i
    for i, dp in enumerate(player.discard):
        if dp:
            return str(player.hand[0]), i
    return None


# ── Frame capture ──────────────────────────────────────────────────────────

frames    = []
durations = []

def capture(disp, ms=110):
    disp.drawBoard()
    pygame.display.flip()
    raw = pygame.surfarray.array3d(disp.window)   # (W, H, 3)
    img = Image.fromarray(raw.swapaxes(0, 1))     # (H, W, 3)
    # Downscale for a reasonable GIF size
    img = img.resize((540, 405), Image.LANCZOS)
    frames.append(img)
    durations.append(ms)


def hold(disp, ms=260):
    capture(disp, ms)


# ── Main ───────────────────────────────────────────────────────────────────

def main():
    disp = Display()
    disp.playerId = 0          # we watch from player-1's perspective

    board = Board(0)
    board.startGame()
    board.ready = True
    disp.game = board

    # opening snapshot
    for _ in range(3):
        hold(disp, 300)

    moves_played = 0
    turn_limit   = 40          # max total moves before we stop

    while moves_played < turn_limit and board.winner is None:
        pid    = board.currentTurn
        player = board.playerOne if pid == 0 else board.playerTwo

        result = find_field_move(player, board.field)
        if result:
            card_str, field_idx = result
            board.play(f"move:{card_str}:{field_idx}", pid)
            disp.game = board
            capture(disp, 120)
            hold(disp, 220)
            moves_played += 1
        else:
            result = find_discard_move(player)
            if result:
                card_str, disc_idx = result
                if pid == 0:
                    board.play(f"discard:{card_str}:{disc_idx}", pid)
                else:
                    # Work around a bug in Game.discard() for player 1:
                    # manually move the card to the discard pile and advance turn.
                    card_obj = next(c for c in player.hand if str(c) == card_str)
                    x = 80 + 91 * (disc_idx + 1)
                    y = 365
                    card_obj.move(x, y)
                    player.discard[disc_idx].append(card_obj)
                    player.hand.remove(card_obj)
                    board.currentTurn = 0
                    board.dealPlayer(0)
                disp.game = board
                capture(disp, 120)
                hold(disp, 300)
                moves_played += 1
            else:
                # stuck – just advance turn manually to avoid infinite loop
                board.currentTurn = (board.currentTurn + 1) % 2
                board.dealPlayer(board.currentTurn)

    # linger on final state
    for _ in range(5):
        hold(disp, 400)

    # ── Save ──────────────────────────────────────────────────────────────
    os.makedirs(os.path.dirname(OUT), exist_ok=True)

    # Build a single palette from the first frame and apply to all (smaller file)
    palette_frames = []
    ref = frames[0].quantize(colors=96, method=Image.Quantize.MEDIANCUT)
    palette_frames.append(ref)
    for f in frames[1:]:
        palette_frames.append(f.quantize(palette=ref, dither=0))

    palette_frames[0].save(
        OUT,
        save_all=True,
        append_images=palette_frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )

    size_kb = os.path.getsize(OUT) // 1024
    print(f"Saved {OUT}  ({len(frames)} frames, {size_kb} KB)")


if __name__ == '__main__':
    main()
