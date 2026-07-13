import { useEffect, useState } from "react";
import { TableState } from "../hooks/useSocket";

interface Props {
  state: TableState;
  onStartHand: () => void;
  onAction: (action: string, amount?: number) => void;
}

export function PokerTable({ state, onStartHand, onAction }: Props) {
  const { hand, seats, my_seat_index, button_index } = state;
  const myTurn = hand && !hand.finished && my_seat_index !== null && hand.actor_index === my_seat_index;

  const defaultRaise = hand?.min_raise_to ?? 0;
  const [raiseAmount, setRaiseAmount] = useState<number>(defaultRaise);

  // Поле ставки сбрасывается на стандартную (минимальный рейз) каждый раз,
  // когда наступает наш новый ход — иначе там залипало бы значение,
  // введённое в предыдущей раздаче или на предыдущей улице.
  useEffect(() => {
    if (myTurn) {
      setRaiseAmount(hand?.min_raise_to ?? 0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [myTurn, hand?.actor_index, hand?.street_index]);

  const canRaise = myTurn && hand?.legal_actions.includes("bet_or_raise");
  const canFold = myTurn && hand?.legal_actions.includes("fold");
  const canCheckOrCall = myTurn && hand?.legal_actions.includes("check_or_call");

  return (
    <div className="poker-table">
      <div className="board">
        <div className="board-cards">{hand?.board.length ? hand.board.join(" ") : "—"}</div>
        <div className="pot">Банк: {hand?.pots.reduce((sum, p) => sum + p.amount, 0) ?? 0}</div>
      </div>

      <div className="seats">
        {seats.map((seat, i) => {
          if (!seat) return <div key={i} className="seat empty">Свободно</div>;
          const isButton = i === button_index;
          const isActing = hand?.actor_index === i;
          const isWinner = hand?.finished && hand.winners.includes(i);
          const cards = hand?.hole_cards?.[i] ?? [];
          const streetBet = hand?.bets?.[i] ?? 0;
          return (
            <div key={i} className={`seat ${isActing ? "acting" : ""} ${isWinner ? "winner" : ""}`}>
              <div className="nickname">
                {seat.nickname} {isButton && "🔘"} {!seat.connected && "⏳ реконнект…"}
              </div>
              <div className="stack">{seat.stack} фишек</div>
              <div className="cards">{cards.length ? cards.join(" ") : "🂠🂠"}</div>
              {!!hand && !hand.finished && streetBet > 0 && (
                <div className="street-bet">Ставка: {streetBet}</div>
              )}
              {hand && !hand.statuses[i] && <div className="folded">FOLD</div>}
              {isWinner && <div className="winner-tag">🏆 Победитель</div>}
              {seat.sitting_out && <div className="sitting-out">Пропускает раздачи</div>}
            </div>
          );
        })}
      </div>

      {hand?.finished && (
        <div className="hand-finished-banner">
          Раздача завершена — банк распределён. Нажмите «Начать раздачу» для следующей.
        </div>
      )}

      {(!hand || hand.finished) && <button onClick={onStartHand}>Начать раздачу</button>}

      {myTurn && (
        <div className="action-panel">
          {canFold && <button onClick={() => onAction("fold")}>Fold</button>}
          {canCheckOrCall && (
            <button onClick={() => onAction("check_or_call")}>
              {hand!.call_amount > 0 ? `Call ${hand!.call_amount}` : "Check"}
            </button>
          )}
          {canRaise && (
            <>
              <input
                type="number"
                min={hand?.min_raise_to ?? 0}
                max={hand?.max_raise_to ?? undefined}
                value={raiseAmount}
                onChange={(e) => setRaiseAmount(Number(e.target.value))}
              />
              <button onClick={() => onAction("bet_or_raise", raiseAmount)}>Bet/Raise</button>
              <button
                className="all-in"
                onClick={() => onAction("bet_or_raise", hand!.max_raise_to ?? undefined)}
              >
                All-In{hand?.max_raise_to ? ` (${hand.max_raise_to})` : ""}
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
