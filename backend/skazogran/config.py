from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SKAZOGRAN_", env_file=".env", extra="ignore"
    )

    host: str = "127.0.0.1"
    port: int = 8000
    data_dir: Path = Path("data")
    public_url: str = ""
    creation_key: str = ""
    allowed_origins: str = (
        "http://127.0.0.1:8000,http://localhost:8000,"
        "http://127.0.0.1:5173,http://localhost:5173"
    )
    llm_provider: str = "mock"
    llm_base_url: str = "http://127.0.0.1:11434/v1"
    llm_model: str = "qwen2.5:7b"
    llm_api_key: str = ""
    llm_timeout: float = 60.0
    image_provider: str = "off"
    image_base_url: str = ""
    image_model: str = ""
    image_api_key: str = ""
    image_timeout: float = 120.0
    token_ttl_days: int = 30
    max_message_chars: int = 4000
    rate_limit_per_minute: int = 120

    @property
    def database_path(self) -> Path:
        return self.data_dir / "skazogran.db"

    @property
    def origins(self) -> list[str]:
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

