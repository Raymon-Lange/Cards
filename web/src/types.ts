// Shapes of the JSON the server sends (see Board.to_view in Game.py).

export interface CardView {
  id: string; // e.g. "5 of Hearts"; not unique (two decks)
  rank: string;
  suit: string;
  /** Only on cards you can play: "hand" | "goal" | "discard0".."discard3" */
  source?: string;
  /** Legal destinations, e.g. ["field:2", "discard:0"]. Empty when it's not your turn. */
  targets?: string[];
  /** Field piles only: a King is wild and shows as the rank it stands for, e.g. "7". */
  playedAs?: string;
}

export interface PlayerView {
  goalTop: CardView | null;
  goalCount: number;
  discard: CardView[][];
}

export interface View {
  version: number;
  playerId: number;
  names: [string, string];
  ready: boolean;
  currentTurn: number;
  winner: number | null; // 0-based player id
  deckCount: number;
  field: CardView[][];
  me: PlayerView & { hand: CardView[] };
  opponent: PlayerView & { handCount: number };
  chat: ChatMessage[];
}

export interface ChatMessage {
  id: number;
  player: number; // sender's playerId
  name: string;
  text: string;
}

export type Mode = "bot" | "pvp";

export type OpponentStatus = "left" | "reconnecting" | "back" | "wants_rematch";

export type ServerMessage =
  | { type: "joined"; playerId: number; gameId: number; mode: Mode; token: string; resumed?: boolean }
  | { type: "state"; view: View }
  | { type: "rejected"; reason: string }
  | { type: "opponent_status"; status: OpponentStatus }
  | { type: "error"; reason: string };
