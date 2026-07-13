from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.deps import get_current_user
from app.game.table_manager import table_manager
from app.models import Table, User

router = APIRouter(prefix="/api/tables", tags=["tables"])


class CreateTableRequest(BaseModel):
    name: str
    small_blind: int = settings.default_small_blind
    big_blind: int = settings.default_big_blind
    max_seats: int = 6


class TableResponse(BaseModel):
    id: str
    name: str
    small_blind: int
    big_blind: int
    max_seats: int
    seated_count: int


@router.post("", response_model=TableResponse)
async def create_table(
    payload: CreateTableRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not 2 <= payload.max_seats <= 9:
        payload.max_seats = min(max(payload.max_seats, 2), 9)

    table = Table(
        name=payload.name,
        owner_id=user.id,
        small_blind=payload.small_blind,
        big_blind=payload.big_blind,
        max_seats=payload.max_seats,
    )
    db.add(table)
    await db.commit()

    table_manager.create_table(table.id, payload.small_blind, payload.big_blind, payload.max_seats)

    return TableResponse(
        id=table.id, name=table.name, small_blind=table.small_blind,
        big_blind=table.big_blind, max_seats=table.max_seats, seated_count=0,
    )


@router.get("", response_model=list[TableResponse])
async def list_tables(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    result = await db.execute(select(Table).where(Table.is_active == True))  # noqa: E712
    tables = result.scalars().all()

    response = []
    for t in tables:
        rt = table_manager.get(t.id)
        seated = len(rt.active_seat_indices()) if rt else 0
        response.append(
            TableResponse(
                id=t.id, name=t.name, small_blind=t.small_blind,
                big_blind=t.big_blind, max_seats=t.max_seats, seated_count=seated,
            )
        )
    return response
