import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GameConnection, deviceId, savedSeat, withStats, wsUrl, type Handlers } from "../../src/net";
import { sampleView } from "./fixtures";

/** Minimal stand-in for the browser WebSocket; tests drive its events by hand. */
class FakeSocket {
  static OPEN = 1;
  static instances: FakeSocket[] = [];
  readyState = 0;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  constructor(public url: string) {
    FakeSocket.instances.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close() {
    this.readyState = 3;
  }
  // test helpers
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  receive(msg: object) {
    this.onmessage?.({ data: JSON.stringify(msg) });
  }
  drop() {
    this.readyState = 3;
    this.onclose?.();
  }
}

const last = () => FakeSocket.instances[FakeSocket.instances.length - 1];

function handlers(): Handlers & { [k: string]: ReturnType<typeof vi.fn> } {
  return {
    onJoined: vi.fn(),
    onState: vi.fn(),
    onRejected: vi.fn(),
    onOpponent: vi.fn(),
    onReconnecting: vi.fn(),
    onExpired: vi.fn(),
    onClosed: vi.fn(),
  };
}

beforeEach(() => {
  FakeSocket.instances = [];
  sessionStorage.clear();
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("wsUrl", () => {
  const loc = (href: string) => new URL(href) as unknown as Location;
  it("defaults to the page host on port 5551", () => {
    expect(wsUrl(loc("http://192.168.1.5:8080/"))).toBe("ws://192.168.1.5:5551");
  });
  it("accepts a ?ws= override, relative paths become same-origin (wss on https)", () => {
    expect(wsUrl(loc("https://cards.example.com/?ws=/ws"))).toBe("wss://cards.example.com/ws");
    expect(wsUrl(loc("http://a/?ws=ws://b:9000"))).toBe("ws://b:9000");
  });
});

describe("withStats", () => {
  it("adds a device id that stays the same, and the timezone offset", () => {
    localStorage.clear();
    const winter = new Date("2026-01-15T12:00:00Z");
    const url = new URL(withStats("ws://192.168.1.5:5551", winter));
    const id = url.searchParams.get("d");
    expect(id).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
    expect(url.searchParams.get("tz")).toBe(String(-winter.getTimezoneOffset()));
    expect(deviceId()).toBe(id);
    expect(new URL(withStats("wss://cards.example.com/ws")).searchParams.get("d")).toBe(id);
    expect(new URL(withStats("wss://cards.example.com/ws")).pathname).toBe("/ws");
  });
});

describe("GameConnection", () => {
  it("joins, remembers the seat token and passes on state", () => {
    const h = handlers();
    const conn = new GameConnection(h);
    conn.join("pvp", "Ann:Lee");
    last().open();
    expect(last().sent).toEqual(["join:pvp:AnnLee"]); // ':' would break the protocol
    last().receive({ type: "joined", playerId: 1, gameId: 3, mode: "pvp", token: "tok" });
    expect(h.onJoined).toHaveBeenCalledWith(1, "pvp", false);
    expect(savedSeat()).toBe("tok");
    last().receive({ type: "state", view: sampleView({ version: 4 }) });
    expect(h.onState).toHaveBeenCalledTimes(1);
  });

  it("sends the game length for bot games only", () => {
    new GameConnection(handlers()).join("bot", "Ann", 14);
    last().open();
    expect(last().sent).toEqual(["join:bot:Ann:14"]);
    new GameConnection(handlers()).join("pvp", "Ann", 14);
    last().open();
    expect(last().sent).toEqual(["join:pvp:Ann"]);
  });

  it("drops stale and duplicate snapshots", () => {
    const h = handlers();
    const conn = new GameConnection(h);
    conn.join("bot", "");
    last().open();
    last().receive({ type: "joined", playerId: 0, gameId: 1, mode: "bot", token: "t" });
    for (const version of [5, 5, 3, 6]) last().receive({ type: "state", view: sampleView({ version }) });
    expect(h.onState.mock.calls.map(([v]) => v.version)).toEqual([5, 6]);
  });

  it("reconnects after a drop and resumes the seat", () => {
    const h = handlers();
    const conn = new GameConnection(h);
    conn.join("pvp", "Ann");
    last().open();
    last().receive({ type: "joined", playerId: 0, gameId: 1, mode: "pvp", token: "tok" });
    last().receive({ type: "state", view: sampleView({ version: 9 }) });

    last().drop();
    expect(h.onReconnecting).toHaveBeenCalled();
    vi.advanceTimersByTime(400);
    expect(FakeSocket.instances).toHaveLength(2);
    last().open();
    expect(last().sent).toEqual(["resume:tok"]);
    last().receive({ type: "joined", playerId: 0, gameId: 1, mode: "pvp", token: "tok", resumed: true });
    expect(h.onJoined).toHaveBeenLastCalledWith(0, "pvp", true);
    // the new connection may resend the current version; it must not be dropped
    last().receive({ type: "state", view: sampleView({ version: 9 }) });
    expect(h.onState).toHaveBeenCalledTimes(2);
  });

  it("gives up cleanly when the seat has expired", () => {
    const h = handlers();
    const conn = new GameConnection(h);
    sessionStorage.setItem("sm.seat", "old");
    conn.resume("old");
    last().open();
    last().receive({ type: "error", reason: "expired" });
    expect(h.onExpired).toHaveBeenCalled();
    expect(savedSeat()).toBeNull();
    last().drop(); // the server closing afterwards must not trigger a reconnect
    expect(h.onReconnecting).not.toHaveBeenCalled();
  });

  it("reports a server that can't be reached when there is no seat to resume", () => {
    const h = handlers();
    new GameConnection(h).join("bot", "");
    last().drop();
    expect(h.onClosed).toHaveBeenCalled();
    expect(h.onReconnecting).not.toHaveBeenCalled();
  });

  it("leave() tells the server and forgets the seat", () => {
    const h = handlers();
    const conn = new GameConnection(h);
    conn.join("pvp", "");
    const socket = last();
    socket.open();
    socket.receive({ type: "joined", playerId: 0, gameId: 1, mode: "pvp", token: "tok" });
    conn.leave();
    expect(socket.sent).toContain("leave::");
    expect(savedSeat()).toBeNull();
    socket.drop();
    expect(h.onReconnecting).not.toHaveBeenCalled();
  });
});
