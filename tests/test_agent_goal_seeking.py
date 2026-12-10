"""The goal-seeking policy: plays toward its goal card, saves Kings, denies the opponent."""
import os
import random
import sys
from os.path import abspath, dirname, join

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
sys.path.insert(0, abspath(join(dirname(__file__), '..')))
sys.path.insert(0, abspath(join(dirname(__file__), '..', 'scripts')))

from Agent import Agent
from Game import Board, Card


class Stub:
    def getId(self):
        return '0'


def setup(goal, hand, opp_goal=('Clubs', 'Queen'), field=None, discard=None):
    board = Board(0)
    board.ready = True
    board.currentTurn = 0
    board.playerOne.goal = [Card(*goal), Card('Spades', '9')]
    board.playerOne.hand = [Card(*c) for c in hand]
    board.playerTwo.goal = [Card(*opp_goal)]
    for i, pile in enumerate(field or []):
        board.field[i] = [Card('Spades', r) for r in pile]
    for i, pile in enumerate(discard or []):
        board.playerOne.discard[i] = [Card('Diamonds', r) for r in pile]
    agent = Agent(policy='goal-seeking', network=Stub())
    return agent, board


def pick(agent, board):
    return agent.pick_move(agent.find_moves(board), board)


def test_plays_goal_card_when_possible():
    agent, board = setup(goal=('Hearts', 'Ace'), hand=[('Clubs', 'Ace'), ('Clubs', '7')])
    assert pick(agent, board)[3] == 'goal'


def test_builds_the_pile_that_leads_to_the_goal():
    # goal 5; pile 0 needs a 4, which we hold. An Ace could also start a new pile.
    agent, board = setup(goal=('Hearts', '5'), hand=[('Clubs', '4'), ('Clubs', 'Ace'), ('Clubs', 'Jack')],
                         field=[['Ace', '2', '3']])
    for _ in range(20):  # greedy would pick between these at random
        action, card, pile, source = pick(agent, board)
        assert (action, card, pile, source) == ('move', '4 of Clubs', '0', 'hand')


def test_uses_a_king_to_fill_a_gap_in_the_chain():
    # goal 5; pile needs 3 then 4. We hold a 4 and a King: King as the 3 first.
    agent, board = setup(goal=('Hearts', '5'), hand=[('Clubs', 'King'), ('Clubs', '4'), ('Clubs', 'Jack')],
                         field=[['Ace', '2']])
    action, card, pile, _ = pick(agent, board)
    assert (action, card, pile) == ('move', 'King of Clubs', '0')


def test_prefers_real_card_over_king_in_chain():
    agent, board = setup(goal=('Hearts', '4'), hand=[('Clubs', 'King'), ('Clubs', '3')],
                         field=[['Ace', '2']])
    assert pick(agent, board)[1] == '3 of Clubs'


def test_saves_kings_when_the_goal_is_out_of_reach():
    # goal 9 with empty field: no chain possible. Greedy would throw the King away.
    agent, board = setup(goal=('Hearts', '9'), hand=[('Clubs', 'King'), ('Clubs', '5'), ('Clubs', '6')])
    action, card, _, _ = pick(agent, board)
    assert action == 'discard' and card != 'King of Clubs'


def test_does_not_set_up_the_opponents_goal():
    # Playing the 2 would leave pile 0 needing a 3: exactly the opponent's goal card.
    agent, board = setup(goal=('Hearts', 'Queen'), hand=[('Clubs', '2'), ('Clubs', '9')],
                         opp_goal=('Spades', '3'), field=[['Ace']])
    assert pick(agent, board)[0] == 'discard'


def test_discard_stacks_on_same_rank():
    agent, board = setup(goal=('Hearts', 'Queen'), hand=[('Clubs', '7'), ('Clubs', '2')],
                         discard=[['7'], ['Queen'], ['Queen'], ['Queen']])
    assert pick(agent, board) == ('discard', '7 of Clubs', '0', 'hand')


def test_full_games_only_make_legal_moves():
    from compare_policies import play_game
    random.seed(7)
    for i in range(40):
        # raises RuntimeError on any illegal move
        assert play_game('goal-seeking', 'greedy', a_is_player0=(i % 2 == 0)) in ('a', 'b', 'draw')
