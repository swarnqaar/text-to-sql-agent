import hashlib
import math

import pytest

from source.txt2sql.config import Settings
from source.txt2sql.seed import seed
#from source.txt2sql.services import build_services


class FakeEmbedder:
    """Deterministic bag-of-words hashing embedder: no model download needed."""
    dim = 384

    def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in t.lower().split():
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1
            norm = math.sqrt(sum(x * x for x in v)) or 1
            out.append([x / norm for x in v])
        return out


class ScriptedLLM:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def complete(self, messages, max_tokens=2048):
        self.calls.append(list(messages))
        if not self.replies:
            raise AssertionError("LLM called more often than scripted")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None, app_env="test", db_path=str(tmp_path / "shop.db"), qdrant_path=str(tmp_path / "q"),
        audit_log_path=str(tmp_path / "audit.jsonl"), api_keys="test-key", rate_limit_per_min=100,
        groq_api_key="x", cache_ttl_s=60, schema_top_k=3,
    )

"""
@pytest.fixture
def make_services(settings):
    created = []

    def _make(replies=(), **overrides):
        s = settings.model_copy(update=overrides)
        seed(s.db_path)
        svc = build_services(s, embedder=FakeEmbedder(), llm=ScriptedLLM(replies))
        created.append(svc)
        return svc

    yield _make
    for svc in created:
        svc.close()
"""