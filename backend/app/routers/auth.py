from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from jose import jwt
from passlib.context import CryptContext
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class RegisterRequest(BaseModel):
    nickname: str
    password: str


class LoginRequest(BaseModel):
    nickname: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    user_id: str
    nickname: str
    balance: int


def _create_token(user_id: str) -> str:
    expire = datetime.utcnow() + timedelta(minutes=settings.jwt_expire_minutes)
    return jwt.encode({"sub": user_id, "exp": expire}, settings.jwt_secret, algorithm=settings.jwt_algorithm)


@router.post("/register", response_model=TokenResponse)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)):
    existing = await db.execute(select(User).where(User.nickname == payload.nickname))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Никнейм уже занят")

    user = User(
        nickname=payload.nickname,
        password_hash=pwd_context.hash(payload.password),
        balance=settings.default_starting_stack * 2,
    )
    db.add(user)
    await db.commit()

    return TokenResponse(
        access_token=_create_token(user.id),
        user_id=user.id,
        nickname=user.nickname,
        balance=user.balance,
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.nickname == payload.nickname))
    user = result.scalar_one_or_none()
    if not user or not pwd_context.verify(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверный никнейм или пароль")

    return TokenResponse(
        access_token=_create_token(user.id),
        user_id=user.id,
        nickname=user.nickname,
        balance=user.balance,
    )
