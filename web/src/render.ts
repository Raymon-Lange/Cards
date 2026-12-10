import { CARD_BACK, cardImage, nextRank, shortName } from "./cards";
import type { CardView, OpponentStatus, View } from "./types";

/** Build a DOM element: h("div.pile.empty", {title: "x"}, child1, child2) */
function h(tag: string, attrs: Record<string, string> = {}, ...children: (Node | string | null)[]): HTMLElement {
  const [name, ...classes] = tag.split(".");
  const el = document.createElement(name);
  if (classes.length) el.className = classes.join(" ");
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  for (const child of children) if (child !== null) el.append(child);
  return el;
}

/** Stable key per playable card; the index tells duplicate ids in the hand apart. */
export function cardKey(card: CardView, index: number): string {
  return `${card.source}|${card.id}|${index}`;
}

function cardEl(card: CardView, index = 0): HTMLElement {
  if (card.playedAs) return wildKingEl(card);
  const img = h("img.card", { src: cardImage(card), alt: shortName(card), draggable: "false" });
  if (card.targets && card.targets.length > 0) {
    img.classList.add("playable");
    img.dataset.key = cardKey(card, index);
    img.tabIndex = 0;
  }
  return img;
}

/** A King on a field pile, drawn as the card it stands for (like the pygame client) plus a crown marker. */
function wildKingEl(card: CardView): HTMLElement {
  const shown = { rank: card.playedAs!, suit: card.suit };
  return h(
    "div.card.wild",
    { title: `King played as ${card.playedAs}` },
    h("img", { src: cardImage(shown), alt: `${shortName(shown)} (wild King)`, draggable: "false" }),
    h("span.crown", { "aria-hidden": "true" }, "♛"),
  );
}

function backEl(): HTMLElement {
  return h("img.card.back", { src: CARD_BACK, alt: "", draggable: "false" });
}

function badge(text: string, extra = ""): HTMLElement {
  return h(`span.badge${extra}`, {}, text);
}

/** A pile slot: top card (or empty outline), optional count badge and label. */
function pile(opts: {
  top: CardView | null;
  count: number;
  label: string;
  target?: string;
  pileId?: string;
}): HTMLElement {
  const slot = h("div.pile", opts.target ? { "data-target": opts.target } : {});
  if (opts.pileId) slot.dataset.pile = opts.pileId;
  slot.append(opts.top ? cardEl(opts.top) : h("div.card.empty"));
  if (opts.count > 1) slot.append(badge(String(opts.count)));
  slot.append(h("span.label", {}, opts.label));
  return slot;
}

function discardRow(piles: CardView[][], mine: boolean, prefix: string): HTMLElement {
  return h(
    "div.piles",
    {},
    ...piles.map((cards, i) =>
      pile({
        top: cards[cards.length - 1] ?? null,
        count: cards.length,
        label: `discard ${i + 1}`,
        target: mine ? `discard:${i}` : undefined,
        pileId: `${prefix}${i}`,
      }),
    ),
  );
}

export function statusText(view: View, opponent: OpponentStatus | null = null): string {
  const opp = view.names[1 - view.playerId];
  if (opponent === "left") return `${opp} left the game`;
  if (opponent === "reconnecting") return `${opp} is reconnecting…`;
  if (!view.ready) return "Waiting for an opponent…";
  if (view.winner !== null) return view.winner === view.playerId ? "You won!" : `${opp} won`;
  return view.currentTurn === view.playerId ? "Your turn" : `${opp}'s turn…`;
}

/**
 * Render the whole table for `view`. Cheap enough to redo on every update.
 * `previousTops` maps pile ids to the top card id last time, so newly placed
 * cards (yours or your opponent's) get a short "landed" animation.
 */
