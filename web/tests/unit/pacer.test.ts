import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Pacer } from "../../src/pacer";

describe("Pacer", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const make = () => {
    const shown: number[] = [];
    const pacer = new Pacer<number>((n) => shown.push(n), 450);
    return { shown, pacer };
  };

  it("shows normally spaced items at once", () => {
    const { shown, pacer } = make();
    pacer.push(1);
    vi.advanceTimersByTime(800);
    pacer.push(2);
    expect(shown).toEqual([1, 2]);
  });

  it("spreads a burst out so every item is shown", () => {
    const { shown, pacer } = make();
    pacer.push(1);
    pacer.push(2);
    pacer.push(3);
    expect(shown).toEqual([1]);
    vi.advanceTimersByTime(450);
    expect(shown).toEqual([1, 2]);
    vi.advanceTimersByTime(450);
    expect(shown).toEqual([1, 2, 3]);
  });

  it("shows an urgent item at once even right after another", () => {
    const { shown, pacer } = make();
    pacer.push(1);
    pacer.push(2, true);
    expect(shown).toEqual([1, 2]);
  });

  it("keeps an urgent item behind ones still waiting", () => {
    const { shown, pacer } = make();
    pacer.push(1);
    pacer.push(2);
    pacer.push(3, true);
    expect(shown).toEqual([1]);
    vi.advanceTimersByTime(900);
    expect(shown).toEqual([1, 2, 3]);
  });

  it("clear drops waiting items", () => {
    const { shown, pacer } = make();
    pacer.push(1);
    pacer.push(2);
    pacer.clear();
    vi.advanceTimersByTime(1000);
    expect(shown).toEqual([1]);
    pacer.push(3, true);
    expect(shown).toEqual([1, 3]);
  });
});
