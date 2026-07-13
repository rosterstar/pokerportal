import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    nickname: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String)
    balance: Mapped[int] = mapped_column(Integer, default=10_000)  # play-money фишки
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Table(Base):
    __tablename__ = "tables"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(64))
    owner_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"))
    small_blind: Mapped[int] = mapped_column(Integer)
    big_blind: Mapped[int] = mapped_column(Integer)
    max_seats: Mapped[int] = mapped_column(Integer, default=6)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class HandHistory(Base):
    """Снапшот завершённой раздачи — для истории/статистики, не для игровой логики в реальном времени."""

    __tablename__ = "hand_history"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    table_id: Mapped[str] = mapped_column(String, ForeignKey("tables.id"))
    hand_number: Mapped[int] = mapped_column(Integer)
    players: Mapped[dict] = mapped_column(JSON)   # {player_id: {stack_before, stack_after, hole_cards, ...}}
    board: Mapped[list] = mapped_column(JSON)      # ["Ah", "Kd", "2c", "9s", "3h"]
    pots: Mapped[list] = mapped_column(JSON)       # [{"amount": 300, "winners": [...]}]
    actions_log: Mapped[list] = mapped_column(JSON)  # последовательность действий для реплея
    played_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
