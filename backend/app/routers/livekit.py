from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.deps import get_current_user
from app.livekit_service import create_livekit_token
from app.models import User

router = APIRouter(prefix="/api/livekit", tags=["livekit"])


class LiveKitTokenResponse(BaseModel):
    token: str
    room: str


@router.get("/token/{table_id}", response_model=LiveKitTokenResponse)
async def get_livekit_token(table_id: str, user: User = Depends(get_current_user)):
    token = create_livekit_token(room_name=table_id, identity=user.id, display_name=user.nickname)
    return LiveKitTokenResponse(token=token, room=table_id)
