import type { CardView } from "./types";

export const RANKS = ["Ace", "2", "3", "4", "5", "6", "7", "8", "9", "10", "Jack", "Queen", "King"];

/** Same file layout as the pygame client: assets/<Suit>/<Suit><Rank>.png */
export function cardImage(card: Pick<CardView, "rank" | "suit">): string {
  return `assets/${card.suit}/${card.suit}${card.rank}.png`;
}

export const CARD_BACK = "assets/backs/BackBlue.png";

/** Rank a field pile needs next. Kings are wild, so it depends on pile size, not the top card. */
export function nextRank(pileSize: number): string | null {
  return RANKS[pileSize] ?? null;
}

/** Short label for badges and screen readers: "K♥", "10♠". */
export function shortName(card: Pick<CardView, "rank" | "suit">): string {
  const rank = card.rank.length > 2 ? card.rank[0] : card.rank;
  const suit = { Hearts: "♥", Diamonds: "♦", Clubs: "♣", Spades: "♠" }[card.suit] ?? "";
  return rank + suit;
}

/** The text command the server expects for playing `card` onto `target` ("field:2" / "discard:0"). */
export function commandFor(card: CardView, target: string): string {
  const [kind, index] = target.split(":");
  return kind === "field" ? `move:${card.id}:${index}:${card.source}` : `discard:${card.id}:${index}`;
}
