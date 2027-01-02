"""Command-line entry point for local database setup and agent operation."""
from __future__ import annotations

import argparse
import sys

from .config import get_settings
from .embeddings import Embedder
from .logging_setup import setup_logging
from .seed import seed
from .services import build_services, index_database, make_database
from .store import VectorStore


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="t2sql")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="create the sample e-commerce database")
    commands.add_parser("index", help="index the configured database schema and examples")
    ask_parser = commands.add_parser("ask", help="ask a question about the configured database")
    ask_parser.add_argument("question", nargs="+")
    commands.add_parser("serve", help="start the FastAPI service")
    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "seed":
        print(seed(settings.db_path))
        return

    if args.command == "index":
        db = make_database(settings)
        store = VectorStore(settings, Embedder(settings.embed_model))
        try:
            print(index_database(db, store, settings))
        finally:
            store.close()
        return

    if args.command == "ask":
        services = build_services(settings)
        try:
            result = services.agent.run(" ".join(args.question))
            print(result.answer)
            if result.sql:
                print(f"\nSQL:\n{result.sql}")
            if not result.ok:
                sys.exit(1)
        finally:
            services.close()
        return

    problems = settings.runtime_problems()
    if problems:
        parser.error("; ".join(problems))
    setup_logging(settings.log_level, settings.log_json)
    import uvicorn

    uvicorn.run(
        "txt2sql.api:app_factory",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
        workers=settings.api_workers,
    )
