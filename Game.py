import random
import pygame
import logging
from os.path import isfile, join

class Board:
    def __init__(self, id, goal_size=7):
        #Game State
        self.id = id
        self.goal_size = goal_size  # goal cards dealt to each player
        self.ready = False
        self.currentTurn = 0 # either zero or one 
        self.winner = None

        self.displayedCard = []

        self.activeCard = None

        #Game Objects
        self.playerOne = Player("One")
        self.playerTwo = Player("Two")
        self.deck = Deck(2)
        self.field = [[],[],[],[]]
        self.dump = []
        self.chat_messages = []
        self.names = ["Player 1", "Player 2"]
        # Bumped on every accepted change so clients can drop stale/duplicate
        # snapshots (several threads may broadcast the same or older state).
        self.version = 0

    def reset(self):
        """Start a fresh game on this board, keeping id, names, chat and version."""
        names, chat, version = self.names, self.chat_messages, self.version
        self.__init__(self.id, self.goal_size)
        self.names, self.chat_messages, self.version = names, chat, version + 1
        self.startGame()

    def setName(self, playerId, name):
        self.names[playerId] = name
        self.version += 1

    def connected(self):
        return self.ready
    
    def whoTurn(self):
        return self.currentTurn
    
    def play(self,data, playerId):
        """Apply a client command. Returns False if the command was rejected.

        Commands are "action:value:location". For move/discard the location is
        the pile index, optionally followed by ":<source>" where source is
        "hand", "goal" or "discard0".."discard3" (needed because two decks
        means two cards can share an id like "5 of Hearts").
        """
        playerId = int(playerId)

        action, value, location = data.split(':', 2)

        if action in ("move", "discard"):
            if not self.isLegal(action, value, location, playerId):
                logging.getLogger("Game").warning(
                    "Rejected illegal command %r from player %s", data, playerId)
                return False

        if action == "deal":
            self.dealPlayer(playerId)
        if action == "start":
            if not self.ready:
                self.startGame()
        if action == "discard":
            self.discard(value, location.split(':')[0], playerId)
            self._player(playerId).discards += 1
            self.currentTurn = (self.currentTurn + 1) % 2
            self.dealPlayer(self.currentTurn)
        if action == "move":
            pile, _, source = location.partition(':')
            self.move(value, pile, playerId, source or None)
            self._player(playerId).cards_to_field += 1
            self.checkField()
        if action == "chat":
            # ids let clients count unread messages even once old ones are dropped
            last_id = self.chat_messages[-1].get("id", 0) if self.chat_messages else 0
            self.chat_messages.append({"id": last_id + 1, "player": playerId, "name": value, "text": location})
            if len(self.chat_messages) > 100:
                self.chat_messages.pop(0)
        self.version += 1
        return True

    # ── Rules ────────────────────────────────────────────────────────────────

    def _player(self, playerId):
        return self.playerOne if playerId == 0 else self.playerTwo

    def _sources(self, playerId):
        """Yield (source, card) for every card the player may play onto the field."""
        player = self._player(playerId)
        for card in player.hand:
            yield "hand", card
        if player.goal:
            yield "goal", player.goal[0]
        for i, pile in enumerate(player.discard):
            if pile:
                yield f"discard{i}", pile[-1]

    def fieldAccepts(self, rank, pileIndex):
        """Empty pile takes an Ace; otherwise the next rank. Kings are wild."""
        if rank == "King":
            return True
        return self.deck.ranks.index(rank) == len(self.field[pileIndex])

    def isLegal(self, action, value, location, playerId):
        """Rank-based validation for move/discard, independent of screen layout."""
        if not self.ready or self.winner is not None or self.currentTurn != playerId:
            return False
        pile, _, source = str(location).partition(':')
        try:
            pile = int(pile)
        except ValueError:
            return False
        if not 0 <= pile <= 3:
            return False

        if action == "discard":
            return any(str(card) == value for card in self._player(playerId).hand)

        if action == "move":
            for src, card in self._sources(playerId):
                if str(card) == value and (not source or src == source):
                    return self.fieldAccepts(card.rank, pile)
            return False

        return False

    def legalTargets(self, playerId):
        """Map (source, cardId) -> list of targets like "field:2" / "discard:0"."""
        targets = {}
        if not self.ready or self.winner is not None or self.currentTurn != playerId:
            return targets
        for src, card in self._sources(playerId):
            t = [f"field:{i}" for i in range(4) if self.fieldAccepts(card.rank, i)]
            if src == "hand":
                t += [f"discard:{i}" for i in range(4)]
            targets[(src, str(card))] = t
        return targets

    def _field_card(self, d, card, position):
        """Kings are wild: on a field pile a King stands for the rank at its position."""
        if card.rank == "King":
            d["playedAs"] = self.deck.ranks[position]
        return d

    def to_view(self, playerId):
        """JSON-safe snapshot of what `playerId` is allowed to see."""
        me, opp = self._player(playerId), self._player(1 - playerId)
        targets = self.legalTargets(playerId)

        def c(card, source=None):
            d = {"id": str(card), "rank": card.rank, "suit": card.suit}
            if source is not None:
                d["source"] = source
                d["targets"] = targets.get((source, str(card)), [])
            return d

        return {
            "version": self.version,
            "playerId": playerId,
            "names": list(self.names),
            "ready": self.ready,
            "currentTurn": self.currentTurn,
            # Board.winner is 1-based ("Player 1"); expose the 0-based id too
            "winner": None if self.winner is None else self.winner - 1,
            "deckCount": len(self.deck.cards),
            "field": [[self._field_card(c(card), card, n) for n, card in enumerate(pile)]
                      for pile in self.field],
            "me": {
                "hand": [c(card, "hand") for card in me.hand],
                "goalTop": c(me.goal[0], "goal") if me.goal else None,
                "goalCount": len(me.goal),
                "discard": [
                    [c(card, f"discard{i}" if n == len(pile) - 1 else None)
                     for n, card in enumerate(pile)]
                    for i, pile in enumerate(me.discard)
                ],
            },
            "opponent": {
                "handCount": len(opp.hand),
                "goalTop": c(opp.goal[0]) if opp.goal else None,
                "goalCount": len(opp.goal),
                "discard": [[c(card) for card in pile] for pile in opp.discard],
            },
            "chat": list(self.chat_messages[-50:]),
        }

    def checkField(self):
        for pile in self.field:
            if len(pile) >= 12:
                while len(pile) != 0:
                    self.dump.append(pile.pop())

            if self.currentTurn == 0 and len(self.playerOne.hand) == 0:
                    self.dealPlayer(0)

            if self.currentTurn == 1 and len(self.playerTwo.hand) == 0:
                    self.dealPlayer(1)

        if len(self.deck.cards) < 10:
            random.shuffle(self.dump)
            self.deck.cards = self.deck.cards + self.dump
            self.dump.clear()
            logging.getLogger("Game").info("We have reshuffled")

        if len(self.playerOne.goal) == 0:
            self.winner = 1

        if len(self.playerTwo.goal) == 0:
            self.winner = 2
                
    def startGame(self):
        self.deck.shuffle()

        for i in range(self.goal_size):
            self.playerOne.goal.append(self.deck.deal())
            index = len(self.playerOne.goal) - 1
            self.playerOne.goal[index].rect.x = 25
            self.playerOne.goal[index].rect.y = 50

            self.playerTwo.goal.append(self.deck.deal())
            index = len(self.playerTwo.goal) - 1
            self.playerTwo.goal[index].rect.x = 25
            self.playerTwo.goal[index].rect.y = 470

        if self.deck.compare(self.playerOne.goal[0], self.playerTwo.goal[0]):
            self.currentTurn = 0
        else:
            self.currentTurn = 1

        self.dealPlayer(self.currentTurn)

        self.ready = True
        self.version += 1  # a dealt game must never look like the waiting snapshot

    def _refill_deck(self):
        """Refill an empty deck so dealing never pops from an empty list.

        First from completed piles (the dump). If there are none, every card
        is in hands, discard piles and unfinished field piles: then the
        unfinished field piles are shuffled back in (they restart from Ace),
        so the game can go on instead of crashing.
        """
        log = logging.getLogger("Game")
        if self.dump:
            cards, self.dump = self.dump, []
            log.info("Deck empty: reshuffled %d completed-pile cards", len(cards))
        else:
            cards = [card for pile in self.field for card in pile]
            for pile in self.field:
                pile.clear()
            if cards:
                log.info("Deck and dump empty: reshuffled %d cards from the field piles", len(cards))
        random.shuffle(cards)
        self.deck.cards = cards + self.deck.cards

    def drawCard(self):
        """Take the top card of the deck, refilling it first; None if no card exists anywhere."""
        if not self.deck.cards:
            self._refill_deck()
        return self.deck.deal() if self.deck.cards else None

    def dealPlayer(self, playerId):
        """Fill the player's hand up to five cards (fewer only if no cards are left to draw)."""
        if self.winner is not None:
            return
        player = self._player(playerId)
        hand_y = 50 if playerId == 0 else 470
        while len(player.hand) < 5:
            card = self.drawCard()
            if card is None:
                break
            player.hand.append(card)

        for num, card in enumerate(player.hand):
            card.rect.x = 140 + (81 * num)
            card.rect.y = hand_y

    def discard(self, value, location , playerId):
        if playerId == 0:
            discard_y = 155
            hand_y = 50
            hand = self.playerOne.hand
            discard_piles = self.playerOne.discard
        else:
            discard_y = 365
            hand_y = 470
            hand = self.playerTwo.hand
            discard_piles = self.playerTwo.discard

        for card in hand:
            if str(card) == value:
                discard_x = 80 + 91 * (int(location) + 1)
                card.move(discard_x, discard_y)
                discard_piles[int(location)].append(card)
                hand.remove(card)
                break

        for num, card in enumerate(hand):
            card.rect.x = 140 + (81 * num)
            card.rect.y = hand_y

    def move(self, value, location, playerId, source=None):
        """Move exactly one card with id `value` onto field pile `location`.

        Looks in hand, then goal top, then discard tops (or only in `source`
        when given). Stops after the first match: with two decks the same id
        can appear in several places.
        """
        player = self._player(playerId)
        pile = int(location)
        for src, card in list(self._sources(playerId)):
            if str(card) != value or (source and src != source):
                continue
            if src == "hand":
                player.hand.remove(card)
            elif src == "goal":
                player.goal.pop(0)
            else:
                player.discard[int(src[len("discard"):])].pop()
            card.move(50 + 91 * (pile + 1), 260)
            self.field[pile].append(card)
            return True
        return False

    def playCard(self, card):

        #STEP: than check the field
        fieldY = 260
        x = 50

        for num, field in enumerate(self.field):
            x += 20+71
            if len(field) == 0:
                if pygame.Rect(x,fieldY,71,94).colliderect(card.rect):
                    if card.rank == "King" or card.rank == "Ace":
                        return "move:"+ str(card)+":"+str(num)
            else:
                if field[0].rect.colliderect(card.rect):
                    cardCount = len(field)-1
                    if self.deck.ranks.index(card.rank) - cardCount == 1 or card.rank == "King":
                        return "move:"+ str(card)+":"+str(num)        

        #STEP: Check for first player
        if self.currentTurn == 0:
            #STEP: First check to see if we discarded a card
            #Check: we can only discard a card from our hand
            if card in  self.playerOne.hand:
                discardY = 155
                x = 80
                for num, discardPile in enumerate(self.playerOne.discard):
                    x += 20 + 71 
                    if len(discardPile) == 0:
                        if pygame.Rect(x,discardY, 71,94).colliderect(card.rect):
                            return "discard:"+ str(card)+":"+str(num)
                    else:
                        if discardPile[0].rect.colliderect(card.rect):
                            return "discard:"+ str(card)+":"+str(num)
                    
                        
        if self.currentTurn == 1:
            #STEP: First check to see if we discarded a card
            #Check: we can only discard a card from our hand
            if card in  self.playerTwo.hand:
                discardY = 365
                x = 80
                for num, discardPile in enumerate(self.playerTwo.discard):
                    x += 20 + 71 
                    if len(discardPile) == 0:
                        if pygame.Rect(x,discardY, 71,94).colliderect(card.rect):
                            return "discard:"+ str(card)+":"+str(num)
                    else:
                        if discardPile[0].rect.colliderect(card.rect):
                            return "discard:"+ str(card)+":"+str(num)
                    
        return None
    

    def __str__(self):
        return str(self.playerOne) + "\n " + str(self.playerTwo)
    
