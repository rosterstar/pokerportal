from datetime import timedelta

from livekit import api

from app.config import settings


def create_livekit_token(room_name: str, identity: str, display_name: str) -> str:
    """Генерирует JWT-токен для подключения клиента к LiveKit комнате (room = table_id)."""
    token = (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_name(display_name)
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
            )
        )
        .with_ttl(timedelta(hours=6))  # 6 часов — сессия одного вечера покера
    )
    return token.to_jwt()
