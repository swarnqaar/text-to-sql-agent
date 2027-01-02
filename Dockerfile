# syntax=docker/dockerfile:1
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf \
    DB_PATH=/data/ecommerce.db QDRANT_PATH=/data/qdrant AUDIT_LOG_PATH=/data/audit.jsonl \
    API_HOST=0.0.0.0 API_PORT=8000

WORKDIR /app

# CPU-only torch keeps the image ~1 GB smaller than the default CUDA build.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY pyproject.toml readme.md ./
COPY source ./source
COPY ui ./ui
RUN pip install --no-deps .

# Bake the embedding model into the image so containers start without internet access.
RUN python -c "from sentence_transformers import SentenceTransformer as S; S('sentence-transformers/all-MiniLM-L6-v2')"

RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown -R app /data /opt/hf
USER app
VOLUME /data
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["t2sql", "serve"]
