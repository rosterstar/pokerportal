"""
TableManager держит все активные столы в памяти процесса (поэтому backend
запускается в ОДИН worker, см. Dockerfile) и параллельно пишет снапшоты
в Redis, чтобы при падении/перезапуске процесса можно было восстановить
список столов и рассадку (полное состояние текущей раздачи PokerKit не
сериализуется "из коробки" — при перезапуске текущая раздача будет
завершена принудительным сплитом банка, это ограничение MVP).
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from app.game.engine import HandEngine, HandResult
from app.redis_client import redis_client

SNAPSHOT_TTL_SECONDS = 60 * 60 * 12  # 12 часов


@dataclass
class Seat:
    user_id: str
    nickname: str
    stack: int
    sitting_out: bool = False
    connected: bool = True  # False пока идёт grace-period после disconnect


@dataclass
class TableRuntime:
    table_id: str
    small_blind: int
    big_blind: int
    max_seats: int
    seats: list[Seat | None] = field(default_factory=list)
    button_index: int = 0
    hand_number: int = 0
    engine: HandEngine | None = None
    _hand_seat_order: list[int] = field(default_factory=list, repr=False)
    # seat_index -> asyncio.Task, отслеживающая grace-period после disconnect.
    # Не сериализуется в снапшот (живёт только в памяти текущего процесса).
    disconnect_tasks: dict[int, Any] = field(default_factory=dict, repr=False)
    # Защита от повторной синхронизации стеков по одной и той же раздаче.
    _last_synced_hand_number: int | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not self.seats:
            self.seats = [None] * self.max_seats

    # ---- Рассадка ----

    def seat_player(self, user_id: str, nickname: str, stack: int) -> int:
        for i, s in enumerate(self.seats):
            if s is None:
                self.seats[i] = Seat(user_id=user_id, nickname=nickname, stack=stack)
                return i
        raise ValueError("Стол заполнен")

    def remove_player(self, user_id: str) -> None:
        for i, s in enumerate(self.seats):
            if s and s.user_id == user_id:
                self.seats[i] = None

    def active_seat_indices(self) -> list[int]:
        return [i for i, s in enumerate(self.seats) if s is not None and not s.sitting_out]

    def seat_index_of(self, user_id: str) -> int | None:
        for i, s in enumerate(self.seats):
            if s and s.user_id == user_id:
                return i
        return None

    # ---- Реконнект ----

    def cancel_pending_disconnect(self, seat_index: int) -> None:
        """Отменяет запланированный grace-period таймер, если игрок успел вернуться."""
        task = self.disconnect_tasks.pop(seat_index, None)
        if task and not task.done():
            task.cancel()

    def mark_reconnected(self, seat_index: int) -> None:
        self.cancel_pending_disconnect(seat_index)
        seat = self.seats[seat_index]
        if seat:
            seat.connected = True
            seat.sitting_out = False

    def mark_disconnected(self, seat_index: int) -> None:
        seat = self.seats[seat_index]
        if seat:
            seat.connected = False

    # ---- Раздачи ----

    def can_start_hand(self) -> bool:
        # Раздача считается "свободной" для старта новой не только когда её
        # вообще нет, но и когда предыдущая уже завершена — так игроки успевают
        # увидеть шоудаун (карты, борд, банк) прежде, чем начнётся следующая.
        no_active_hand = self.engine is None or self.engine.is_finished()
        return no_active_hand and len(self.active_seat_indices()) >= 2

    def start_new_hand(self) -> None:
        active = self.active_seat_indices()
        if len(active) < 2:
            raise ValueError("Недостаточно игроков для новой раздачи")

        # Ротация кнопки: сдвигаем порядок активных игроков так, чтобы
        # предыдущий "next button" стал текущим button.
        if self.button_index not in active:
            self.button_index = active[0]
        else:
            idx = active.index(self.button_index)
            self.button_index = active[(idx + 1) % len(active)]

        # PokerKit нумерует игроков 0..N-1 в порядке хода начиная от small blind.
        # Переставляем активных игроков так, чтобы порядок начинался сразу за кнопкой.
        btn_pos = active.index(self.button_index)
        ordered = active[btn_pos:] + active[:btn_pos]

        self._hand_seat_order = ordered  # seat_index стола -> позиция в PokerKit (0..N-1)
        player_ids = [self.seats[i].user_id for i in ordered]
        stacks = [self.seats[i].stack for i in ordered]

        self.engine = HandEngine(
            player_ids=player_ids,
            stacks=stacks,
            small_blind=self.small_blind,
            big_blind=self.big_blind,
        )
        self.hand_number += 1

    def pokerkit_index_for_seat(self, seat_index: int) -> int | None:
        if not self.engine:
            return None
        try:
            return self._hand_seat_order.index(seat_index)
        except (ValueError, AttributeError):
            return None

    def seat_for_pokerkit_index(self, pk_index: int) -> int:
        return self._hand_seat_order[pk_index]

    def hand_view_for_seat(self, viewer_seat_index: int | None) -> dict | None:
        """
        Строит представление раздачи для конкретного зрителя, переводя ВСЕ
        индексы из внутренней системы координат PokerKit (0..N-1 в порядке
        текущей раздачи, начиная от кнопки) в физические номера мест за столом
        (0..max_seats-1) — именно в этой системе координат работает фронтенд
        (массив `seats`).

        Без этого перевода фронтенд получал бы `actor_index` в "чужой" системе
        координат и сравнивал бы его напрямую с физическим номером места —
        что совпадает только случайно (например, если кто-то присвоил кнопку
        месту №0). Это и было причиной бага "кнопки не у того игрока".
        """
        if not self.engine:
            return None

        viewer_pk_index = (
            self.pokerkit_index_for_seat(viewer_seat_index) if viewer_seat_index is not None else None
        )
        raw = self.engine.public_state(viewer_pk_index)

        statuses_by_seat = [True] * self.max_seats
        hole_cards_by_seat: dict[int, list[str]] = {}
        bets_by_seat: dict[int, int] = {}
        stacks_by_seat: dict[int, int] = {}
        for pk_index, seat_index in enumerate(self._hand_seat_order):
            statuses_by_seat[seat_index] = raw["statuses"][pk_index]
            hole_cards_by_seat[seat_index] = raw["hole_cards"][pk_index]
            bets_by_seat[seat_index] = raw["bets"][pk_index] if pk_index < len(raw["bets"]) else 0
            stacks_by_seat[seat_index] = raw["stacks"][pk_index] if pk_index < len(raw["stacks"]) else 0

        return {
            **raw,
            "actor_index": (
                self.seat_for_pokerkit_index(raw["actor_index"]) if raw["actor_index"] is not None else None
            ),
            "statuses": statuses_by_seat,
            "hole_cards": hole_cards_by_seat,
            "bets": bets_by_seat,
            "stacks": stacks_by_seat,
            "winners": [self.seat_for_pokerkit_index(pk) for pk in raw["winners"]],
        }

    def finish_hand_and_sync_stacks(self) -> HandResult | None:
        """
        Синхронизирует стеки по итогам раздачи, но НЕ обнуляет self.engine —
        он остаётся доступным (в статусе "завершён") до тех пор, пока кто-то
        не нажмёт "начать раздачу" снова. Это даёт игрокам время увидеть
        итоговый борд, открытые карты и распределение банка. См. can_start_hand().
        """
        if not self.engine or not self.engine.is_finished():
            return None
        # Защита от повторного вызова на уже обработанной раздаче (например,
        # если и player_action, и авто-действие по grace-period таймеру
        # почему-то оба сработали на одном и том же завершении).
        if self._last_synced_hand_number == self.hand_number:
            return None

        result = self.engine.result()
        for pk_index, seat_index in enumerate(self._hand_seat_order):
            seat = self.seats[seat_index]
            if seat:
                seat.stack = int(result.final_stacks[pk_index])
                # Игрок, у которого закончились фишки, автоматически садится "sitting out",
                # чтобы не мешать раздаче новых карт, пока не докупится (buy-in — TODO).
                if seat.stack <= 0:
                    seat.sitting_out = True
        self._last_synced_hand_number = self.hand_number
        return result


class TableManager:
    def __init__(self) -> None:
        self._tables: dict[str, TableRuntime] = {}

    def create_table(self, table_id: str, small_blind: int, big_blind: int, max_seats: int) -> TableRuntime:
        rt = TableRuntime(table_id=table_id, small_blind=small_blind, big_blind=big_blind, max_seats=max_seats)
        self._tables[table_id] = rt
        return rt

    def get(self, table_id: str) -> TableRuntime | None:
        return self._tables.get(table_id)

    def remove_table(self, table_id: str) -> None:
        self._tables.pop(table_id, None)

    async def snapshot(self, table_id: str) -> None:
        rt = self.get(table_id)
        if not rt:
            return
        data = {
            "table_id": rt.table_id,
            "small_blind": rt.small_blind,
            "big_blind": rt.big_blind,
            "max_seats": rt.max_seats,
            "button_index": rt.button_index,
            "hand_number": rt.hand_number,
            "seats": [
                {
                    "user_id": s.user_id,
                    "nickname": s.nickname,
                    "stack": s.stack,
                    "sitting_out": s.sitting_out,
                    "connected": s.connected,
                }
                if s
                else None
                for s in rt.seats
            ],
        }
        await redis_client.set(f"table:{table_id}", json.dumps(data), ex=SNAPSHOT_TTL_SECONDS)


table_manager = TableManager()