export function renderTable(
  view: View,
  previousTops: Map<string, string>,
  opponent: OpponentStatus | null = null,
): HTMLElement {
  const me = view.me;
  const opp = view.opponent;
  const myTurn = view.ready && view.winner === null && view.currentTurn === view.playerId;
  const oppName = view.names[1 - view.playerId];
  const myName = view.names[view.playerId];

  const table = h("div.table" + (myTurn ? ".my-turn" : ""));

  table.append(
    h(
      "header.hud",
      {},
      h("span.who.opp", {}, oppName, h("small", {}, ` · goal ${opp.goalCount}`)),
      h("span.status", { role: "status", "aria-live": "polite" }, statusText(view, opponent)),
      h("span.who.me", {}, myName, h("small", {}, ` · goal ${me.goalCount}`)),
    ),
  );

  // Opponent: goal | 4 discard piles | hand (backs only)
  const oppHand = h("div.opp-hand", { "aria-label": `${oppName} holds ${opp.handCount} cards` });
  for (let i = 0; i < opp.handCount; i++) oppHand.append(backEl());
  table.append(
    h(
      "section.row.opponent",
      {},
      pile({ top: opp.goalTop, count: opp.goalCount, label: "goal", pileId: "oppgoal" }),
      discardRow(opp.discard, false, "opp"),
      oppHand,
    ),
  );

  // Field: deck | 4 build piles
  const field = h("div.piles");
  view.field.forEach((cards, i) => {
    const need = nextRank(cards.length);
    field.append(
      pile({
        top: cards[cards.length - 1] ?? null,
        count: cards.length,
        label: need ? `next ${need === "Ace" ? "A" : need.length > 2 ? need[0] : need}` : "",
        target: `field:${i}`,
        pileId: `field${i}`,
      }),
    );
  });
  const deck = h("div.pile.deck", {}, view.deckCount > 0 ? backEl() : h("div.card.empty"), badge(String(view.deckCount)), h("span.label", {}, "deck"));
  table.append(h("section.row.field", {}, deck, field, h("div.spacer")));

  // You: goal | 4 discard piles
  table.append(
    h(
      "section.row.mine",
      {},
      pile({ top: me.goalTop, count: me.goalCount, label: "your goal", pileId: "mygoal" }),
      discardRow(me.discard, true, "mine"),
      h("div.spacer"),
    ),
  );

  // Your hand
  const hand = h("section.hand", { "aria-label": "your hand" });
  me.hand.forEach((card, i) => hand.append(cardEl(card, i)));
  table.append(hand);

  markLanded(table, view, previousTops);
  return table;
}

/** Give newly placed top cards a "landed" class and remember the current tops. */
function markLanded(table: HTMLElement, view: View, previousTops: Map<string, string>): void {
  const piles: [string, CardView[]][] = [
    ...view.field.map((p, i): [string, CardView[]] => [`field${i}`, p]),
    ...view.me.discard.map((p, i): [string, CardView[]] => [`mine${i}`, p]),
    ...view.opponent.discard.map((p, i): [string, CardView[]] => [`opp${i}`, p]),
  ];
  const fresh = previousTops.size === 0;
  for (const [key, cards] of piles) {
    // size + id: placing a duplicate id on the same pile still counts as new
    const top = cards.length ? `${cards.length}:${cards[cards.length - 1].id}` : "";
    if (!fresh && top && previousTops.get(key) !== top) {
      table.querySelector(`[data-pile="${key}"] .card`)?.classList.add("landed");
    }
    previousTops.set(key, top);
  }
}

/** Find the CardView behind a rendered playable card element. */
export function findCard(view: View, key: string): CardView | null {
  const all: CardView[] = [
    ...view.me.hand,
    ...(view.me.goalTop ? [view.me.goalTop] : []),
    ...view.me.discard.map((p) => p[p.length - 1]).filter(Boolean),
  ];
  const handIndex = (c: CardView) => (c.source === "hand" ? view.me.hand.indexOf(c) : 0);
  return all.find((c) => c.targets?.length && cardKey(c, handIndex(c)) === key) ?? null;
}
