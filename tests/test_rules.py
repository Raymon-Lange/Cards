"""Server-side move validation (Board.isLegal / legalTargets) and the per-player JSON view."""
import json
import os
import sys
from os.path import abspath, dirname, join

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
sys.path.insert(0, abspath(join(dirname(__file__), '..')))

from Game import Board, Card


def started_board(turn=0):
    """A started board with known, empty piles so tests control every card."""
    board = Board(0)
    board.ready = True
    board.currentTurn = turn
    board.playerOne.goal = [Card('Clubs', 'Queen')]
    board.playerTwo.goal = [Card('Clubs', 'Queen')]
    return board


# ── isLegal ───────────────────────────────────────────────────────────────────

def test_ace_on_empty_pile_is_legal():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', 'Ace')]
    assert b.isLegal('move', 'Ace of Hearts', '0', 0)


def test_non_ace_on_empty_pile_is_illegal():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', '2')]
    assert not b.isLegal('move', '2 of Hearts', '0', 0)


def test_next_rank_is_legal_wrong_rank_is_not():
    b = started_board()
    b.field[1] = [Card('Spades', 'Ace'), Card('Spades', '2')]
    b.playerOne.hand = [Card('Hearts', '3'), Card('Hearts', '4')]
    assert b.isLegal('move', '3 of Hearts', '1', 0)
    assert not b.isLegal('move', '4 of Hearts', '1', 0)


def test_king_is_wild():
    b = started_board()
    b.field[2] = [Card('Spades', 'Ace')]
    b.playerOne.hand = [Card('Hearts', 'King')]
    assert b.isLegal('move', 'King of Hearts', '2', 0)
    assert b.isLegal('move', 'King of Hearts', '3', 0)  # empty pile too


def test_wrong_turn_is_illegal():
    b = started_board(turn=1)
    b.playerOne.hand = [Card('Hearts', 'Ace')]
    assert not b.isLegal('move', 'Ace of Hearts', '0', 0)
    assert not b.isLegal('discard', 'Ace of Hearts', '0', 0)


def test_not_started_or_finished_is_illegal():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', 'Ace')]
    b.ready = False
    assert not b.isLegal('move', 'Ace of Hearts', '0', 0)
    b.ready = True
    b.winner = 2
    assert not b.isLegal('move', 'Ace of Hearts', '0', 0)


def test_card_not_owned_is_illegal():
    b = started_board()
    b.playerTwo.hand = [Card('Hearts', 'Ace')]   # opponent's card
    assert not b.isLegal('move', 'Ace of Hearts', '0', 0)


def test_only_discard_top_is_playable():
    b = started_board()
    b.playerOne.discard[0] = [Card('Hearts', 'Ace'), Card('Hearts', '9')]
    assert not b.isLegal('move', 'Ace of Hearts', '0', 0)
    b.playerOne.discard[0] = [Card('Hearts', '9'), Card('Hearts', 'Ace')]
    assert b.isLegal('move', 'Ace of Hearts', '0', 0)


def test_discard_only_from_hand_and_valid_pile():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', '7')]
    b.playerOne.goal = [Card('Hearts', '8')]
    assert b.isLegal('discard', '7 of Hearts', '3', 0)
    assert not b.isLegal('discard', '8 of Hearts', '0', 0)   # goal card
    assert not b.isLegal('discard', '7 of Hearts', '4', 0)   # no pile 4
    assert not b.isLegal('discard', '7 of Hearts', 'x', 0)


def test_play_rejects_illegal_move_without_changing_state():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', '5')]
    assert b.play('move:5 of Hearts:0', 0) is False
    assert b.field[0] == []
    assert len(b.playerOne.hand) == 1


# ── duplicate ids (two decks) ─────────────────────────────────────────────────

def test_duplicate_id_moves_only_one_card():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', 'Ace'), Card('Clubs', '9')]
    b.playerOne.goal = [Card('Hearts', 'Ace'), Card('Clubs', '3')]
    assert b.play('move:Ace of Hearts:0', 0)
    assert len(b.field[0]) == 1
    # without a source the hand is used first (matches the old behaviour)
    assert len(b.playerOne.hand) == 1 and len(b.playerOne.goal) == 2


def test_explicit_source_picks_that_card():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', 'Ace'), Card('Clubs', '9')]
    b.playerOne.goal = [Card('Hearts', 'Ace'), Card('Clubs', '3')]
    assert b.play('move:Ace of Hearts:0:goal', 0)
    assert len(b.playerOne.goal) == 1 and len(b.playerOne.hand) == 2


def test_source_must_match():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', 'Ace')]
    assert not b.isLegal('move', 'Ace of Hearts', '0:goal', 0)
    assert not b.isLegal('move', 'Ace of Hearts', '0:discard1', 0)


# ── legalTargets ──────────────────────────────────────────────────────────────

