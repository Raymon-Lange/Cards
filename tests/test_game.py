import os
import sys
from os.path import abspath, dirname, join
import pytest

# Prevent pygame from trying to open a display
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')

sys.path.insert(0, abspath(join(dirname(__file__), '..')))

from Game import Board, Card, Deck


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_board():
    """Fresh Board with no game started and no cards dealt."""
    return Board(0)


def make_board_with_goals(p1_goal=None, p2_goal=None):
    """
    Board with preset goal piles.

    Board.move() unconditionally accesses goal[0] so every test that calls
    move() must use this helper (or set goal manually) to avoid IndexError.
    """
    board = Board(0)
    board.playerOne.goal = p1_goal if p1_goal is not None else [Card('Clubs', '5')]
    board.playerTwo.goal = p2_goal if p2_goal is not None else [Card('Clubs', '5')]
    return board


# ── Deck ──────────────────────────────────────────────────────────────────────

def test_two_deck_has_104_cards():
    assert len(Deck(2).cards) == 104


def test_deal_removes_one_card():
    d = Deck(1)
    d.deal()
    assert len(d.cards) == 51


def test_compare_lower_rank_returns_true():
    d = Deck(1)
    assert d.compare(Card('Hearts', 'Ace'), Card('Hearts', 'King')) is True


def test_compare_higher_rank_returns_false():
    d = Deck(1)
    assert d.compare(Card('Hearts', 'Queen'), Card('Hearts', '2')) is False


def test_compare_equal_rank_returns_false():
    d = Deck(1)
    assert d.compare(Card('Hearts', 'Ace'), Card('Spades', 'Ace')) is False


# ── startGame ─────────────────────────────────────────────────────────────────

def test_start_game_sets_ready():
    board = make_board()
    board.startGame()
    assert board.ready is True


def test_start_game_deals_seven_goal_cards_each():
    board = make_board()
    board.startGame()
    assert len(board.playerOne.goal) == 7
    assert len(board.playerTwo.goal) == 7


def test_goal_size_sets_goal_cards_and_survives_reset():
    board = Board(0, goal_size=21)
    board.startGame()
    assert len(board.playerOne.goal) == 21 and len(board.playerTwo.goal) == 21
    board.reset()
    assert board.goal_size == 21 and len(board.playerOne.goal) == 21


def test_start_game_deals_hand_to_first_player_only():
    board = make_board()
    board.startGame()
    first = board.currentTurn
    hand_first  = board.playerOne.hand if first == 0 else board.playerTwo.hand
    hand_second = board.playerTwo.hand if first == 0 else board.playerOne.hand
    assert len(hand_first)  == 5
    assert len(hand_second) == 0


def test_start_game_reduces_deck_by_nineteen():
    # 104 cards - 7 (p1 goal) - 7 (p2 goal) - 5 (first player hand) = 85
    board = make_board()
    board.startGame()
    assert len(board.deck.cards) == 85


# ── dealPlayer ────────────────────────────────────────────────────────────────

def test_deal_player_zero_fills_hand_to_five():
    board = make_board()
    board.dealPlayer(0)
    assert len(board.playerOne.hand) == 5


def test_deal_player_one_fills_hand_to_five():
    board = make_board()
    board.dealPlayer(1)
    assert len(board.playerTwo.hand) == 5


def test_deal_skipped_when_winner_already_set():
    board = make_board()
    board.winner = 1
    board.dealPlayer(0)
    assert len(board.playerOne.hand) == 0


def test_deal_tops_up_partial_hand():
    board = make_board()
    board.playerOne.hand.append(Card('Hearts', 'Ace'))
    board.dealPlayer(0)
    assert len(board.playerOne.hand) == 5


# ── Board.move ────────────────────────────────────────────────────────────────

def test_move_hand_ace_to_empty_field_pile():
    board = make_board_with_goals()
    ace = Card('Hearts', 'Ace')
    board.playerOne.hand.append(ace)
    board.move('Ace of Hearts', '0', 0)
    assert ace in board.field[0]
    assert ace not in board.playerOne.hand