class Player:
    def __init__(self, name):
        self.name = name
        self.hand = []
        self.discard = [[],[],[],[]]
        self.goal = []
        # play stats, reported by Server.py (see stats_reporter.py)
        self.cards_to_field = 0
        self.discards = 0

    def __str__(self):
        playerInfo = "Player: {}\nCurrent Goal: {}\nCards left: {}\n".format(self.name, self.goal[0], len(self.goal))

        handInfo = "Hand: \n"
        for card in self.hand:
            handInfo += str(card) + "\n"

        return playerInfo + handInfo

class Deck:
    def __init__(self, decks =1):
        self.cards = []
        self.suits = ["Hearts", "Diamonds", "Clubs", "Spades"]
        self.ranks = ["Ace", "2", "3", "4", "5", "6", "7", "8", "9", "10", "Jack", "Queen", "King"]

        for deck in range(0,decks):
            for suit in self.suits:
                for rank in self.ranks:
                    self.cards.append(Card(suit, rank))

    def shuffle(self):
        random.shuffle(self.cards)

    def deal(self):
        return self.cards.pop()
    
    def compare(self, cardOne, cardTwo):
        if self.ranks.index(cardOne.rank) < self.ranks.index(cardTwo.rank):
            return True
        return False

class Card():
    '''
    A card size is 71 X 94
    '''
    def __init__(self, suit, rank):
        super().__init__()
        self.suit = suit
        self.rank = rank

        self.rect = pygame.Rect(0,0,71,94)
  
    def __str__(self):
        return f"{self.rank} of {self.suit}"
    
    def move(self, x, y):
        self.rect.x = x
        self.rect.y = y
    