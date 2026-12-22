"""Dependency wiring: builds the object graph used by the API, CLI and UI."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from txt2sql.agent import TextToSQLAgent
#from txt2sql.audit import AuditLog
#from txt2sql.cache import TTLCache
from txt2sql.config import Settings
from txt2sql.db import Database
from txt2sql.embeddings import Embedder
from txt2sql.examples import load_examples
from txt2sql.llm import LLM, GroqLLM
from txt2sql.safety import validate_sql
from txt2sql.seed import seed
from txt2sql.store import VectorStore

logger = logging.getLogger(__name__)


def make_database(settings: Settings, path: str | None = None) -> Database:
    return Database(
        path or settings.db_path,
        max_rows=settings.max_rows,
        timeout_s=settings.query_timeout_s,
        allowed_tables=settings.allowed_table_set,
        blocked_columns=settings.blocked_column_set,
    )


def index_database(db: Database, store: VectorStore, settings: Settings) -> dict:
    """Embed the visible schema plus few-shot pairs. Examples are executed first and dropped if broken."""
    schemas = db.schema()
    if not schemas:
        raise ValueError(f"No (allowed) tables found in {db.path}")
    candidates = load_examples(settings.examples_path, [s["table"] for s in schemas])
    verified = []
    for question, sql in candidates:
        try:
            db.execute(validate_sql(sql))
            verified.append((question, sql))
        except Exception as exc:  # noqa: BLE001
            logger.warning("dropping broken few-shot example %r: %s", question, exc)
    store.index(schemas, verified)
    stats = {"tables": len(schemas), "examples": len(verified), "dropped_examples": len(candidates) - len(verified)}
    logger.info("indexed database", extra={"fields": stats})
    return stats


@dataclass
class Services:
    settings: Settings
    db: Database
    embedder: object
    store: VectorStore
    llm: LLM
    agent: TextToSQLAgent
    cache: TTLCache
    audit: AuditLog

    def switch_database(self, path: str) -> dict:
        """Point the agent at another SQLite file and re-index (used by the demo UI)."""
        self.db = make_database(self.settings, path)
        stats = index_database(self.db, self.store, self.settings)
        self.agent = TextToSQLAgent(self.db, self.store, self.llm, self.settings)
        self.cache.clear()
        return stats

    def close(self) -> None:
        self.store.close()
        self.audit.close()


def build_services(settings: Settings, *, embedder=None, llm: LLM | None = None) -> Services:
    if not Path(settings.db_path).exists() and settings.seed_sample_db:
        logger.info("seeding sample database at %s", settings.db_path)
        seed(settings.db_path)
    db = make_database(settings)
    embedder = embedder or Embedder(settings.embed_model)
    store = VectorStore(settings, embedder)
    if settings.auto_index:
        index_database(db, store, settings)
    llm = llm or GroqLLM(settings.groq_api_key, settings.groq_model, settings.llm_timeout_s,
                         settings.llm_max_retries)
    return Services(
        settings=settings, db=db, embedder=embedder, store=store, llm=llm,
        agent=TextToSQLAgent(db, store, llm, settings),
        cache=TTLCache(settings.cache_size, settings.cache_ttl_s),
        audit=AuditLog(settings.audit_log_path),
    )