def test_move_places_card_in_correct_pile_index():
    board = make_board_with_goals()
    king = Card('Spades', 'King')
    board.playerOne.hand.append(king)
    board.move('King of Spades', '2', 0)
    assert king in board.field[2]
    assert board.field[0] == [] and board.field[1] == []


def test_move_unmatched_card_leaves_field_empty():
    # Goal must not be '5 of Clubs', otherwise move() would match it via goal[0].
    board = make_board_with_goals(p1_goal=[Card('Hearts', 'Queen')])
    board.playerOne.hand.append(Card('Hearts', '5'))
    board.move('5 of Clubs', '0', 0)  # wrong suit — no match in hand, goal, or discard
    assert board.field[0] == []


def test_move_goal_top_card_to_field():
    board = make_board()
    goal_ace = Card('Hearts', 'Ace')
    board.playerOne.goal = [goal_ace, Card('Hearts', '2')]
    board.move('Ace of Hearts', '0', 0)
    assert goal_ace in board.field[0]
    assert goal_ace not in board.playerOne.goal
    assert len(board.playerOne.goal) == 1  # second card remains


def test_move_discard_top_card_to_field():
    board = make_board_with_goals()
    beneath = Card('Hearts', '3')
    ace = Card('Diamonds', 'Ace')
    board.playerOne.discard[1].append(beneath)
    board.playerOne.discard[1].append(ace)
    board.move('Ace of Diamonds', '0', 0)
    assert ace in board.field[0]
    assert ace not in board.playerOne.discard[1]
    assert beneath in board.playerOne.discard[1]  # card beneath stays


def test_move_sequential_card_onto_non_empty_pile():
    board = make_board_with_goals()
    board.field[0].append(Card('Hearts', 'Ace'))
    two = Card('Clubs', '2')
    board.playerOne.hand.append(two)
    board.move('2 of Clubs', '0', 0)
    assert two in board.field[0]
    assert len(board.field[0]) == 2


def test_move_king_wildcard_onto_non_empty_pile():
    board = make_board_with_goals()
    board.field[0].append(Card('Hearts', 'Ace'))
    king = Card('Spades', 'King')
    board.playerOne.hand.append(king)
    board.move('King of Spades', '0', 0)
    assert king in board.field[0]


def test_move_player_two_hand_card_to_field():
    board = make_board_with_goals()
    ace = Card('Clubs', 'Ace')
    board.playerTwo.hand.append(ace)
    board.move('Ace of Clubs', '0', 1)
    assert ace in board.field[0]
    assert ace not in board.playerTwo.hand


def test_move_player_two_goal_card_to_field():
    board = make_board()
    goal_ace = Card('Spades', 'Ace')
    board.playerTwo.goal = [goal_ace]
    board.move('Ace of Spades', '0', 1)
    assert goal_ace in board.field[0]
    assert board.playerTwo.goal == []


def test_move_player_two_discard_top_card_to_field():
    board = make_board_with_goals()
    ace = Card('Hearts', 'Ace')
    board.playerTwo.discard[0].append(Card('Clubs', '4'))
    board.playerTwo.discard[0].append(ace)
    board.move('Ace of Hearts', '0', 1)
    assert ace in board.field[0]
    assert ace not in board.playerTwo.discard[0]


# ── Board.discard ─────────────────────────────────────────────────────────────

def test_discard_moves_card_from_hand_to_pile():
    board = make_board()
    card = Card('Hearts', '7')
    board.playerOne.hand.append(card)
    board.discard('7 of Hearts', '0', 0)
    assert card in board.playerOne.discard[0]
    assert card not in board.playerOne.hand


def test_discard_places_card_in_correct_pile_index():
    board = make_board()
    card = Card('Clubs', 'Jack')
    board.playerOne.hand.append(card)
    board.discard('Jack of Clubs', '3', 0)
    assert card in board.playerOne.discard[3]
    assert board.playerOne.discard[0] == []


