import asyncio
import logging

import socketio

from app.config import settings
from app.game.persistence import save_hand_history
from app.game.table_manager import table_manager

logger = logging.getLogger(__name__)

sio = socketio.AsyncServer(async_mode="asgi", cors_allowed_origins="*")

# socket_id -> {"user_id": ..., "nickname": ..., "table_id": ...}
_connections: dict[str, dict] = {}


async def _broadcast_table_state(table_id: str) -> None:
    """Каждому подключённому к столу игроку отправляем ЕГО собственную (отфильтрованную) версию состояния."""
    rt = table_manager.get(table_id)
    if not rt:
        return

    seats_public = [
        {
            "nickname": s.nickname,
            "stack": s.stack,
            "sitting_out": s.sitting_out,
            "connected": s.connected,
        }
        if s
        else None
        for s in rt.seats
    ]

    for sid, conn in list(_connections.items()):
        if conn.get("table_id") != table_id:
            continue
        seat_index = rt.seat_index_of(conn["user_id"])
        payload = {
            "table_id": table_id,
            "button_index": rt.button_index,
            "hand_number": rt.hand_number,
            "seats": seats_public,
            "my_seat_index": seat_index,
        }
        if rt.engine:
            payload["hand"] = rt.hand_view_for_seat(seat_index)
        else:
            payload["hand"] = None

        await sio.emit("table_state", payload, to=sid)


async def _finish_hand_if_needed(rt, table_id: str) -> None:
    """Общая для player_action и авто-действия по таймауту логика завершения раздачи."""
    if not rt.engine or not rt.engine.is_finished():
        return

    hand_number = rt.hand_number
    hand_seat_order = list(rt._hand_seat_order)  # фиксируем ДО finish_hand_and_sync_stacks
    result = rt.finish_hand_and_sync_stacks()
    if result is not None:
        await save_hand_history(rt, result, hand_number, hand_seat_order)


async def _apply_player_action(rt, table_id: str, pk_index: int, action: str, amount: int | None) -> None:
    if action == "fold":
        rt.engine.fold(pk_index)
    elif action == "check_or_call":
        rt.engine.check_or_call(pk_index)
    elif action == "bet_or_raise":
        rt.engine.bet_or_raise_to(pk_index, int(amount))
    else:
        raise ValueError(f"Неизвестное действие: {action}")

    await _finish_hand_if_needed(rt, table_id)
    await table_manager.snapshot(table_id)
    await _broadcast_table_state(table_id)


async def _run_grace_period(table_id: str, seat_index: int) -> None:
    """
    Ждём settings.grace_period_seconds секунд. Если игрок не вернулся —
    помечаем его sitting_out и, если сейчас его очередь ходить, совершаем
    за него действие по умолчанию (check, если ставки нет, иначе fold) —
    так игра не встаёт колом из-за одного отвалившегося друга.
    """
    try:
        await asyncio.sleep(settings.grace_period_seconds)
    except asyncio.CancelledError:
        return  # игрок успел переподключиться — join_table уже отменил этот таймер

    rt = table_manager.get(table_id)
    if not rt:
        return
    seat = rt.seats[seat_index]
    if seat is None or seat.connected:
        return  # уже переподключился между sleep() и этой строкой

    seat.sitting_out = True
    rt.disconnect_tasks.pop(seat_index, None)

    if rt.engine:
        pk_index = rt.pokerkit_index_for_seat(seat_index)
        if pk_index is not None and rt.engine.state.actor_index == pk_index:
            try:
                if rt.engine.call_amount() == 0:
                    rt.engine.check_or_call(pk_index)
                else:
                    rt.engine.fold(pk_index)
                await _finish_hand_if_needed(rt, table_id)
            except (PermissionError, ValueError):
                logger.exception("Не удалось выполнить авто-действие за отключившегося игрока")

    await table_manager.snapshot(table_id)
    await _broadcast_table_state(table_id)


