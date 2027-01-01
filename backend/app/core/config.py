from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    environment: str = "development"
    # Runtime connection: a role that is neither superuser nor BYPASSRLS.
    database_url: str
    # Protects bank account and tax numbers. Changing it makes stored values unreadable.
    data_encryption_key: SecretStr = Field(min_length=32)
    storage_dir: str = "../.local/storage"
    # Nothing is sent to the Claude API unless this is turned on.
    llm_enabled: bool = False
    llm_model: str = "claude-opus-5-6"
    llm_effort: str = "medium"
    llm_token_budget: int = 200_000  # per investigation
    model_cache_dir: str = "../.local/models"
    max_upload_bytes: int = 20 * 1024 * 1024
    api_rate_per_minute: int = 600  # per signed-in user
    allowed_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    # There is no sign-in: every request acts as this user.
    local_user_email: str = "bpc.manager@example.com"
    # For a public demo: every change is refused, so visitors can only look.
    read_only: bool = False
    # "hybrid_rerank" needs local models in memory; "text" does not.
    search_mode: str = "hybrid_rerank"
    redis_url: str | None = None
    neo4j_uri: str | None = None
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr | None = None
    metrics_token: SecretStr | None = None  # /metrics does not exist without it


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
