# Text-to-SQL AI Agent

A lightweight, fully local-first Text-to-SQL agent: **Groq** (LLM) + **Qdrant local mode** (schema & few-shot RAG)
+ **sentence-transformers** (embeddings) + **SQLite** + **Streamlit**. No Docker, no cloud vector DB.

## Quickstart

```bash
# 1. Install (Python 3.11+)
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Configure: get a free key at https://console.groq.com/keys
cp .env.example .env                                   # then paste GROQ_API_KEY

# 3. Create the sample e-commerce DB and index it into Qdrant
python seed_db.py
python indexer.py

# 4. Launch the UI
streamlit run app.py
```

**Shortcut:** after step 2, `python run.py` seeds the DB if needed and launches the UI in one command.
Verify the install offline (no API key needed) with `python selftest.py`.

The first indexing run downloads `all-MiniLM-L6-v2` (~90 MB) once. Try: *"Who are our top 5 customers by spend?"*

## How it works

| Step | Where | What happens |
|------|-------|--------------|
| 1. Retrieve | `agent.py` | Question is embedded; top-K table schemas (+ FK-linked tables) and top-3 similar SQL examples come from Qdrant |
| 2. Generate | `agent.py` | Groq gets only the retrieved DDL, sample rows and examples and returns a single `SELECT` |
| 3. Validate & execute | `agent.py` | Safety guard (SELECT/WITH only, one statement, blocks `DROP/DELETE/UPDATE/INSERT/ALTER/ATTACH/...`), then runs on a **read-only** SQLite connection. On error, the SQL + error go back to Groq, up to **2 retries** |
| 4. Answer | `agent.py` | Question + SQL + rows are summarized into plain English |

`indexer.py` fills two Qdrant collections (`table_schemas`, `few_shot_examples`) in `./qdrant_data`.

## Using your own data

Upload a `.db`/`.sqlite` file or one or more `.csv` files in the sidebar (each CSV becomes a table). The schema is
re-indexed automatically; the e-commerce few-shot examples are only used with the sample database.

## Notes

- Switch models via `GROQ_MODEL` in `.env` (e.g. `qwen/qwen3-32b`); `<think>` blocks are stripped automatically.
- Local Qdrant allows one process at a time: stop Streamlit before running `python indexer.py` by hand
  (the app indexes by itself, so you can also skip step 3 and just run the app).
- The index is shared per server process, so this setup is meant for a single user, not multi-user hosting.
- CLI test without the UI: `python agent.py "How many orders were cancelled?"`



## Docker

- Docker is optional. A `Dockerfile` and `docker-compose.yml` are included for containerized runs.
- Start with Docker: `docker compose up --build`

## Project layout

- `source/txt2sql/`: core package (LLM, embeddings, vector store, safety checks, database access, services)
- `ui/app.py`: Streamlit UI
- `tests/`: pytest suite (agent, API, database, golden and safety tests)

## Installation notes

- Install pinned dependencies with `pip install -r requirements.txt`.
- For development, install the package in editable mode: `pip install -e ".[all]"`.
- The first install is slow on Windows because PyTorch is large.
- Windows activation: `.venv\Scripts\activate`

## Configuration

- All settings come from environment variables or a `.env` file (copy `.env.example`).
- `GROQ_API_KEY` is required. The app will not start without it.
- `GROQ_MODEL` defaults to `openai/gpt-oss-120b`.
- `DB_PATH` sets the SQLite database (default `data/ecommerce.db`).
- `ALLOWED_TABLES`: comma-separated list of tables the agent may query (default: all).
- `BLOCKED_COLUMNS`: comma-separated `table.column` pairs hidden from the LLM and from queries.
- `MAX_ROWS` (default 500) and `QUERY_TIMEOUT_S` (default 10) limit query results and runtime.
- `SQL_MAX_RETRIES` (default 2) sets how many times the agent tries to fix a failed query.
- `QDRANT_PATH` uses local Qdrant; set `QDRANT_URL` to use a remote Qdrant server instead.

## Security

- Queries run on a read-only SQLite connection.
- Only a single `SELECT`/`WITH` statement is allowed; write and admin statements are rejected.
- Questions longer than `MAX_QUESTION_CHARS` (default 500) are rejected.
- API access is protected by `API_KEYS`, with rate limiting (`RATE_LIMIT_PER_MIN`, default 30).
- Every request is recorded in the audit log