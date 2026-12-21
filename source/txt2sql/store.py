"""Qdrant-backed schema + few-shot retrieval (local disk mode or Qdrant server)."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

logger = logging.getLogger(__name__)

SCHEMAS = "table_schemas"
EXAMPLES = "few_shot_examples"


def schema_document(s: dict) -> str:
    cols = ", ".join(c["name"] for c in s["columns"])
    return f"Table: {s['table']}\nColumns: {cols}\n{s['ddl']}"


class VectorStore:
    def __init__(self, settings, embedder):
        self.settings, self.embedder = settings, embedder
        self._lock = threading.Lock()
        self.client = self._connect()

    def _connect(self) -> QdrantClient:
        s = self.settings
        if not s.qdrant_url:
            Path(s.qdrant_path).mkdir(parents=True, exist_ok=True)
            return QdrantClient(path=s.qdrant_path)
        last: Exception | None = None
        for attempt in range(15):  # the server may still be starting (docker compose)
            try:
                client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None, timeout=10)
                client.get_collections()
                return client
            except Exception as exc:  # noqa: BLE001
                last = exc
                logger.warning("Qdrant not reachable (attempt %d/15): %s", attempt + 1, exc)
                time.sleep(2)
        raise RuntimeError(f"Cannot reach Qdrant at {s.qdrant_url}: {last}")

    def close(self) -> None:
        try:
            self.client.close()
        except Exception:  # noqa: BLE001
            pass

    def _recreate(self, name: str) -> None:
        if self.client.collection_exists(name):
            self.client.delete_collection(name)
        self.client.create_collection(
            name, vectors_config=VectorParams(size=self.embedder.dim, distance=Distance.COSINE))

    def index(self, schemas: list[dict], examples: list[tuple[str, str]]) -> None:
        with self._lock:
            self._recreate(SCHEMAS)
            vectors = self.embedder.embed([schema_document(s) for s in schemas])
            self.client.upsert(SCHEMAS, points=[
                PointStruct(id=i, vector=v, payload={k: s[k] for k in
                            ("table", "ddl", "sample", "row_count", "references")})
                for i, (s, v) in enumerate(zip(schemas, vectors, strict=False))
            ])
            self._recreate(EXAMPLES)
            if examples:
                vectors = self.embedder.embed([q for q, _ in examples])
                self.client.upsert(EXAMPLES, points=[
                    PointStruct(id=i, vector=v, payload={"question": q, "sql": sql})
                    for i, ((q, sql), v) in enumerate(zip(examples, vectors, strict=False))
                ])

    def ready(self) -> bool:
        try:
            return self.client.collection_exists(SCHEMAS) and self.client.count(SCHEMAS).count > 0
        except Exception:  # noqa: BLE001
            return False

    def retrieve(self, question: str, schema_k: int, example_k: int) -> tuple[list[dict], list[dict]]:
        vec = self.embedder.embed([question])[0]
        hits = self.client.query_points(SCHEMAS, query=vec, limit=schema_k).points
        schemas = [h.payload for h in hits]

        # Include FK-referenced tables so JOINs are always possible.
        missing = {r for s in schemas for r in s["references"]} - {s["table"] for s in schemas}
        if missing:
            points, _ = self.client.scroll(SCHEMAS, limit=1000, with_payload=True)
            schemas += [p.payload for p in points if p.payload["table"] in missing]

        examples: list[dict] = []
        if self.client.collection_exists(EXAMPLES):
            examples = [h.payload for h in
                        self.client.query_points(EXAMPLES, query=vec, limit=example_k).points]
        return schemas, examples
