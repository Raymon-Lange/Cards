import type { CardView, View } from "../../src/types";

export function card(rank: string, suit: string, extra: Partial<CardView> = {}): CardView {
  return { id: `${rank} of ${suit}`, rank, suit, ...extra };
}

/** A mid-game view from player 0's side, on their turn. Override parts as needed. */
export function sampleView(overrides: Partial<View> = {}): View {
  return {
    version: 10,
    playerId: 0,
    names: ["Ann", "Bot"],
    ready: true,
    currentTurn: 0,
    winner: null,
    deckCount: 70,
    field: [
      [card("Ace", "Spades"), card("King", "Hearts", { playedAs: "2" })],
      [],
      [card("Ace", "Clubs")],
      [],
    ],
    me: {
      hand: [
        card("3", "Hearts", { source: "hand", targets: ["field:0", "discard:0", "discard:1", "discard:2", "discard:3"] }),
        card("9", "Clubs", { source: "hand", targets: ["discard:0", "discard:1", "discard:2", "discard:3"] }),
        card("9", "Clubs", { source: "hand", targets: ["discard:0", "discard:1", "discard:2", "discard:3"] }),
      ],
      goalTop: card("Ace", "Hearts", { source: "goal", targets: ["field:1", "field:3"] }),
      goalCount: 7,
      discard: [[card("Jack", "Spades", { source: "discard0", targets: [] })], [], [], []],
    },
    opponent: {
      handCount: 4,
      goalTop: card("5", "Diamonds"),
      goalCount: 6,
      discard: [[], [card("8", "Hearts"), card("7", "Spades")], [], []],
    },
    chat: [],
    ...overrides,
  };
}
