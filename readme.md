# Text-to-SQL Agent (production edition)

Ask questions about a SQLite database in plain English. A self-correcting agent retrieves the relevant
schema and similar verified examples from **Qdrant**, writes SQL with **Groq**, runs it through layered safety
checks, and explains the result. Ships as a **FastAPI service** with auth, rate limiting, caching, audit logs and
metrics, plus a **Streamlit** UI, tests, an accuracy eval, Docker and CI. All components are free / open source.

```
question ─► FastAPI (auth · rate limit · cache · audit · metrics)
              └► Agent
                   1 retrieve  Qdrant: top-K table DDL (+FK tables) and top-3 verified SQL examples
                   2 generate  Groq: one read-only SELECT
                   3 execute   validate_sql ─► read-only SQLite + authorizer + timeout + row cap
                               └─ on error: send error back to Groq, up to 2 retries
                   4 answer    Groq: short natural-language summary of the rows
```

## Quickstart (local, no Docker)

```bash
python -m venv .venv && source .venv/bin/activate     # Python 3.11+
make install                                          # pip install -e ".[all]"
cp .env.example .env                                  # add GROQ_API_KEY (free: console.groq.com/keys)
t2sql seed && t2sql index                             # sample DB + vector index (downloads MiniLM once)
make run-api                                          # API on :8000   (or: make run-ui for the Streamlit demo)
```

```bash
curl -s localhost:8000/v1/query -H 'Content-Type: application/json' -H 'X-API-Key: <key>' \
     -d '{"question": "What are the top 5 products by revenue?"}'
```
`API_KEYS` is optional in dev (auth off); it is **required** when `APP_ENV=prod`. Interactive docs: `/docs` (dev only).
Terminal usage: `t2sql ask "How many orders were cancelled?"`.

## Production deployment (Docker)

```bash
cp .env.example .env     # set GROQ_API_KEY and API_KEYS=<long random key>; optionally UI_API_KEY=<same key>
docker compose up --build -d
```
Starts the API (:8000), Qdrant server, and the UI (:8501, talks to the API). The image is non-root, has a health
check, CPU-only torch, and the embedding model baked in. To use your own database mount it at `/data`, set
`DB_PATH`, and drop `SEED_SAMPLE_DB`. For several API replicas: set `API_WORKERS`/scale `api`, run the one-off
`docker compose --profile tools run --rm indexer`, and set `AUTO_INDEX=false` on the API.

## API

| Endpoint | Auth | Purpose |
|---|---|---|
| `POST /v1/query` | key | `{"question": "..."}` → answer, SQL, columns/rows, attempts, cached flag, latency, request id |
| `GET /v1/schema` | key | Visible tables/columns (no sample data) |
| `GET /health` | – | Liveness |
| `GET /ready` | – | Readiness (index populated, DB readable); 503 otherwise |
| `GET /metrics` | – | Prometheus (restrict at your network edge) |

Status codes: 401 bad key · 422 invalid/too-long question · 429 rate limited (`Retry-After`) · 502 Groq unavailable ·
503 index not ready. A question the agent cannot turn into working SQL is a **200 with `success:false`** and the
attempt log. Every response carries `X-Request-ID` (send your own to correlate).

## Security model

Defense in depth, since the SQL comes from an LLM and the question from a user:
1. `validate_sql`: single `SELECT`/`WITH` only; blocks DROP/DELETE/UPDATE/INSERT/ALTER/ATTACH/PRAGMA/... (comments and string literals are masked first).
2. SQLite opened `mode=ro`, plus an **authorizer** that denies every non-read action and `load_extension`.
3. Optional `ALLOWED_TABLES` and `BLOCKED_COLUMNS=customers.email` enforced by that authorizer; blocked columns are also redacted from the sample rows shown to the LLM, and non-allowed tables are never indexed.
4. 10 s query timeout, 500-row cap, 500-char question limit, constant-time API-key check, per-caller rate limit, prompts that treat questions and result rows as data.

Limits to know: the LLM still sees table/column names and a few sample rows (use `BLOCKED_COLUMNS`/`ALLOWED_TABLES` for sensitive data); the audit log stores question text; the rate limiter and cache are per process.

## Configuration
Everything is an environment variable (see the annotated `.env.example`): model, limits, allow/block lists, Qdrant
local vs server, API keys, rate limit, CORS, cache, logging, audit path. Misconfiguration (missing Groq key, `prod`
without `API_KEYS`, multiple workers on local Qdrant) fails fast at startup.

## Operations
- **Logs:** JSON to stdout with `request_id`. **Audit:** `AUDIT_LOG_PATH` JSONL (rotating, 5×5 MB): who, question, SQL, outcome, latency.
- **Metrics:** `t2sql_http_requests_total`, `t2sql_queries_total{outcome}`, `t2sql_query_latency_seconds`, `t2sql_sql_attempts`.
- **Scaling:** local-mode Qdrant is single-process (`API_WORKERS=1`); use `QDRANT_URL` for more workers/replicas.
- **Few-shot examples:** bundled for the sample DB; for your own data provide `EXAMPLES_PATH` JSON. Examples are executed at index time and dropped (with a warning) if they fail.

## Quality
```bash
make test    # 45 offline tests: guard, authorizer, timeouts, retrieval, retry loop, auth, rate limit, cache, audit
make lint    # ruff
make eval    # execution accuracy on 12 golden questions with the real model (needs GROQ_API_KEY)
```
CI (`.github/workflows/ci.yml`) runs lint + tests on Python 3.11/3.12 and builds the Docker image.

## Layout
```
source/txt2sql/  config · safety · db · store · embeddings · llm · agent · services · api · cli · auth · cache · audit · metrics · seed · examples
ui/app.py   Streamlit (API mode via API_URL, or in-process demo with .db/.csv upload)
tests/      pytest suite    evals/  golden set + runner    Dockerfile · docker-compose.yml · Makefile
```

## License
MIT, see [LICENSE](LICENSE).
