"""
Обёртка над PokerKit для одной раздачи No-Limit Texas Hold'em.

Дизайн-решение: используем полную автоматизацию раздачи карт
(Automation.HOLE_DEALING / BOARD_DEALING / CARD_BURNING) — PokerKit сам
тасует виртуальную колоду и раздаёт случайные карты. Нам остаётся только
управлять действиями игроков (fold / check_or_call / complete_bet_or_raise_to)
и на каждом шаге строить "отфильтрованное" представление состояния —
т.е. скрывать чужие закрытые карты от каждого конкретного игрока.

Всё состояние живёт в памяти процесса (см. table_manager.py) и зеркалируется
в Redis, чтобы выдержать перезапуск воркера. Важно: пока используется ровно
один uvicorn worker (см. Dockerfile), иначе состояние стола не будет видно
другим процессам — это ограничение обозначено в README.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import inf
from typing import Any

from pokerkit import Automation, NoLimitTexasHoldem, State

AUTOMATIONS = (
    Automation.ANTE_POSTING,
    Automation.BET_COLLECTION,
    Automation.BLIND_OR_STRADDLE_POSTING,
    Automation.CARD_BURNING,
    Automation.HOLE_DEALING,
    Automation.BOARD_DEALING,
    Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
    Automation.HAND_KILLING,
    Automation.CHIPS_PUSHING,
    Automation.CHIPS_PULLING,
)


@dataclass
class HandResult:
    board: list[str]
    payouts: dict[int, int]          # player_index -> чистый выигрыш/проигрыш за раздачу
    final_stacks: list[int | float]
    starting_stacks: list[int | float]
    hole_cards_revealed: dict[int, list[str]]  # карты каждого игрока (для его личной истории)
    actions_log: list[dict[str, Any]]          # хронология действий для реплея/статистики


class HandEngine:
    """Одна раздача за одним столом. Индексы игроков — позиция за столом (0..N-1)."""

    def __init__(
        self,
        player_ids: list[str],       # user_id в порядке посадки за столом
        stacks: list[int],
        small_blind: int,
        big_blind: int,
        button_index: int = 0,
    ) -> None:
        if not 2 <= len(player_ids) <= 9:
            raise ValueError("Стол поддерживает от 2 до 9 игроков")

        self.player_ids = player_ids
        self.button_index = button_index
        self.starting_stacks = list(stacks)
        self.actions_log: list[dict[str, Any]] = []
        self._folded_seats: set[int] = set()

        # PokerKit не имеет понятия "button_index" параметром create_state для
        # кэш-игр с фиксированным списком блайндов — ротацию кнопки/блайндов
        # мы делаем сами на уровне TableManager, переставляя порядок player_ids
        # перед созданием каждой новой раздачи.
        self.state: State = NoLimitTexasHoldem.create_state(
            AUTOMATIONS,
            True,                       # uniform antes
            0,                           # ante amount (без анте по умолчанию)
            (small_blind, big_blind),
            big_blind,                   # min-bet
            tuple(stacks),
            len(player_ids),
        )

        # ВАЖНО: раздача карт полностью автоматизирована (Automation.HOLE_DEALING),
        # поэтому все руки уже сданы в момент create_state(). При этом в конце
        # раздачи PokerKit автоматически "мучит" (прячет) карты тех, кто не
        # дошёл до шоудауна победителем — их state.hole_cards[i] превращается
        # в пустой список. Чтобы игрок всегда видел СВОИ карты и чтобы личная
        # история раздачи (HandHistory) была полной для каждого участника
        # независимо от исхода, сохраняем снапшот реально раздан­ных карт
        # сразу здесь, пока они ещё доступны.
        self._dealt_hole_cards: list[list[str]] = [
            [repr(c) for c in hand] for hand in self.state.hole_cards
        ]

    def _log_action(self, seat_index: int, action: str, amount: int | None = None) -> None:
        self.actions_log.append(
            {
                "seat": seat_index,
                "street": self.state.street_index,
                "action": action,
                "amount": amount,
            }
        )

    # ---------- Действия игрока ----------

    def can_act(self, seat_index: int) -> bool:
        return self.state.actor_index == seat_index

    def fold(self, seat_index: int) -> None:
        self._assert_turn(seat_index)
        self.state.fold()
        self._log_action(seat_index, "fold")
        self._folded_seats.add(seat_index)

    def check_or_call(self, seat_index: int) -> None:
        self._assert_turn(seat_index)
        amount = self.call_amount()
        self.state.check_or_call()
        self._log_action(seat_index, "check" if amount == 0 else "call", amount or None)

    def bet_or_raise_to(self, seat_index: int, amount: int) -> None:
        self._assert_turn(seat_index)
        self.state.complete_bet_or_raise_to(amount)
        self._log_action(seat_index, "bet_or_raise", amount)

    def _assert_turn(self, seat_index: int) -> None:
        if self.state.actor_index != seat_index:
            raise PermissionError("Сейчас не очередь этого игрока")

    # ---------- Публичные хелперы для UI ----------

    def min_raise_to(self) -> int | None:
        if self.state.actor_index is None:
            return None
        try:
            lo, _hi = self.state.min_completion_betting_or_raising_to_amount, self.state.max_completion_betting_or_raising_to_amount
            return lo
        except Exception:
            return None

    def max_raise_to(self) -> int | None:
        try:
            return self.state.max_completion_betting_or_raising_to_amount
        except Exception:
            return None

    def call_amount(self) -> int:
        try:
            return self.state.checking_or_calling_amount or 0
        except Exception:
            return 0

    def legal_actions(self, seat_index: int) -> list[str]:
        if self.state.actor_index != seat_index:
            return []
        actions = []
        if self.state.can_fold():
            actions.append("fold")
        if self.state.can_check_or_call():
            actions.append("check_or_call")
        if self.state.can_complete_bet_or_raise_to():
            actions.append("bet_or_raise")
        return actions

    def is_finished(self) -> bool:
        return self.state.status is False  # PokerKit: status=False когда раздача завершена

    @staticmethod
    def _flatten_board(board_cards: Any) -> list[str]:
        """
        state.board_cards — список "порций" сдачи, а не список карт: PokerKit
        по умолчанию раздаёт автоматизированные карты борда по одной карте за
        раз, поэтому даже флоп приходит как три отдельные порции по одной
        карте. Разворачиваем в плоский список читаемых обозначений.
        """
        flat: list[str] = []
        for portion in board_cards:
            if isinstance(portion, (list, tuple)):
                flat.extend(repr(c) for c in portion)
            else:
                flat.append(repr(portion))
        return flat

    def result(self) -> HandResult:
        board = self._flatten_board(self.state.board_cards)
        final_stacks = list(self.state.stacks)
        payouts = (
            {i: int(final_stacks[i] - self.starting_stacks[i]) for i in range(len(self.player_ids))}
            if not hasattr(self.state, "payoffs")
            else {i: int(self.state.payoffs[i]) for i in range(len(self.player_ids))}
        )

        # Личная история раздачи использует кэш _dealt_hole_cards (см. __init__),
        # а не live state.hole_cards — последний PokerKit обнуляет для всех,
        # кто не показал карты на шоудауне победителем.
        revealed = {i: cards for i, cards in enumerate(self._dealt_hole_cards)}

        return HandResult(
            board=board,
            payouts=payouts,
            final_stacks=final_stacks,
            starting_stacks=list(self.starting_stacks),
            hole_cards_revealed=revealed,
            actions_log=list(self.actions_log),
        )

    # ---------- Сериализация для конкретного зрителя ----------

    def public_state(self, viewer_seat_index: int | None) -> dict[str, Any]:
        """
        Возвращает JSON-совместимое состояние раздачи, видимое конкретным игроком:
        свои карты — всегда открыты (берём из кэша _dealt_hole_cards, так как
        live state может их уже "замучить"), чужие — скрыты ("??"), если
        раздача не завершена, игрок сфолдил, или он тихо замучил карты на шоудауне.
        """
        finished = self.is_finished()
        n_players = len(self.player_ids)
        still_in = [i not in self._folded_seats for i in range(n_players)]
        # Настоящий шоудаун (несколько игроков дошли до конца, не просто
        # "все сфолдили кроме одного") — только тогда есть смысл смотреть,
        # кто по факту показал карты.
        showdown_occurred = finished and sum(still_in) > 1

        def hole_view(seat: int) -> list[str]:
            if seat == viewer_seat_index:
                return self._dealt_hole_cards[seat]
            if seat in self._folded_seats:
                return ["??"] * len(self._dealt_hole_cards[seat])
            if showdown_occurred:
                live_cards = self.state.hole_cards[seat]
                if live_cards:  # непустой список = игрок реально показал карты (не замучил)
                    return [repr(c) for c in live_cards]
            return ["??"] * len(self._dealt_hole_cards[seat])

        return {
            "board": self._flatten_board(self.state.board_cards),
            "pots": [
                {"amount": int(pot.amount), "eligible": list(pot.player_indices)}
                for pot in self.state.pots
            ] if hasattr(self.state, "pots") else [],
            "stacks": list(self.state.stacks),
            "bets": list(self.state.bets) if hasattr(self.state, "bets") else [],
            "actor_index": self.state.actor_index,
            # ВАЖНО: не используем self.state.statuses напрямую — PokerKit
            # переопределяет его смысл на "выиграл банк" сразу после того,
            # как раздача завершена (HAND_KILLING автоматизация), поэтому это
            # НЕ надёжный индикатор "не сфолдил" постфактум. still_in считаем
            # сами по логу действий — True значит "не сфолдил" всегда,
            # независимо от того, идёт раздача или она уже завершена.
            "statuses": still_in,
            "street_index": self.state.street_index,
            "hole_cards": {seat: hole_view(seat) for seat in range(len(self.player_ids))},
            "finished": finished,
            "winners": self._winning_seats() if finished else [],
            "legal_actions": self.legal_actions(viewer_seat_index) if viewer_seat_index is not None else [],
            "call_amount": self.call_amount(),
            "min_raise_to": self.min_raise_to(),
            "max_raise_to": self.max_raise_to(),
        }

    def _winning_seats(self) -> list[int]:
        """Список seat-ов, которые получили чистую прибыль в этой раздаче (для UI-подсветки победителя)."""
        try:
            payoffs = self.state.payoffs
            return [i for i in range(len(self.player_ids)) if payoffs[i] > 0]
        except (AttributeError, IndexError):
            stacks = self.state.stacks
            return [i for i in range(len(self.player_ids)) if stacks[i] > self.starting_stacks[i]]
