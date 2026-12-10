import type { ChatMessage } from "./types";

/**
 * Chat drawer for online games: a toggle button with an unread count and a
 * side panel. Messages come from the game state; sending goes through `onSend`.
 */
export class Chat {
  readonly toggleButton: HTMLButtonElement;
  readonly panel: HTMLElement;
  private list: HTMLOListElement;
  private input: HTMLInputElement;
  private unreadBadge: HTMLSpanElement;
  private lastSeenId = 0;
  private lastRenderedId = -1;
  private messages: ChatMessage[] = [];
  private myId = 0;

  constructor(
    private onSend: (text: string) => void,
    private onIncoming: (message: ChatMessage) => void,
  ) {
    this.toggleButton = document.createElement("button");
    this.toggleButton.className = "chat-toggle";
    this.toggleButton.setAttribute("aria-expanded", "false");
    this.toggleButton.textContent = "Chat";
    this.unreadBadge = document.createElement("span");
    this.unreadBadge.className = "unread";
    this.toggleButton.append(this.unreadBadge);
    this.toggleButton.addEventListener("click", () => this.setOpen(this.panel.hidden));

    this.panel = document.createElement("aside");
    this.panel.className = "chat";
    this.panel.hidden = true;
    this.panel.innerHTML = `
      <header><h2>Chat</h2><button class="close" aria-label="Close chat">×</button></header>
      <ol class="messages" aria-live="polite"></ol>
      <form><input maxlength="200" placeholder="Say something…" aria-label="Message" autocomplete="off" />
      <button class="primary">Send</button></form>`;
    this.list = this.panel.querySelector("ol")!;
    this.input = this.panel.querySelector("input")!;
    this.panel.querySelector(".close")!.addEventListener("click", () => this.setOpen(false));
    this.panel.querySelector("form")!.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = this.input.value.trim();
      if (text) this.onSend(text);
      this.input.value = "";
    });
  }

  /** Start fresh for a new game. */
  reset(myId: number): void {
    this.myId = myId;
    this.messages = [];
    this.lastSeenId = 0;
    this.lastRenderedId = -1;
    this.list.replaceChildren();
    this.setOpen(false);
    this.updateBadge();
  }

  update(messages: ChatMessage[], myId: number): void {
    this.myId = myId;
    const newestId = messages.length ? messages[messages.length - 1].id : 0;
    if (newestId === this.lastRenderedId) return;
    const first = this.lastRenderedId < 0;
    const fresh = first ? [] : messages.filter((m) => m.id > this.lastRenderedId);
    if (first) this.lastSeenId = newestId; // history from before (re)joining isn't "new"
    this.messages = messages;
    this.lastRenderedId = newestId;
    this.render();
    if (!this.panel.hidden) this.lastSeenId = newestId;
    for (const m of fresh) if (m.player !== this.myId && this.panel.hidden) this.onIncoming(m);
    this.updateBadge();
  }

  private render(): void {
    this.list.replaceChildren(
      ...this.messages.map((m) => {
        const li = document.createElement("li");
        li.className = m.player === this.myId ? "mine" : "theirs";
        const who = document.createElement("b");
        who.textContent = m.name;
        li.append(who, document.createTextNode(m.text));
        return li;
      }),
    );
    this.list.scrollTop = this.list.scrollHeight;
  }

  private setOpen(open: boolean): void {
    this.panel.hidden = !open;
    this.toggleButton.setAttribute("aria-expanded", String(open));
    if (open) {
      this.lastSeenId = this.lastRenderedId;
      this.updateBadge();
      this.list.scrollTop = this.list.scrollHeight;
      this.input.focus();
    }
  }

  private updateBadge(): void {
    const unread = this.messages.filter((m) => m.id > this.lastSeenId && m.player !== this.myId).length;
    this.unreadBadge.textContent = unread ? String(unread) : "";
    this.unreadBadge.hidden = unread === 0;
  }
}
