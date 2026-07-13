from contextlib import asynccontextmanager

import socketio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import init_models
from app.routers import auth, livekit, tables
from app.sockets import sio


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_models()
    yield


app = FastAPI(title="Poker Portal API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(tables.router)
app.include_router(livekit.router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


# Оборачиваем FastAPI ASGI-приложение в Socket.IO, чтобы оба жили на одном порту
socket_app = socketio.ASGIApp(sio, other_asgi_app=app, socketio_path="/socket.io")
