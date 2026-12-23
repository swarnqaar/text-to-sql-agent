"""Streamlit front-end.

- API mode:   set API_URL (and API_KEY) -> talks to the production FastAPI service.
- Local mode: no API_URL -> runs the agent in-process (single-user demo, supports file upload).
"""
from __future__ import annotations

import os
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Text-to-SQL Agent", page_icon="🧠", layout="wide")

API_URL = os.getenv("API_URL", "").rstrip("/")
API_KEY = os.getenv("API_KEY", "")
UPLOAD_DIR = Path("data/uploads")
EXAMPLE_QUESTIONS = [
    "What are the top 5 products by revenue?",
    "Monthly revenue in 2025",
    "Which customers have never ordered?",
    "Average order value by country",
]


class RemoteBackend:
    local = False

    def __init__(self):
        self.label = API_URL
        self.http = httpx.Client(base_url=API_URL, headers={"X-API-Key": API_KEY}, timeout=120)

    def _check(self, r: httpx.Response) -> dict:
        if r.status_code >= 400:
            is_json = r.headers.get("content-type", "").startswith("application/json")
            detail = r.json().get("detail", r.text) if is_json else r.text
            raise RuntimeError(f"API error {r.status_code}: {detail}")
        return r.json()

    def schema(self) -> list[dict]:
        return self._check(self.http.get("/v1/schema"))["tables"]

    def ask(self, question: str) -> dict:
        return self._check(self.http.post("/v1/query", json={"question": question}))


class LocalBackend:
    local = True

    def __init__(self, svc):
        self.svc, self.label = svc, "in-process"

    def schema(self) -> list[dict]:
        return [{k: t[k] for k in ("table", "columns", "references", "row_count")} for t in self.svc.db.schema()]

    def ask(self, question: str) -> dict:
        return self.svc.agent.run(question).to_dict()


@st.cache_resource
def get_backend():
    if API_URL:
        return RemoteBackend()
    from source.txt2sql.config import get_settings
    #from source.txt2sql.logging_setup import setup_logging
    from source.txt2sql.services import build_services
'''
    settings = get_settings()
    setup_logging(settings.log_level, json_logs=False)
    settings.seed_sample_db = True
    return LocalBackend(build_services(settings))
'''

def load_upload(backend: LocalBackend, files) -> None:
    from source.txt2sql.db import csv_files_to_db

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = UPLOAD_DIR / "uploaded.db"
    dbs = [f for f in files if f.name.lower().endswith((".db", ".sqlite", ".sqlite3"))]
    if dbs:
        target.write_bytes(dbs[0].getvalue())
    else:
        csv_files_to_db({f.name: f.getvalue() for f in files}, str(target))
    backend.svc.switch_database(str(target))


def render_assistant(msg: dict) -> None:
    st.markdown(msg["answer"])
    if msg.get("sql"):
        with st.expander("Generated SQL"):
            st.code(msg["sql"], language="sql")
    if msg.get("rows"):
        st.dataframe(pd.DataFrame(msg["rows"], columns=msg["columns"]), use_container_width=True)
        if msg.get("truncated"):
            st.caption("Result truncated.")
    attempts = msg.get("attempts", [])
    if len(attempts) > 1:
        with st.expander(f"Self-correction log ({len(attempts)} attempts)"):
            for i, a in enumerate(attempts, 1):
                st.markdown(f"**Attempt {i}**: {'✅ ok' if not a['error'] else '❌ ' + a['error']}")
                st.code(a["sql"], language="sql")
    meta = []
    if msg.get("tables"):
        meta.append("Tables: " + ", ".join(msg["tables"]))
    if msg.get("latency_ms"):
        meta.append(f"{msg['latency_ms'] / 1000:.1f}s" + (" (cached)" if msg.get("cached") else ""))
    if meta:
        st.caption(" · ".join(meta))


ss = st.session_state
ss.setdefault("messages", [])
ss.setdefault("pending", None)

try:
    backend = get_backend()
except Exception as exc:  # bad config, missing key, Qdrant down...
    st.error(f"Startup failed: {exc}")
    st.stop()

with st.sidebar:
    st.title("🧠 Text-to-SQL Agent")
    st.caption(f"Backend: `{backend.label}`")
    if backend.local:
        st.subheader("Data source")
        files = st.file_uploader("Upload .db/.sqlite or .csv", type=["db", "sqlite", "sqlite3", "csv"],
                                 accept_multiple_files=True)
        if st.button("Load uploaded data", disabled=not files, use_container_width=True):
            try:
                with st.spinner("Indexing..."):
                    load_upload(backend, files)
                ss.messages = []
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not load file: {exc}")
        if st.button("Use sample e-commerce DB", use_container_width=True):
            from source.txt2sql.config import get_settings
            backend.svc.switch_database(get_settings().db_path)
            ss.messages = []
    st.subheader("Schema")
    try:
        for t in backend.schema():
            with st.expander(f"{t['table']} · {t['row_count']:,} rows"):
                st.markdown("\n".join(
                    f"- **{c['name']}** `{c['type'] or 'ANY'}`{' 🔑' if c['pk'] else ''}" for c in t["columns"]))
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not load schema: {exc}")
    if st.button("Clear chat", use_container_width=True):
        ss.messages = []

st.header("Ask your data anything")
if not ss.messages:
    cols = st.columns(len(EXAMPLE_QUESTIONS))
    for col, q in zip(cols, EXAMPLE_QUESTIONS, strict=False):
        if col.button(q, use_container_width=True):
            ss.pending = q

for m in ss.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"]) if m["role"] == "user" else render_assistant(m)

prompt = st.chat_input("Ask a question about your data...")
if not prompt and ss.pending:
    prompt, ss.pending = ss.pending, None

if prompt:
    ss.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Retrieving schema, writing SQL, running it..."):
                msg = backend.ask(prompt)
        except Exception as exc:  # noqa: BLE001
            msg = {"answer": f"⚠️ {exc}"}
        render_assistant(msg)
    ss.messages.append({"role": "assistant", **msg})
