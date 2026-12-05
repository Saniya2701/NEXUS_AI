from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8-sig", extra="ignore")

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    demo_mode: Literal["auto", "true", "false"] = "auto"
    llm_timeout_seconds: float = 45.0
    llm_max_retries: int = 1
    tool_timeout_seconds: float = 40.0
    max_upload_mb: int = 5
    max_tool_calls: int = 5
    session_hours: int = 12
    remember_days: int = 30
    cookie_secure: bool = False
    enable_api_docs: bool = False
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://127.0.0.1:8000,http://localhost:8000"
    data_directory: Path = PROJECT_ROOT / "data"
    storage_directory: Path = PROJECT_ROOT / "storage"
    frontend_directory: Path = PROJECT_ROOT / "frontend"

    @field_validator("data_directory", "storage_directory", "frontend_directory")
    @classmethod
    def anchor_to_project(cls, value: Path) -> Path:
        return value if value.is_absolute() else PROJECT_ROOT / value

    @property
    def database_path(self) -> Path:
        return self.storage_directory / "nexus.db"

    @property
    def has_api_key(self) -> bool:
        return bool(self.gemini_api_key.strip())

    @property
    def is_demo(self) -> bool:
        if self.demo_mode == "auto":
            return not self.has_api_key
        return self.demo_mode == "true"

    @property
    def allowed_hosts(self) -> list[str]:
        if self.host in ("0.0.0.0", "::"):
            return ["*"]
        configured = [urlsplit(origin).hostname for origin in self.allowed_origins]
        return sorted({"127.0.0.1", "localhost", self.host, *(name for name in configured if name)})

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
