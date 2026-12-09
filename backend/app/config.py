from os import environ

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://recipes:recipes@localhost:5433/recipes"
    cors_origins: list[str] = ["http://localhost:5173"]
    frontend_base_url: str = "http://localhost:5173"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://localhost:8000/api/auth/google/callback"
    oauth_state_secret: str | None = None
    session_cookie_secure: bool = False
    session_ttl_seconds: int = Field(default=2592000, gt=0)
    legacy_owner_email: str | None = None
    fineli_api_base_url: str = environ.get("FINELI_API_BASE_URL", "https://fineli.fi/fineli/api/v1")
    fineli_foods_path: str = environ.get("FINELI_FOODS_PATH", "foods")
    themealdb_api_base_url: str = environ.get("THEMEALDB_API_BASE_URL", "https://www.themealdb.com/api/json/v1")
    themealdb_api_key: str = "1"
    external_api_timeout_seconds: float = 10.0
    external_cache_ttl_seconds: int = 3600
    external_cache_max_size: int = 100

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
