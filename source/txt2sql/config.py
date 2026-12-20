"""Typed configuration from environment variables / .env."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigError(RuntimeError):
    pass


def _csv(value: str) -> list[str]:
    return [x.strip() for x in value.split(",") if x.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    # LLM
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    llm_timeout_s: float = 30.0
    llm_max_retries: int = 3
    # data
    db_path: str = "data/ecommerce.db"
    seed_sample_db: bool = False
    allowed_tables: str = ""
    blocked_columns: str = ""
    examples_path: str = ""
    # vector store
    qdrant_path: str = "data/qdrant"
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    embed_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    auto_index: bool = True
    schema_top_k: int = 3
    example_top_k: int = 3
    # agent limits
    sql_max_retries: int = 2
    max_rows: int = 500
    query_timeout_s: float = 10.0
    max_question_chars: int = 500
    # api
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_workers: int = 1
    api_keys: str = ""
    rate_limit_per_min: int = 30
    cors_origins: str = ""
    cache_ttl_s: int = 300
    cache_size: int = 256
    # observability
    log_level: str = "INFO"
    log_json: bool = True
    audit_log_path: str = "logs/audit.jsonl"

    @property
    def is_prod(self) -> bool:
        return self.app_env.lower() == "prod"

    @property
    def api_key_list(self) -> list[str]:
        return _csv(self.api_keys)

    @property
    def cors_origin_list(self) -> list[str]:
        return _csv(self.cors_origins)

    @property
    def allowed_table_set(self) -> set[str] | None:
        tables = {t.lower() for t in _csv(self.allowed_tables)}
        return tables or None

    @property
    def blocked_column_set(self) -> frozenset[tuple[str, str]]:
        pairs = (c.lower().split(".", 1) for c in _csv(self.blocked_columns) if "." in c)
        return frozenset((t, c) for t, c in pairs)

    def runtime_problems(self) -> list[str]:
        """Misconfigurations that must stop the service from starting."""
        problems = []
        if not self.groq_api_key or self.groq_api_key.startswith("your_"):
            problems.append("GROQ_API_KEY is not set")
        if self.is_prod and not self.api_key_list:
            problems.append("API_KEYS must be set when APP_ENV=prod")
        if self.api_workers > 1 and not self.qdrant_url:
            problems.append("API_WORKERS>1 requires QDRANT_URL (local-mode Qdrant is single-process)")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
