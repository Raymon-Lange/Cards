import { describe, expect, it } from "vitest";
import { allCardImages, CARD_BACK, cardImage, commandFor, nextRank, shortName } from "../../src/cards";
import { card } from "./fixtures";

describe("cardImage", () => {
  it("uses the pygame asset layout", () => {
    expect(cardImage({ rank: "Queen", suit: "Hearts" })).toBe("assets/Hearts/HeartsQueen.png");
    expect(cardImage({ rank: "10", suit: "Spades" })).toBe("assets/Spades/Spades10.png");
  });
});

describe("allCardImages", () => {
  it("lists all 52 faces and the back once each", () => {
    const urls = allCardImages();
    expect(urls).toHaveLength(53);
    expect(new Set(urls).size).toBe(53);
    expect(urls).toContain("assets/Clubs/ClubsAce.png");
    expect(urls).toContain(CARD_BACK);
  });
});

describe("nextRank", () => {
  it("is the rank at the pile's size, since Kings are wild", () => {
    expect(nextRank(0)).toBe("Ace");
    expect(nextRank(6)).toBe("7");
    expect(nextRank(11)).toBe("Queen");
  });
});

describe("shortName", () => {
  it("abbreviates face cards and adds the suit symbol", () => {
    expect(shortName({ rank: "King", suit: "Hearts" })).toBe("K♥");
    expect(shortName({ rank: "10", suit: "Clubs" })).toBe("10♣");
    expect(shortName({ rank: "Ace", suit: "Spades" })).toBe("A♠");
  });
});

describe("commandFor", () => {
  it("sends field moves with their source pile", () => {
    expect(commandFor(card("5", "Hearts", { source: "goal" }), "field:2")).toBe("move:5 of Hearts:2:goal");
    expect(commandFor(card("5", "Hearts", { source: "discard3" }), "field:0")).toBe("move:5 of Hearts:0:discard3");
  });

  it("sends discards without a source", () => {
    expect(commandFor(card("9", "Clubs", { source: "hand" }), "discard:1")).toBe("discard:9 of Clubs:1");
  });
});
