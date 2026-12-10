import { describe, expect, it } from "vitest";
import { cardKey, findCard, renderTable, statusText } from "../../src/render";
import { card, sampleView } from "./fixtures";

const render = (view = sampleView(), tops = new Map<string, string>()) => renderTable(view, tops);

describe("renderTable", () => {
  it("shows the opponent's hand only as card backs", () => {
    const table = render();
    const backs = table.querySelectorAll(".opp-hand img");
    expect(backs).toHaveLength(4);
    backs.forEach((img) => expect(img.getAttribute("src")).toBe("assets/backs/BackBlue.png"));
  });

  it("marks only cards with legal targets as playable", () => {
    const table = render();
    const playable = [...table.querySelectorAll<HTMLElement>(".card.playable")].map((el) => el.getAttribute("alt"));
    // goal Ace + three hand cards; the Jack on the discard pile has no targets
    expect(playable.sort()).toEqual(["3♥", "9♣", "9♣", "A♥"].sort());
  });

  it("gives duplicate hand cards different keys", () => {
    const keys = [...render().querySelectorAll<HTMLElement>(".hand .card")].map((el) => el.dataset.key);
    expect(new Set(keys).size).toBe(3);
  });

  it("labels each field pile with the rank it needs next", () => {
    const labels = [...render().querySelectorAll(".row.field .piles .label")].map((el) => el.textContent);
    expect(labels).toEqual(["next 3", "next A", "next 2", "next A"]);
  });

  it("draws a field King as the rank it stands for, with a crown", () => {
    const wild = render().querySelector('[data-pile="field0"] .card.wild')!;
    expect(wild).not.toBeNull();
    expect(wild.querySelector("img")!.getAttribute("src")).toBe("assets/Hearts/Hearts2.png");
    expect(wild.querySelector(".crown")).not.toBeNull();
  });

  it("only makes your own discard piles drop targets", () => {
    const table = render();
    expect(table.querySelectorAll('.row.mine [data-target^="discard:"]')).toHaveLength(4);
    expect(table.querySelectorAll(".row.opponent [data-target]")).toHaveLength(0);
    expect(table.querySelectorAll('.row.field [data-target^="field:"]')).toHaveLength(4);
  });

  it("highlights the turn and animates newly placed cards", () => {
    const tops = new Map<string, string>();
    const first = render(sampleView(), tops);
    expect(first.classList.contains("my-turn")).toBe(true);
    expect(first.querySelector(".landed")).toBeNull(); // first render: nothing is "new"

    const next = sampleView({ version: 11 });
    next.field[1] = [card("Ace", "Hearts")];
    const second = render(next, tops);
    expect(second.querySelectorAll(".landed")).toHaveLength(1);
    expect(second.querySelector('[data-pile="field1"] .landed')).not.toBeNull();
  });
});

describe("findCard", () => {
  it("maps a rendered key back to its card, including duplicates", () => {
    const view = sampleView();
    const second = view.me.hand[2];
    expect(findCard(view, cardKey(second, 2))).toBe(second);
    expect(findCard(view, cardKey(view.me.goalTop!, 0))?.source).toBe("goal");
    expect(findCard(view, "hand|nope|0")).toBeNull();
  });
});

describe("statusText", () => {
  it("covers every phase of a game", () => {
    expect(statusText(sampleView())).toBe("Your turn");
    expect(statusText(sampleView({ currentTurn: 1 }))).toBe("Bot's turn…");
    expect(statusText(sampleView({ ready: false }))).toBe("Waiting for an opponent…");
    expect(statusText(sampleView({ winner: 0 }))).toBe("You won!");
    expect(statusText(sampleView({ winner: 1 }))).toBe("Bot won");
    expect(statusText(sampleView(), "reconnecting")).toBe("Bot is reconnecting…");
    expect(statusText(sampleView(), "left")).toBe("Bot left the game");
  });
});
