from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    shipstation_api_key: str
    shipstation_base_url: str = "https://api.shipstation.com/v2"
    weight_threshold_oz: float = 16.0
    http_timeout_seconds: float = 10.0
    http_max_connections: int = 20
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
