"""Local sentence-transformers embeddings (lazy-loaded, thread-safe)."""
from __future__ import annotations

import threading


class Embedder:
    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        self.model_name = model_name
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                try:
                    from sentence_transformers import SentenceTransformer
                except ImportError as exc:
                    raise RuntimeError('Install embeddings support: pip install -e ".[embeddings]"') from exc
                self._model = SentenceTransformer(self.model_name)
        return self._model

    @property
    def dim(self) -> int:
        return self._load().get_sentence_embedding_dimension()

    def embed(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        with self._lock:  # encode() is not guaranteed re-entrant across threads
            return model.encode(texts, normalize_embeddings=True).tolist()