def test_legal_targets_match_is_legal():
    b = started_board()
    b.field[0] = [Card('Spades', 'Ace')]
    b.playerOne.hand = [Card('Hearts', '2'), Card('Hearts', 'Ace'), Card('Hearts', 'King'), Card('Hearts', '9')]
    b.playerOne.goal = [Card('Diamonds', '2')]
    b.playerOne.discard[3] = [Card('Clubs', 'Ace')]
    targets = b.legalTargets(0)
    for (source, card_id), ts in targets.items():
        for i in range(4):
            assert (f"field:{i}" in ts) == b.isLegal('move', card_id, f"{i}:{source}", 0)
            if source == 'hand':
                assert f"discard:{i}" in ts
            else:
                assert f"discard:{i}" not in ts
    assert targets[('hand', '9 of Hearts')] == [f"discard:{i}" for i in range(4)]
    assert targets[('goal', '2 of Diamonds')] == ['field:0']


def test_legal_targets_empty_when_not_your_turn():
    b = started_board(turn=1)
    b.playerOne.hand = [Card('Hearts', 'Ace')]
    assert b.legalTargets(0) == {}


# ── to_view ───────────────────────────────────────────────────────────────────

def test_view_hides_opponent_hand_and_deck():
    b = Board(0)
    b.startGame()
    for pid in (0, 1):
        view = b.to_view(pid)
        text = json.dumps(view)  # must be JSON-serialisable
        opp = b.playerTwo if pid == 0 else b.playerOne
        assert 'hand' not in view['opponent']
        assert view['opponent']['handCount'] == len(opp.hand)
        assert view['deckCount'] == len(b.deck.cards)
        assert 'deck' not in view
        # opponent goal: only the top card is revealed
        assert view['opponent']['goalTop']['id'] == str(opp.goal[0])
        assert view['opponent']['goalCount'] == len(opp.goal)
        assert '"targets"' not in json.dumps(view['opponent'])


def test_view_marks_only_discard_tops_playable():
    b = started_board()
    b.playerOne.discard[0] = [Card('Hearts', '9'), Card('Hearts', 'Ace')]
    pile = b.to_view(0)['me']['discard'][0]
    assert 'targets' not in pile[0]
    assert pile[1]['source'] == 'discard0'
    assert 'field:0' in pile[1]['targets']


def test_view_winner_is_zero_based():
    b = started_board()
    b.winner = 2
    assert b.to_view(0)['winner'] == 1


def test_reset_starts_fresh_game_keeping_names():
    b = Board(0)
    b.startGame()
    b.names = ["Ann", "Bot"]
    b.winner = 1
    b.reset()
    assert b.ready and b.winner is None
    assert b.names == ["Ann", "Bot"]
    assert len(b.playerOne.goal) == 7 and len(b.playerTwo.goal) == 7
    assert len(b.deck.cards) + 14 + 5 == 104


def test_version_bumps_only_on_accepted_commands():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', 'Ace'), Card('Hearts', '5')]
    v0 = b.to_view(0)['version']
    assert b.play('move:5 of Hearts:0', 0) is False
    assert b.to_view(0)['version'] == v0
    assert b.play('move:Ace of Hearts:0', 0)
    assert b.to_view(0)['version'] == v0 + 1
    b.reset()
    assert b.version > v0 + 1   # never goes backwards, even across a rematch


def test_view_shows_field_king_as_the_rank_it_represents():
    b = started_board()
    b.field[0] = [Card('Spades', 'Ace'), Card('Hearts', 'King')]          # King on an Ace -> 2
    b.field[1] = [Card('Clubs', 'King')]                                   # King on empty -> Ace
    b.field[2] = [Card('Spades', str(r)) for r in ['Ace', '2', '3', '4', '5', '6']] + [Card('Diamonds', 'King')]
    field = b.to_view(0)['field']
    assert field[0][1]['playedAs'] == '2'
    assert field[1][0]['playedAs'] == 'Ace'
    assert field[2][6]['playedAs'] == '7'                                  # King on a 6 -> 7
    assert 'playedAs' not in field[0][0]


# ── running out of cards ──────────────────────────────────────────────────────

def test_discard_with_empty_deck_reshuffles_dump_instead_of_crashing():
    b = started_board()
    b.playerOne.hand = [Card('Hearts', '7')]
    b.deck.cards = []
    b.dump = [Card('Clubs', r) for r in ['Ace', '2', '3', '4', '5', '6', '7']]
    assert b.play('discard:7 of Hearts:0', 0)          # used to raise IndexError
    assert len(b.playerTwo.hand) == 5
    assert b.dump == [] and len(b.deck.cards) == 2


def test_empty_deck_and_dump_recycle_unfinished_field_piles():
    b = started_board()
    b.deck.cards = []
    b.dump = []
    b.field[0] = [Card('Spades', r) for r in ['Ace', '2', '3']]
    b.field[2] = [Card('Hearts', r) for r in ['Ace', '2', '3', '4']]
    b.dealPlayer(1)
    assert len(b.playerTwo.hand) == 5
    assert all(pile == [] for pile in b.field)
    assert len(b.deck.cards) == 2


def test_no_cards_anywhere_deals_what_exists():
    b = started_board()
    b.deck.cards = [Card('Clubs', '9')]
    b.dump = []
    b.dealPlayer(0)
    assert [str(c) for c in b.playerOne.hand] == ['9 of Clubs']
    assert b.drawCard() is None


def test_start_and_rename_bump_version():
    # Clients ignore snapshots that aren't newer; the waiting -> dealt change must be newer.
    b = Board(0)
    v = b.version
    b.startGame()
    assert b.version > v
    v = b.version
    b.setName(1, "Bob")
    assert b.version > v and b.names[1] == "Bob"
