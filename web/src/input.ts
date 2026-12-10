import { commandFor } from "./cards";
import { findCard } from "./render";
import type { CardView, View } from "./types";

const DRAG_THRESHOLD = 6; // px of movement before a press becomes a drag

interface Press {
  key: string;
  card: CardView;
  el: HTMLElement;
  startX: number;
  startY: number;
  offsetX: number;
  offsetY: number;
  pointerId: number;
  ghost: HTMLElement | null;
}

/**
 * Drag & drop and tap-tap for one container whose contents are re-rendered.
 * Legal targets come from the server (card.targets); nothing here knows the rules.
 *  - drag a playable card onto a highlighted pile, or
 *  - tap a playable card (it lifts and its targets glow), then tap a glowing pile.
 */
export class Input {
  private selectedKey: string | null = null;
  private press: Press | null = null;
  private enabled = true;

  constructor(
    private root: HTMLElement,
    private getView: () => View | null,
    private play: (command: string) => void,
  ) {
    root.addEventListener("pointerdown", (e) => this.onDown(e));
    window.addEventListener("pointermove", (e) => this.onMove(e));
    window.addEventListener("pointerup", (e) => this.onUp(e));
    window.addEventListener("pointercancel", () => this.cancelPress());
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") this.select(null);
      if ((e.key === "Enter" || e.key === " ") && document.activeElement instanceof HTMLElement) {
        const key = document.activeElement.dataset.key;
        if (key && this.root.contains(document.activeElement)) {
          e.preventDefault();
          this.select(this.selectedKey === key ? null : key);
        }
      }
    });
  }

  /** Block input while a command is in flight. */
  setEnabled(enabled: boolean): void {
    this.enabled = enabled;
    if (!enabled) this.cancelPress();
  }

  /** Call after every re-render: restores the selection if that card is still playable. */
  refresh(): void {
    this.cancelPress();
    const view = this.getView();
    if (this.selectedKey && (!view || !findCard(view, this.selectedKey))) this.selectedKey = null;
    this.highlight();
  }

  private select(key: string | null): void {
    this.selectedKey = key;
    this.highlight();
  }

  private selectedCard(): CardView | null {
    const view = this.getView();
    return view && this.selectedKey ? findCard(view, this.selectedKey) : null;
  }

  private highlight(): void {
    const card = this.selectedCard();
    this.root.querySelectorAll(".selected, .legal").forEach((el) => el.classList.remove("selected", "legal"));
    this.root.classList.toggle("choosing", card !== null);
    if (!card) return;
    this.root.querySelector(`[data-key="${CSS.escape(this.selectedKey!)}"]`)?.classList.add("selected");
    for (const target of card.targets ?? []) {
      this.root.querySelector(`[data-target="${target}"]`)?.classList.add("legal");
    }
  }

  private targetAt(x: number, y: number): string | null {
    const el = document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-target]");
    return el && this.root.contains(el) ? el.dataset.target ?? null : null;
  }

  private tryPlay(card: CardView, target: string | null): boolean {
    if (!target || !card.targets?.includes(target)) return false;
    this.selectedKey = null;
    this.highlight();
    this.play(commandFor(card, target));
    return true;
  }

  private onDown(e: PointerEvent): void {
    if (!this.enabled || e.button !== 0) return;
    const el = (e.target as HTMLElement).closest<HTMLElement>(".card.playable");
    const view = this.getView();
    const card = el && view ? findCard(view, el.dataset.key!) : null;
    if (el && card) {
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      this.press = {
        key: el.dataset.key!,
        card,
        el,
        startX: e.clientX,
        startY: e.clientY,
        offsetX: e.clientX - rect.left,
        offsetY: e.clientY - rect.top,
        pointerId: e.pointerId,
        ghost: null,
      };
      return;
    }
    // Tap on a pile (or anywhere else) while a card is selected
    const selected = this.selectedCard();
    if (selected && !this.tryPlay(selected, this.targetAt(e.clientX, e.clientY))) this.select(null);
  }

  private onMove(e: PointerEvent): void {
    const p = this.press;
    if (!p || e.pointerId !== p.pointerId) return;
    if (!p.ghost) {
      if (Math.hypot(e.clientX - p.startX, e.clientY - p.startY) < DRAG_THRESHOLD) return;
      // Start dragging: a floating copy follows the pointer, the original dims.
      const rect = p.el.getBoundingClientRect();
      const ghost = p.el.cloneNode(true) as HTMLElement;
      ghost.classList.add("ghost");
      ghost.removeAttribute("data-key");
      ghost.style.width = `${rect.width}px`;
      ghost.style.height = `${rect.height}px`;
      document.body.append(ghost);
      p.ghost = ghost;
      p.el.classList.add("lifted");
      this.select(p.key);
    }
    p.ghost.style.transform = `translate(${e.clientX - p.offsetX}px, ${e.clientY - p.offsetY}px) rotate(-3deg)`;
    const over = this.targetAt(e.clientX, e.clientY);
    this.root.querySelectorAll(".hover").forEach((el) => el.classList.remove("hover"));
    if (over && p.card.targets?.includes(over)) this.root.querySelector(`[data-target="${over}"]`)?.classList.add("hover");
  }

  private onUp(e: PointerEvent): void {
    const p = this.press;
    if (!p || e.pointerId !== p.pointerId) return;
    this.press = null;
    this.root.querySelectorAll(".hover").forEach((el) => el.classList.remove("hover"));

    if (p.ghost) {
      const ghost = p.ghost;
      if (this.tryPlay(p.card, this.targetAt(e.clientX, e.clientY))) {
        ghost.remove();
        return;
      }
      // Not a legal drop: fly back to where the card came from.
      const home = p.el.getBoundingClientRect();
      ghost.classList.add("returning");
      ghost.style.transform = `translate(${home.left}px, ${home.top}px)`;
      ghost.addEventListener("transitionend", () => {
        ghost.remove();
        p.el.classList.remove("lifted");
      }, { once: true });
      setTimeout(() => { ghost.remove(); p.el.classList.remove("lifted"); }, 400);
      this.select(null);
      return;
    }

    // A tap. If another card is selected and this card sits on one of its targets
    // (e.g. your own discard pile), play there; otherwise toggle this card.
    const selected = this.selectedCard();
    if (selected && this.selectedKey !== p.key && this.tryPlay(selected, this.targetAt(e.clientX, e.clientY))) return;
    this.select(this.selectedKey === p.key ? null : p.key);
  }

  private cancelPress(): void {
    if (this.press?.ghost) {
      this.press.ghost.remove();
      this.press.el.classList.remove("lifted");
    }
    this.press = null;
  }
}