@sio.event
async def connect(sid, environ, auth):
    user_id = (auth or {}).get("user_id")
    nickname = (auth or {}).get("nickname")
    if not user_id or not nickname:
        raise ConnectionRefusedError("Требуется авторизация (user_id, nickname)")
    _connections[sid] = {"user_id": user_id, "nickname": nickname, "table_id": None}


@sio.event
async def disconnect(sid):
    conn = _connections.pop(sid, None)
    if not conn or not conn.get("table_id"):
        return

    table_id = conn["table_id"]
    rt = table_manager.get(table_id)
    if not rt:
        return

    seat_index = rt.seat_index_of(conn["user_id"])
    if seat_index is None:
        return

    # Если у этого же игрока есть другая живая сессия (открыл вторую вкладку) —
    # не запускаем grace-period зря.
    still_has_other_session = any(
        c.get("user_id") == conn["user_id"] and c.get("table_id") == table_id for c in _connections.values()
    )
    if still_has_other_session:
        return

    rt.mark_disconnected(seat_index)
    rt.cancel_pending_disconnect(seat_index)  # на всякий случай, если уже был таймер
    task = asyncio.create_task(_run_grace_period(table_id, seat_index))
    rt.disconnect_tasks[seat_index] = task

    await table_manager.snapshot(table_id)
    await _broadcast_table_state(table_id)


@sio.event
async def join_table(sid, data):
    table_id = data["table_id"]
    conn = _connections[sid]
    rt = table_manager.get(table_id)
    if not rt:
        await sio.emit("error", {"message": "Стол не найден"}, to=sid)
        return

    existing_seat = rt.seat_index_of(conn["user_id"])
    if existing_seat is None:
        try:
            rt.seat_player(conn["user_id"], conn["nickname"], stack=rt.big_blind * 100)
        except ValueError as e:
            await sio.emit("error", {"message": str(e)}, to=sid)
            return
    else:
        # Реконнект: отменяем grace-period таймер и возвращаем игрока в игру.
        rt.mark_reconnected(existing_seat)

    conn["table_id"] = table_id
    await sio.enter_room(sid, table_id)
    await table_manager.snapshot(table_id)
    await _broadcast_table_state(table_id)


@sio.event
async def start_hand(sid, data):
    conn = _connections[sid]
    table_id = conn["table_id"]
    rt = table_manager.get(table_id)
    if not rt or not rt.can_start_hand():
        await sio.emit(
            "error",
            {"message": "Нельзя начать раздачу (нужно 2+ игрока, текущая раздача не завершена)"},
            to=sid,
        )
        return
    rt.start_new_hand()
    await table_manager.snapshot(table_id)
    await _broadcast_table_state(table_id)


@sio.event
async def player_action(sid, data):
    """data: {action: 'fold' | 'check_or_call' | 'bet_or_raise', amount?: int}"""
    conn = _connections[sid]
    table_id = conn["table_id"]
    rt = table_manager.get(table_id)
    if not rt or not rt.engine:
        await sio.emit("error", {"message": "Раздача не активна"}, to=sid)
        return

    seat_index = rt.seat_index_of(conn["user_id"])
    pk_index = rt.pokerkit_index_for_seat(seat_index) if seat_index is not None else None
    if pk_index is None:
        await sio.emit("error", {"message": "Вы не за столом"}, to=sid)
        return

    try:
        await _apply_player_action(rt, table_id, pk_index, data["action"], data.get("amount"))
    except (PermissionError, ValueError) as e:
        await sio.emit("error", {"message": str(e)}, to=sid)


@sio.event
async def chat_message(sid, data):
    conn = _connections[sid]
    table_id = conn["table_id"]
    if not table_id:
        return
    await sio.emit(
        "chat_message",
        {"nickname": conn["nickname"], "text": str(data.get("text", ""))[:500]},
        room=table_id,
    )
