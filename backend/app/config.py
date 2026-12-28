from functools import lru_cache
from pathlib import Path

from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SQLITE_PATH = REPO_ROOT / "data" / "generated" / "novatech.db"
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    # PostgreSQL is the target database. SQLite is a temporary development fallback.
    database_url: str = f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"
    app_env: str = "local"
    log_level: str = "INFO"

    jwt_secret: SecretStr | None = None  # no default: must come from the environment
    access_token_minutes: int = 10
    session_idle_minutes: int = 30
    session_max_hours: int = 8
    login_window_minutes: int = 15
    login_max_failures_per_account: int = 5
    login_max_failures_per_client: int = 20
    cookie_secure: bool = False  # local development is plain HTTP

    # Classification. The model service must be on this machine: ticket text never leaves it.
    model_dir: Path = REPO_ROOT / "data" / "generated" / "models"
    ollama_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen2.5:1.5b"
    llm_timeout_seconds: float = 90
    llm_retries: int = 1
    embed_model: str = "all-minilm"
    embed_timeout_seconds: float = 30
    copilot_timeout_seconds: float = 180

    @field_validator("ollama_url")
    @classmethod
    def _local_only(cls, value: str) -> str:
        if urlsplit(value).hostname not in ("127.0.0.1", "localhost"):
            raise ValueError("OLLAMA_URL must point to this machine")
        return value

    def signing_key(self) -> str:
        value = self.jwt_secret.get_secret_value() if self.jwt_secret else ""
        if len(value) < MIN_SECRET_LENGTH:
            raise RuntimeError(
                f"JWT_SECRET must be set to at least {MIN_SECRET_LENGTH} characters. "
                "Run: python -m app.init_env"
            )
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
