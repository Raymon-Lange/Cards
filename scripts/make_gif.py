"""
Generate a gameplay animation GIF for the Spite & Malice showcase site.
Shows a simulated sequence: drawing, playing to field stacks, completing a stack.

Usage:
    python scripts/make_gif.py [--out PATH]
Output:
    gameplay.gif in the current folder, unless --out is given. The landing page
    lives in the portfolio repo: write to <portfolio>/cards/assets/gameplay.gif.
"""

import argparse
import os
from PIL import Image, ImageDraw, ImageFont

_ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
_ap.add_argument('--out', default='gameplay.gif', help='where to write the GIF (default: ./gameplay.gif)')

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets')
OUT    = os.path.abspath(_ap.parse_args().out)

W, H       = 680, 420
FPS_DELAY  = 80   # ms per frame (≈12 fps)
HOLD_DELAY = 160  # linger on key moments
BG_COLOR   = (26, 90, 52)    # felt green
DARK_GREEN = (18, 64, 36)
GOLD       = (245, 197, 24)
WHITE      = (248, 244, 239)
RED_CARD   = (192, 57, 43)
BLACK_CARD = (30, 30, 30)
SHADOW     = (0, 0, 0, 120)

CARD_W, CARD_H = 58, 84
FIELD_Y        = H // 2 - CARD_H // 2 - 10
HAND_Y         = H - CARD_H - 22
GOAL_X, GOAL_Y = 18, FIELD_Y
DISCARD_X      = W - CARD_W - 18


def load_card(suit, rank):
    path = os.path.join(ASSETS, suit, f'{suit}{rank}.png')
    try:
        img = Image.open(path).convert('RGBA')
        img = img.resize((CARD_W, CARD_H), Image.LANCZOS)
        return img
    except FileNotFoundError:
        return make_placeholder(suit, rank)


def load_back(color='Red'):
    path = os.path.join(ASSETS, 'backs', f'Back{color}.png')
    try:
        img = Image.open(path).convert('RGBA')
        return img.resize((CARD_W, CARD_H), Image.LANCZOS)
    except FileNotFoundError:
        return make_back_placeholder()


