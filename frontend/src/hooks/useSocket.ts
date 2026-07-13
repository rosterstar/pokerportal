import { useEffect, useRef, useState } from "react";
import { Socket, io } from "socket.io-client";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

export interface HandView {
  board: string[];
  pots: { amount: number; eligible: number[] }[];
  stacks: Record<number, number>;
  bets: Record<number, number>;   // ставка каждого места на ТЕКУЩЕЙ улице (обнуляется на новой)
  actor_index: number | null;
  statuses: boolean[];   // true = не сфолдил (надёжно и во время раздачи, и после)
  street_index: number;
  hole_cards: Record<number, string[]>;
  finished: boolean;
  winners: number[];     // seat-индексы, получившие прибыль в этой раздаче
  legal_actions: string[];
  call_amount: number;
  min_raise_to: number | null;
  max_raise_to: number | null;
}

export interface SeatView {
  nickname: string;
  stack: number;
  sitting_out: boolean;
  connected: boolean;   // false — идёт grace-period после disconnect
}

export interface TableState {
  table_id: string;
  button_index: number;
  hand_number: number;
  seats: (SeatView | null)[];
  my_seat_index: number | null;
  hand: HandView | null;
}

export function useSocket(userId: string | null, nickname: string | null) {
  const socketRef = useRef<Socket | null>(null);
  const [connected, setConnected] = useState(false);
  const [tableState, setTableState] = useState<TableState | null>(null);
  const [chatLog, setChatLog] = useState<{ nickname: string; text: string }[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!userId || !nickname) return;

    const socket = io(API_URL, {
      auth: { user_id: userId, nickname },
      transports: ["websocket"],
    });
    socketRef.current = socket;

    socket.on("connect", () => setConnected(true));
    socket.on("disconnect", () => setConnected(false));
    socket.on("table_state", (data: TableState) => setTableState(data));
    socket.on("chat_message", (msg: { nickname: string; text: string }) =>
      setChatLog((prev) => [...prev, msg].slice(-100)),
    );
    socket.on("error", (e: { message: string }) => setError(e.message));

    return () => {
      socket.disconnect();
    };
  }, [userId, nickname]);

  const joinTable = (tableId: string) => socketRef.current?.emit("join_table", { table_id: tableId });
  const startHand = () => socketRef.current?.emit("start_hand", {});
  const sendAction = (action: string, amount?: number) =>
    socketRef.current?.emit("player_action", { action, amount });
  const sendChat = (text: string) => socketRef.current?.emit("chat_message", { text });

  return { connected, tableState, chatLog, error, joinTable, startHand, sendAction, sendChat };
}
