import type { Mode, OpponentStatus, ServerMessage, View } from "./types";

/**
 * Where the game server's WebSocket lives.
 *  - default: same host as the page, port 5551 (home-network setup)
 *  - VITE_WS_URL at build time, or ?ws=... in the page URL, overrides it.
 *    A value starting with "/" means "same origin, this path" (e.g. "/ws"
 *    behind a reverse proxy), and picks wss:// automatically on https pages.
 */
export function wsUrl(loc: Location = location): string {
  const override = new URLSearchParams(loc.search).get("ws") ?? import.meta.env.VITE_WS_URL;
  const proto = loc.protocol === "https:" ? "wss:" : "ws:";
  if (override) return override.startsWith("/") ? `${proto}//${loc.host}${override}` : override;
  return `${proto}//${loc.hostname}:5551`;
}

/** Anonymous id for play stats: random, kept in this browser only (doc/STATS_PLAN.md). */
const DEVICE_KEY = "sm.device";
export function deviceId(): string {
  let id = localStorage.getItem(DEVICE_KEY);
  if (!id) {
    // randomUUID needs a secure context; plain-http LAN pages fall back to getRandomValues
    id =
      typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
    localStorage.setItem(DEVICE_KEY, id);
  }
  return id;
}

/** Adds the device id and timezone offset the server reports play stats with. */
export function withStats(url: string, now: Date = new Date()): string {
  try {
    const u = new URL(url);
    u.searchParams.set("d", deviceId());
    u.searchParams.set("tz", String(-now.getTimezoneOffset()));
    return u.toString();
  } catch {
    return url; // storage blocked: play without stats
  }
}

/** The seat token survives a page refresh (sessionStorage is per tab). */
const SEAT_KEY = "sm.seat";
export const savedSeat = (): string | null => sessionStorage.getItem(SEAT_KEY);
const saveSeat = (token: string | null) =>
  token ? sessionStorage.setItem(SEAT_KEY, token) : sessionStorage.removeItem(SEAT_KEY);

/** Retry delays after an unexpected disconnect; together they outlast the server's 60 s grace. */
const RETRY_DELAYS_MS = [300, 1000, 2000, 3000, 5000, 5000, 8000, 10000, 10000, 10000, 10000];

export interface Handlers {
  onJoined(playerId: number, mode: Mode, resumed: boolean): void;
  onState(view: View): void;
  onRejected(reason: string): void;
  onOpponent(status: OpponentStatus): void;
  /** We lost the connection and are trying to get our seat back. */
  onReconnecting(): void;
  /** The server no longer has our game (seat expired or game ended). */
  onExpired(): void;
  /** Could not connect, or gave up reconnecting. */
  onClosed(): void;
}

export class GameConnection {
  private ws: WebSocket | null = null;
  private version = -1;
  private token: string | null = null;
  private retry = 0;
  private retryTimer = 0;
  private active = false; // false once we leave on purpose

  constructor(private handlers: Handlers) {}

  /** Start a new game. `goalSize` (7, 14 or 21) sets a bot game's length. */
  join(mode: Mode, name: string, goalSize?: number): void {
    this.reset();
    this.active = true;
    const size = mode === "bot" && goalSize ? `:${goalSize}` : "";
    this.open(`join:${mode}:${name.replace(/:/g, "")}${size}`);
  }

  /** Get back into the game this tab was playing (e.g. after a refresh). */
  resume(token: string): void {
    this.reset();
    this.active = true;
    this.token = token;
    this.open(`resume:${token}`);
  }

  send(command: string): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(command);
  }

  /** Quit the game for good: the opponent is told right away, no grace period. */
  leave(): void {
    this.send("leave::");
    this.reset();
  }

  private reset(): void {
    this.active = false;
    clearTimeout(this.retryTimer);
    const ws = this.ws;
    this.ws = null;
    ws?.close();
    this.token = null;
    saveSeat(null);
    this.version = -1;
    this.retry = 0;
  }

  private open(firstMessage: string): void {
    const ws = new WebSocket(withStats(wsUrl()));
    this.ws = ws;
    let opened = false;
    ws.onopen = () => {
      opened = true;
      ws.send(firstMessage);
    };
    ws.onmessage = (event) => {
      if (this.ws === ws) this.handle(JSON.parse(event.data) as ServerMessage);
    };
    ws.onclose = () => {
      if (this.ws !== ws || !this.active) return; // replaced, or we left on purpose
      this.ws = null;
      if (!this.token) {
        this.active = false;
        this.handlers.onClosed(); // never got a seat: nothing to resume
        return;
      }
      if (opened) this.retry = 0;
      this.scheduleResume();
    };
  }

  private scheduleResume(): void {
    if (this.retry >= RETRY_DELAYS_MS.length) {
      this.active = false;
      saveSeat(null);
      this.handlers.onClosed();
      return;
    }
    this.handlers.onReconnecting();
    const delay = RETRY_DELAYS_MS[this.retry++];
    this.retryTimer = window.setTimeout(() => {
      if (this.active && this.token) this.open(`resume:${this.token}`);
    }, delay);
  }

  /** Exposed for tests: route one server message to the handlers. */
  handle(msg: ServerMessage): void {
    switch (msg.type) {
      case "joined":
        this.token = msg.token;
        saveSeat(msg.token);
        this.retry = 0;
        this.version = -1; // a new connection starts a fresh stream of snapshots
        this.handlers.onJoined(msg.playerId, msg.mode, msg.resumed ?? false);
        break;
      case "state":
        // Several server threads may push the same or an older snapshot; keep only newer ones.
        if (msg.view.version <= this.version) return;
        this.version = msg.view.version;
        this.handlers.onState(msg.view);
        break;
      case "rejected":
        this.handlers.onRejected(msg.reason);
        break;
      case "opponent_status":
        this.handlers.onOpponent(msg.status);
        break;
      case "error":
        if (msg.reason === "expired") {
          this.reset();
          this.handlers.onExpired();
        } else {
          console.error("server error:", msg.reason);
        }
        break;
    }
  }
}