def test_discard_unmatched_card_changes_nothing():
    board = make_board()
    board.playerOne.hand.append(Card('Hearts', '7'))
    board.discard('7 of Clubs', '0', 0)  # wrong suit
    assert board.playerOne.discard[0] == []
    assert len(board.playerOne.hand) == 1


def test_discard_player_two():
    board = make_board()
    card = Card('Diamonds', '9')
    board.playerTwo.hand.append(card)
    board.discard('9 of Diamonds', '2', 1)
    assert card in board.playerTwo.discard[2]
    assert card not in board.playerTwo.hand


# ── Board.checkField ──────────────────────────────────────────────────────────

def test_check_field_clears_full_pile_to_dump():
    board = make_board()
    board.playerOne.goal = [Card('Hearts', 'Ace')]
    board.playerTwo.goal = [Card('Hearts', 'Ace')]
    # Pre-fill hand so checkField doesn't call dealPlayer during the pile loop
    board.playerOne.hand = [Card('Clubs', str(i)) for i in range(5)]
    for rank in board.deck.ranks[:12]:
        board.field[0].append(Card('Hearts', rank))
    board.checkField()
    assert board.field[0] == []
    assert len(board.dump) == 12


def test_check_field_winner_when_player_one_goal_empty():
    board = make_board()
    board.playerOne.goal = []
    board.playerTwo.goal = [Card('Hearts', 'Ace')]
    board.checkField()
    assert board.winner == 1


def test_check_field_winner_when_player_two_goal_empty():
    board = make_board()
    board.playerOne.goal = [Card('Hearts', 'Ace')]
    board.playerTwo.goal = []
    board.checkField()
    assert board.winner == 2


def test_check_field_reshuffles_dump_into_deck_when_low():
    board = make_board()
    board.playerOne.goal = [Card('Hearts', 'Ace')]
    board.playerTwo.goal = [Card('Hearts', 'Ace')]
    # Pre-fill both hands so dealPlayer is not triggered
    board.playerOne.hand = [Card('Clubs', str(i)) for i in range(5)]
    board.playerTwo.hand = [Card('Diamonds', str(i)) for i in range(5)]
    # Use a fixed list of 20 Card objects rather than slicing deck.ranks (which
    # only has 13 elements), so the expected arithmetic is deterministic.
    dump_cards = [Card('Spades', 'Ace') for _ in range(20)]
    board.dump = dump_cards[:]
    board.deck.cards = board.deck.cards[:5]
    board.checkField()
    assert board.dump == []
    assert len(board.deck.cards) == 25  # 5 original + 20 from dump


# ── Board.play (integration) ──────────────────────────────────────────────────

def test_play_start_sets_ready():
    board = make_board()
    board.play('start::', 0)
    assert board.ready is True


def test_play_discard_flips_current_turn():
    board = make_board()
    board.ready = True  # play() only accepts moves in a started game
    board.currentTurn = 0
    board.playerOne.hand.append(Card('Hearts', '5'))
    board.play('discard:5 of Hearts:0', 0)
    assert board.currentTurn == 1


def test_play_discard_deals_to_next_player():
    board = make_board()
    board.ready = True  # play() only accepts moves in a started game
    board.currentTurn = 0
    board.playerOne.hand.append(Card('Hearts', '5'))
    board.play('discard:5 of Hearts:0', 0)
    assert len(board.playerTwo.hand) == 5


def test_play_move_triggers_check_field_winner_detection():
    board = make_board()
    board.ready = True  # play() only accepts moves in a started game
    board.playerOne.goal = [Card('Clubs', '5')]
    board.playerTwo.goal = []                      # checkField will detect winner=2
    board.playerOne.hand.append(Card('Hearts', 'Ace'))
    board.play('move:Ace of Hearts:0', 0)
    assert board.winner == 2
