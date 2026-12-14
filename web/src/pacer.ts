/**
 * Shows queued items at least `gap` ms apart.
 *
 * The server sends one snapshot per bot move, ~0.8 s apart. A Wi-Fi stall can
 * hold several back and deliver them together; drawn straight away, only the
 * last would be seen. The pacer spreads such a burst out again. Items that
 * arrive normally spaced are shown at once, so it adds no delay then.
 */
export class Pacer<T> {
  private queue: T[] = [];
  private timer: ReturnType<typeof setTimeout> | null = null;
  private shownAt = -Infinity;

  constructor(
    private show: (item: T) => void,
    private gap = 450,
    private now: () => number = () => Date.now(),
  ) {}

  /** Queue `item`. `urgent` shows it right away if nothing is waiting (your own moves). */
  push(item: T, urgent = false): void {
    this.queue.push(item);
    if (this.timer === null) this.next(urgent);
  }

  /** Drop anything still waiting (new game, back to menu). */
  clear(): void {
    this.queue = [];
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }

  private next(urgent = false): void {
    this.timer = null;
    if (!this.queue.length) return;
    const wait = urgent ? 0 : this.shownAt + this.gap - this.now();
    if (wait > 0) {
      this.timer = setTimeout(() => this.next(), wait);
      return;
    }
    this.shownAt = this.now();
    this.show(this.queue.shift()!);
    if (this.queue.length) this.timer = setTimeout(() => this.next(), this.gap);
  }
}
