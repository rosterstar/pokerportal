"""
Персистентная запись истории раздач.

Вызывается из sockets.py сразу после того, как TableRuntime.finish_hand_and_sync_stacks()
вернул HandResult — то есть раздача уже точно завершена и стеки синхронизированы.
Пишем в отдельной короткоживущей сессии, чтобы не держать соединение с БД
открытым во время самой раздачи (там могут быть долгие паузы между действиями
живых людей).
"""

from __future__ import annotations

import logging

from app.database import AsyncSessionLocal
from app.game.engine import HandResult
from app.game.table_manager import TableRuntime
from app.models import HandHistory

logger = logging.getLogger(__name__)


async def save_hand_history(rt: TableRuntime, result: HandResult, hand_number: int, hand_seat_order: list[int]) -> None:
    """
    hand_seat_order — маппинг "позиция в PokerKit (0..N-1)" -> "seat_index за физическим столом",
    зафиксированный в момент старта именно этой раздачи (передаём явно, а не читаем
    rt._hand_seat_order, потому что к моменту записи в БД к столу могла успеть
    подсесть/выйти следующая раздача и порядок мог измениться).
    """
    players_payload: dict[str, dict] = {}

    for pk_index, seat_index in enumerate(hand_seat_order):
        seat = rt.seats[seat_index]
        if not seat:
            continue
        players_payload[seat.user_id] = {
            "nickname": seat.nickname,
            "seat_index": seat_index,
            "hole_cards": result.hole_cards_revealed.get(pk_index, ["??", "??"]),
            "starting_stack": result.starting_stacks[pk_index],
            "final_stack": result.final_stacks[pk_index],
            "net_result": result.payouts.get(pk_index, 0),
        }

    pots_payload = [
        {"seat_index": hand_seat_order[pk_index] if pk_index < len(hand_seat_order) else pk_index, "net_result": amount}
        for pk_index, amount in result.payouts.items()
    ]

    try:
        async with AsyncSessionLocal() as session:
            record = HandHistory(
                table_id=rt.table_id,
                hand_number=hand_number,
                players=players_payload,
                board=result.board,
                pots=pots_payload,
                actions_log=result.actions_log,
            )
            session.add(record)
            await session.commit()
    except Exception:
        # Запись истории — best-effort: если БД временно недоступна, раздача
        # для игроков всё равно должна продолжаться нормально, поэтому не
        # поднимаем исключение выше, только логируем.
        logger.exception("Не удалось записать HandHistory для стола %s, раздача №%s", rt.table_id, hand_number)
