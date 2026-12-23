"""Append-only JSONL audit trail with size-based rotation."""
from __future__ import annotations

import json
import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path


class AuditLog:
    """Records who asked what, which SQL ran and the outcome. Contains question text: protect the file."""

    def __init__(self, path: str):
        self._logger = None
        if not path:
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._logger = logging.getLogger(f"t2sql.audit.{id(self)}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        self._handler = RotatingFileHandler(path, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        self._handler.setFormatter(logging.Formatter("%(message)s"))
        self._logger.addHandler(self._handler)

    def record(self, **event) -> None:
        if self._logger:
            event["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            self._logger.info(json.dumps(event, default=str))

    def close(self) -> None:
        if self._logger:
            self._logger.removeHandler(self._handler)
            self._handler.close()
