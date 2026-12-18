import "./style.css";
import { preloadCardImages } from "./cards";
import { Chat } from "./chat";
import { Input } from "./input";
import { GameConnection, savedSeat, wsUrl } from "./net";
import { Pacer } from "./pacer";
import { renderTable } from "./render";
import { Sounds } from "./sound";
import type { Mode, OpponentStatus, View } from "./types";

const app = document.getElementById("app")!;
const NAME_KEY = "sm.name";
const GOAL_KEY = "sm.goal";
// Bot game lengths: goal cards each, and roughly how long a game takes.
const LENGTHS: [number, string][] = [[7, "2–3 min"], [14, "4–6 min"], [21, "6–9 min"]];

// ── Game-screen state ────────────────────────────────────────────────────────
let view: View | null = null;
let mode: Mode = "bot";
let myId = 0;
let opponent: OpponentStatus | null = null; // latest opponent_status that still applies
let reconnecting = false; // we lost our connection and are getting the seat back
let expired = false; // the server no longer has our game
let gaveUp = false; // could not (re)connect at all
let rematchAsked = false;
let newDeal = false; // play the shuffle sound when the next dealt game arrives
const previousTops = new Map<string, string>();
const sounds = new Sounds();
const pacer = new Pacer<View>(showState);
let lastReceived: View | null = null; // newest snapshot from the server, maybe not drawn yet

const board = el("div", "board");
const overlay = el("div", "overlay");
const toast = el("div", "toast");
toast.setAttribute("role", "alert");

const input = new Input(board, () => view, (command) => {
  input.setEnabled(false); // until the server answers
  conn.send(command);
});

const chat = new Chat(
  (text) => conn.send(`chat:me:${text}`),
  (message) => showToast(`${message.name}: ${message.text}`),
);

const conn = new GameConnection({
  onJoined(playerId, joinedMode, resumed) {
    myId = playerId;
    mode = joinedMode;
    pacer.clear(); // the server sends a fresh snapshot next
    lastReceived = null;
    reconnecting = false;
    if (!resumed) {
      chat.reset(playerId);
      newDeal = true;
    }
    app.classList.toggle("online", mode === "pvp");
    draw();
  },
  onState(next) {
    // Space out the opponent's moves so each one is seen; show the rest at once.
    const prev = lastReceived;
    const opponentsTurn = !!prev && prev.ready && prev.winner === null && prev.currentTurn !== myId;
    lastReceived = next;
    pacer.push(next, !opponentsTurn);
  },
  onRejected(reason) {
    input.setEnabled(true);
    showToast(reason === "illegal move" ? "That move isn't allowed" : reason);
    draw(); // snap everything back to the last known state
  },
  onOpponent(status) {
    // "back" just clears a "reconnecting"; "left" is final
    if (opponent !== "left") opponent = status === "back" ? null : status;
    draw();
  },
  onReconnecting() {
    reconnecting = true;
    input.setEnabled(false);
    draw();
  },
  onExpired() {
    expired = true;
    reconnecting = false;
    draw();
  },
  onClosed() {
    gaveUp = true;
    reconnecting = false;
    draw();
  },
});

/** Draw one server snapshot (called by the pacer, in order). */
function showState(next: View): void {
  if (next.winner === null && view?.winner !== null && view) {
    // a rematch started
    rematchAsked = false;
    if (opponent === "wants_rematch") opponent = null;
    previousTops.clear();
    newDeal = true;
  }
  view = next;
  if (newDeal && next.ready) {
    newDeal = false;
    sounds.play("shuffle");
  }
  input.setEnabled(true);
  chat.update(next.chat, myId);
  draw();
}

// ── Screens ──────────────────────────────────────────────────────────────────

function showMenu(): void {
  conn.leave();
  pacer.clear();
  lastReceived = null;
  view = null;
  previousTops.clear();
  app.className = "menu-screen";

  app.innerHTML = `
    <main class="menu">
      <h1><img class="logo" src="assets/logo.png" alt="Spite &amp; Malice" /></h1>
      <label class="name">Your name
        <input id="name" maxlength="20" autocomplete="nickname" placeholder="Player" />
      </label>
      <label class="name volume">Sound volume
        <input id="volume" type="range" min="0" max="1" step="0.05" />
      </label>
      <div class="buttons">
        <button id="bot" class="primary">Play the bot</button>
        <button id="pvp">Play online</button>
      </div>
      <details class="rules">
        <summary>How to play</summary>
        <ul>
          <li>Be the first to empty your <b>goal pile</b> (the stack on the left of your row).</li>
          <li>The four <b>centre piles</b> build up from Ace to Queen, any suit. Kings are wild. A finished pile is cleared.</li>
          <li>You can play your hand, the top of your goal pile and the tops of your four discard piles.</li>
          <li>End your turn by putting a hand card on one of your <b>discard piles</b>. You draw back up to five at the start of your turn.</li>
          <li>Drag a card onto a pile, or tap the card and then tap a highlighted pile.</li>
        </ul>
      </details>
    </main>`;
  const nameInput = app.querySelector<HTMLInputElement>("#name")!;
  nameInput.value = localStorage.getItem(NAME_KEY) ?? "";
  const volume = app.querySelector<HTMLInputElement>("#volume")!;
  volume.value = String(sounds.volume);
  volume.addEventListener("change", () => {
    sounds.setVolume(Number(volume.value));
    sounds.setMuted(false);
    sounds.play("drop"); // a sample at the new volume
  });
  const start = (m: Mode, goalSize?: number) => {
    localStorage.setItem(NAME_KEY, nameInput.value.trim());
    showGame();
    conn.join(m, nameInput.value.trim(), goalSize);
  };
  app.querySelector("#bot")!.addEventListener("click", () => askLength((size) => start("bot", size)));
  app.querySelector("#pvp")!.addEventListener("click", () => start("pvp"));
}

