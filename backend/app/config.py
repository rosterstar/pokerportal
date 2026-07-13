from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # DB / Redis
    database_url: str = "postgresql+asyncpg://poker:poker@postgres:5432/poker"
    redis_url: str = "redis://redis:6379/0"

    # LiveKit
    livekit_url: str = "ws://livekit:7880"
    livekit_api_key: str = "devkey_change_me"
    livekit_api_secret: str = "devsecret_change_me_to_something_long_and_random"

    # Auth
    jwt_secret: str = "change_me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    # CORS
    cors_origins: str = "*"

    # Игра — значения по умолчанию для новых столов
    default_small_blind: int = 25
    default_big_blind: int = 50
    default_starting_stack: int = 5000

    # Реконнект: сколько секунд ждём, что игрок вернётся, прежде чем
    # автоматически сфолдить его руку и пометить sitting_out
    grace_period_seconds: int = 30

    @property
    def cors_origins_list(self) -> list[str]:
        if self.cors_origins == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",")]


settings = Settings()