def make_placeholder(suit, rank):
    img = Image.new('RGBA', (CARD_W, CARD_H), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, CARD_W-1, CARD_H-1], radius=5, outline=(180, 180, 180), width=2)
    color = RED_CARD if suit in ('Hearts', 'Diamonds') else BLACK_CARD
    sym = {'Hearts': '♥', 'Diamonds': '♦', 'Clubs': '♣', 'Spades': '♠'}[suit]
    try:
        font = ImageFont.truetype(os.path.join(ASSETS, 'font', 'PressStart2P-vaV7.ttf'), 9)
    except Exception:
        font = ImageFont.load_default()
    d.text((4, 4), rank[:2], fill=color, font=font)
    d.text((CARD_W//2 - 8, CARD_H//2 - 8), sym, fill=color, font=font)
    return img


def make_back_placeholder():
    img = Image.new('RGBA', (CARD_W, CARD_H), (30, 80, 160, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([2, 2, CARD_W-3, CARD_H-3], radius=5, outline=(200, 200, 200), width=1)
    return img


def new_frame():
    bg = Image.new('RGB', (W, H), BG_COLOR)
    d  = ImageDraw.Draw(bg)
    # subtle felt texture — darker border
    d.rectangle([0, 0, W-1, H-1], outline=DARK_GREEN, width=8)
    # central divider line
    d.line([(0, H//2), (W, H//2)], fill=(0, 0, 0, 40), width=1)
    return bg, d


def place_card(frame, card_img, x, y, highlight=False):
    """Paste a card image; draw a glow border if highlighted."""
    if highlight:
        glow = Image.new('RGBA', (CARD_W+6, CARD_H+6), (245, 197, 24, 180))
        frame.paste(glow, (x-3, y-3), glow)
    if card_img.mode == 'RGBA':
        frame.paste(card_img, (x, y), card_img)
    else:
        frame.paste(card_img, (x, y))


def draw_label(d, text, x, y, color=GOLD):
    try:
        font = ImageFont.truetype(os.path.join(ASSETS, 'font', 'PressStart2P-vaV7.ttf'), 7)
    except Exception:
        font = ImageFont.load_default()
    d.text((x, y), text, fill=color, font=font)


def draw_pile_label(d, text, x, y):
    draw_label(d, text, x, y, color=(200, 200, 200))


def empty_slot(d, x, y, label=''):
    d.rounded_rectangle([x, y, x+CARD_W, y+CARD_H], radius=5,
                         outline=(60, 120, 70), width=2)
    if label:
        lx = x + CARD_W//2 - len(label)*3
        ly = y + CARD_H//2 - 5
        draw_label(d, label, lx, ly, color=(60, 120, 70))


# ── Pre-load cards used in the sequence ─────────────────────────────────────
back        = load_back('Red')
c_ace_h     = load_card('Hearts',   'Ace')
c_2_s       = load_card('Spades',   '2')
c_3_d       = load_card('Diamonds', '3')
c_4_c       = load_card('Clubs',    '4')
c_king_h    = load_card('Hearts',   'King')
c_ace_d     = load_card('Diamonds', 'Ace')
c_2_h       = load_card('Hearts',   '2')
c_7_s       = load_card('Spades',   '7')
c_jack_d    = load_card('Diamonds', 'Jack')
c_discard_q = load_card('Clubs',    'Queen')
c_5_h       = load_card('Hearts',   '5')
c_6_c       = load_card('Clubs',    '6')


def build_scene(
    field_slots,       # list of (card_img | None, label_str)
    hand_cards,        # list of card_img  (up to 5)
    goal_top,          # card_img for goal pile top
    goal_count=5,
    discard_tops=None, # list of up-to-4 card_img|None
    highlight_hand=-1,
    highlight_field=-1,
    status_text='',
    opponent_hand=4,
    opponent_goal=6,
):
    frame, d = new_frame()

    # ── Section labels ───────────────────────────────────────────────────────
    draw_pile_label(d, 'FIELD', W//2 - 18, FIELD_Y - 16)
    draw_pile_label(d, 'GOAL',  GOAL_X, GOAL_Y - 14)
    draw_pile_label(d, 'DISCARD', DISCARD_X - 10, FIELD_Y - 14)
    draw_pile_label(d, 'OPP',  GOAL_X, 14)

    # ── Opponent (top strip, face-down) ──────────────────────────────────────
    opp_hand_x = W//2 - (opponent_hand * (CARD_W//2 + 4)) // 2
    small_w, small_h = 40, 58
    small_back = back.resize((small_w, small_h), Image.LANCZOS)
    for i in range(opponent_hand):
        frame.paste(small_back, (opp_hand_x + i*(small_w//2 + 3), 8), small_back)
    # opponent goal pile
    opp_goal_small = back.resize((small_w, small_h), Image.LANCZOS)
    frame.paste(opp_goal_small, (GOAL_X, 8), opp_goal_small)
    draw_pile_label(d, f'x{opponent_goal}', GOAL_X + small_w + 2, 8 + small_h//2 - 4)

    # ── Goal pile (player) ───────────────────────────────────────────────────
    # Stack shadow
    for i in range(min(goal_count - 1, 4)):
        offset = i * 2
        d.rounded_rectangle(
            [GOAL_X + offset, GOAL_Y + offset,
             GOAL_X + CARD_W + offset, GOAL_Y + CARD_H + offset],
            radius=5, fill=(20, 60, 30)
        )
    place_card(frame, goal_top, GOAL_X, GOAL_Y)
    draw_pile_label(d, f'x{goal_count}', GOAL_X + CARD_W + 4, GOAL_Y + CARD_H//2 - 4)

    # ── Field stacks ─────────────────────────────────────────────────────────
    n_field = len(field_slots)
    total_field_w = n_field * CARD_W + (n_field - 1) * 16
    field_start_x = W//2 - total_field_w//2

    for i, (card, label) in enumerate(field_slots):
        fx = field_start_x + i * (CARD_W + 16)
        hl = (i == highlight_field)
        if card is None:
            empty_slot(d, fx, FIELD_Y, label)
        else:
            place_card(frame, card, fx, FIELD_Y, highlight=hl)
            if label:
                draw_pile_label(d, label, fx + 2, FIELD_Y + CARD_H + 3)

    # ── Discard stacks ───────────────────────────────────────────────────────
    discard_tops = discard_tops or [None, None, None, None]
    for j, dc in enumerate(discard_tops[:4]):
        dy = FIELD_Y - 10 + j * (CARD_H // 4 + 4)
        if dc is None:
            empty_slot(d, DISCARD_X, dy - j*2, '')
        else:
            small_dc = dc.resize((CARD_W - 8, CARD_H - 10), Image.LANCZOS)
            frame.paste(small_dc, (DISCARD_X + 4, dy), small_dc if small_dc.mode == 'RGBA' else None)

    # ── Player hand ──────────────────────────────────────────────────────────
    hand_total_w = len(hand_cards) * CARD_W + (len(hand_cards) - 1) * 8
    hand_start_x = W//2 - hand_total_w//2

    for k, card in enumerate(hand_cards):
        hx = hand_start_x + k * (CARD_W + 8)
        hl = (k == highlight_hand)
        place_card(frame, card, hx, HAND_Y, highlight=hl)

    # ── Status text ──────────────────────────────────────────────────────────
    if status_text:
        try:
            font = ImageFont.truetype(os.path.join(ASSETS, 'font', 'PressStart2P-vaV7.ttf'), 8)
        except Exception:
            font = ImageFont.load_default()
        tw = d.textlength(status_text, font=font)
        tx = W//2 - tw//2
        d.rectangle([tx-6, H//2 - 14, tx + tw + 6, H//2 + 6], fill=(0, 0, 0, 180))
        d.text((tx, H//2 - 12), status_text, fill=GOLD, font=font)

    return frame


# ── Animation sequence ────────────────────────────────────────────────────────
frames = []
durations = []

def add(frame, ms=FPS_DELAY):
    frames.append(frame.convert('P', palette=Image.ADAPTIVE, colors=128))
    durations.append(ms)


# Scene 1 – Start: player has a hand, field is empty
hand_init = [c_ace_h, c_2_s, c_king_h, c_7_s, c_jack_d]
for _ in range(3):
    add(build_scene(
        field_slots=[(None,'ACE'),(None,'ACE'),(None,'ACE'),(None,'ACE')],
        hand_cards=hand_init,
        goal_top=c_3_d,
        goal_count=6,
        status_text='YOUR TURN'
    ), HOLD_DELAY)

# Scene 2 – Highlight Ace in hand
for _ in range(2):
    add(build_scene(
        field_slots=[(None,'ACE'),(None,'ACE'),(None,'ACE'),(None,'ACE')],
        hand_cards=hand_init,
        goal_top=c_3_d,
        goal_count=6,
        highlight_hand=0,
    ), FPS_DELAY)

# Scene 3 – Ace lands on field[0]
for _ in range(3):
    add(build_scene(
        field_slots=[(c_ace_h,'1'),(None,'ACE'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_2_s, c_king_h, c_7_s, c_jack_d],
        goal_top=c_3_d,
        goal_count=6,
        highlight_field=0,
        status_text='ACE PLAYED!'
    ), HOLD_DELAY)

# Scene 4 – Play 2 from hand to field[0]
for _ in range(2):
    add(build_scene(
        field_slots=[(c_ace_h,'1'),(None,'ACE'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_2_s, c_king_h, c_7_s, c_jack_d],
        goal_top=c_3_d,
        goal_count=6,
        highlight_hand=0,
    ), FPS_DELAY)

for _ in range(3):
    add(build_scene(
        field_slots=[(c_2_s,'2'),(None,'ACE'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_king_h, c_7_s, c_jack_d],
        goal_top=c_3_d,
        goal_count=6,
        highlight_field=0,
    ), HOLD_DELAY)

# Scene 5 – Play goal card (3) to field[0]
for _ in range(2):
    add(build_scene(
        field_slots=[(c_2_s,'2'),(None,'ACE'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_king_h, c_7_s, c_jack_d],
        goal_top=c_3_d,
        goal_count=6,
        status_text='GOAL CARD -> FIELD'
    ), HOLD_DELAY)

for _ in range(3):
    add(build_scene(
        field_slots=[(c_3_d,'3'),(None,'ACE'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_king_h, c_7_s, c_jack_d],
        goal_top=c_ace_d,
        goal_count=5,
        highlight_field=0,
        status_text='GOAL PILE: 5 LEFT'
    ), HOLD_DELAY)

# Scene 6 – Start 2nd field stack with Ace of Diamonds (new goal top)
for _ in range(2):
    add(build_scene(
        field_slots=[(c_3_d,'3'),(None,'ACE'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_king_h, c_7_s, c_jack_d],
        goal_top=c_ace_d,
        goal_count=5,
        status_text='ACE ON GOAL PILE!'
    ), HOLD_DELAY)

for _ in range(3):
    add(build_scene(
        field_slots=[(c_3_d,'3'),(c_ace_d,'1'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_king_h, c_7_s, c_jack_d],
        goal_top=c_6_c,
        goal_count=4,
        highlight_field=1,
    ), HOLD_DELAY)

# Scene 7 – King played as wild on field[0] (acts as 4)
for _ in range(2):
    add(build_scene(
        field_slots=[(c_3_d,'3'),(c_ace_d,'1'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_king_h, c_7_s, c_jack_d],
        goal_top=c_6_c,
        goal_count=4,
        highlight_hand=0,
        status_text='KING IS WILD!'
    ), HOLD_DELAY)

for _ in range(3):
    add(build_scene(
        field_slots=[(c_king_h,'4★'),(c_ace_d,'1'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_7_s, c_jack_d],
        goal_top=c_6_c,
        goal_count=4,
        highlight_field=0,
        status_text='KING AS 4'
    ), HOLD_DELAY)

# Scene 8 – Play 2 of hearts to field[1]
for _ in range(3):
    add(build_scene(
        field_slots=[(c_king_h,'4★'),(c_2_h,'2'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_7_s, c_jack_d, c_5_h],
        goal_top=c_6_c,
        goal_count=4,
        highlight_field=1,
    ), HOLD_DELAY)

# Scene 9 – Discard to end turn
for _ in range(2):
    add(build_scene(
        field_slots=[(c_king_h,'4★'),(c_2_h,'2'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_7_s, c_jack_d, c_5_h],
        goal_top=c_6_c,
        goal_count=4,
        highlight_hand=2,
        status_text='DISCARD TO END TURN'
    ), HOLD_DELAY)

for _ in range(3):
    add(build_scene(
        field_slots=[(c_king_h,'4★'),(c_2_h,'2'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_7_s, c_jack_d],
        goal_top=c_6_c,
        goal_count=4,
        discard_tops=[c_5_h, None, None, None],
        status_text="OPP'S TURN"
    ), HOLD_DELAY)

# Scene 10 – Loop back to player's turn with refreshed hand
for _ in range(4):
    add(build_scene(
        field_slots=[(c_king_h,'4★'),(c_2_h,'2'),(None,'ACE'),(None,'ACE')],
        hand_cards=[c_4_c, c_6_c, c_2_h, c_ace_h, c_3_d],
        goal_top=c_6_c,
        goal_count=4,
        discard_tops=[c_5_h, None, None, None],
        status_text='YOUR TURN',
        opponent_goal=5,
    ), HOLD_DELAY)


# ── Save ──────────────────────────────────────────────────────────────────────
os.makedirs(os.path.dirname(OUT) or '.', exist_ok=True)

frames[0].save(
    OUT,
    save_all=True,
    append_images=frames[1:],
    duration=durations,
    loop=0,
    optimize=False,
)

size_kb = os.path.getsize(OUT) // 1024
print(f'Saved {OUT}  ({len(frames)} frames, {size_kb} KB)')