/** Pop-up asking how many goal cards a bot game has. Calls `onPick` with the size. */
function askLength(onPick: (size: number) => void): void {
  const last = Number(localStorage.getItem(GOAL_KEY)) || 7;
  const popup = el("div", "overlay");
  popup.innerHTML = `
    <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="length-title">
      <h2 id="length-title">How long a game?</h2>
      <p>Cards in each goal pile.</p>
      <div class="buttons lengths">
        ${LENGTHS.map(([size, time]) =>
          `<button data-size="${size}"${size === last ? ' class="primary"' : ""}>${size} cards · ${time}</button>`,
        ).join("")}
        <button class="cancel">Cancel</button>
      </div>
    </div>`;
  const close = () => {
    popup.remove();
    document.removeEventListener("keydown", onKey);
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Escape") close();
  };
  popup.querySelectorAll<HTMLButtonElement>("[data-size]").forEach((b) =>
    b.addEventListener("click", () => {
      localStorage.setItem(GOAL_KEY, b.dataset.size!);
      close();
      onPick(Number(b.dataset.size));
    }));
  popup.querySelector(".cancel")!.addEventListener("click", close);
  popup.addEventListener("click", (e) => {
    if (e.target === popup) close(); // a click outside the box
  });
  document.addEventListener("keydown", onKey);
  app.append(popup);
  popup.querySelector<HTMLButtonElement>(".primary")?.focus();
}

function showGame(): void {
  pacer.clear();
  lastReceived = null;
  view = null;
  opponent = null;
  reconnecting = expired = gaveUp = rematchAsked = false;
  previousTops.clear();
  chat.reset(0);
  app.className = "game-screen";

  const leave = el("button", "leave");
  leave.textContent = "Menu";
  leave.addEventListener("click", showMenu);

  const mute = el("button", "mute") as HTMLButtonElement;
  const showMute = () => {
    mute.textContent = sounds.muted ? "🔇" : "🔊";
    mute.setAttribute("aria-label", sounds.muted ? "Unmute sounds" : "Mute sounds");
    mute.setAttribute("aria-pressed", String(sounds.muted));
  };
  showMute();
  mute.addEventListener("click", () => {
    sounds.setMuted(!sounds.muted);
    showMute();
  });

  board.replaceChildren();
  app.replaceChildren(board, leave, mute, chat.toggleButton, chat.panel, overlay, toast);
  draw();
}

// ── Drawing ──────────────────────────────────────────────────────────────────

function draw(): void {
  if (view) {
    const table = renderTable(view, previousTops, opponent);
    board.replaceChildren(table);
    input.refresh();
    if (table.querySelector(".landed")) sounds.play("drop");
  }
  drawOverlay();
}

function drawOverlay(): void {
  const oppName = view ? view.names[1 - view.playerId] : "Your opponent";
  const buttons: [string, () => void, boolean?][] = [];
  let title = "";
  let text = "";

  if (gaveUp) {
    title = "Disconnected";
    text = view ? "Lost the connection to the game server." : `Couldn't reach the game server at ${wsUrl()}. Is Server.py running?`;
  } else if (expired) {
    title = "Game over";
    text = "That game is no longer available.";
  } else if (reconnecting) {
    title = "Reconnecting…";
    text = "Your seat is kept for a minute.";
  } else if (!view) {
    title = "Connecting…";
  } else if (opponent === "left") {
    title = "Game over";
    text = `${oppName} left the game.`;
  } else if (!view.ready) {
    title = "Waiting for an opponent";
    text = "Send a friend this page and ask them to choose Play online.";
  } else if (view.winner !== null) {
    const won = view.winner === view.playerId;
    title = won ? "You won!" : `${oppName} won`;
    text = won ? "Your goal pile is empty." : "Better luck next time.";
    if (opponent === "wants_rematch") text += ` ${oppName} wants a rematch!`;
    if (rematchAsked) text = `Waiting for ${oppName} to accept the rematch…`;
    buttons.push([mode === "bot" ? "Play again" : "Rematch", requestRematch, rematchAsked]);
  }

  overlay.hidden = !title;
  if (!title) return;
  const box = el("div", "dialog");
  const h2 = el("h2");
  h2.textContent = title;
  box.append(h2);
  if (text) {
    const p = el("p");
    p.textContent = text;
    box.append(p);
  }
  if (title !== "Connecting…" && title !== "Reconnecting…") buttons.push(["Back to menu", showMenu]);
  if (buttons.length) {
    const row = el("div", "buttons");
    buttons.forEach(([label, onClick, disabled], i) => {
      const button = el("button", i === 0 && buttons.length > 1 ? "primary" : "") as HTMLButtonElement;
      button.textContent = label;
      button.disabled = !!disabled;
      button.addEventListener("click", onClick);
      row.append(button);
    });
    box.append(row);
  }
  overlay.replaceChildren(box);
}

function requestRematch(): void {
  rematchAsked = mode === "pvp"; // against the bot the new game starts right away
  conn.send("rematch::");
  draw();
}

let toastTimer = 0;
function showToast(message: string): void {
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("show"), 2200);
}

function el(tag: string, className = ""): HTMLElement {
  const node = document.createElement(tag);
  if (className) node.className = className;
  return node;
}

preloadCardImages();

// A refresh in the middle of a game puts you straight back in it.
const seat = savedSeat();
if (seat) {
  showGame();
  conn.resume(seat);
} else {
  showMenu();
}
