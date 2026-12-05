from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    google_client_id: str = ""
    google_client_secret: str = ""
    google_calendar_id: str = ""
    mongodb_uri: str = ""
    mongodb_db: str = "shared_calendar"
    jwt_secret: str = "dev-only-change-me"
    fernet_key: str = ""
    frontend_origin: str = "http://localhost:3000"
    work_start_hour: int = 9
    work_end_hour: int = 18
    default_tz: str = "Asia/Kolkata"


@lru_cache
def get_settings() -> Settings:
    return Settings()
