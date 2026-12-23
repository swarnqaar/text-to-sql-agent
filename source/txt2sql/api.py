"""FastAPI service exposing the agent."""
from __future__ import annotations

import hashlib
import logging
import math
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from txt2sql import __version__, metrics
from txt2sql.auth import RateLimiter, key_is_valid
from txt2sql.config import ConfigError, get_settings
from txt2sql.llm import LLMError
from txt2sql.logging_setup import request_id_var, setup_logging
from txt2sql.services import Services, build_services

logger = logging.getLogger("txt2sql.api")


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000, examples=["What are the top 5 products by revenue?"])


class Attempt(BaseModel):
    sql: str
    error: str | None = None


class QueryResponse(BaseModel):
    question: str
    success: bool
    answer: str
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool
    attempts: list[Attempt]
    tables: list[str]
    error: str | None = None
    cached: bool = False
    latency_ms: float
    request_id: str


def authenticate(request: Request, x_api_key: str | None = Header(default=None)) -> str:
    """Validate the API key (if any are configured) and apply the rate limit. Returns a caller id."""
    keys = request.app.state.services.settings.api_key_list
    if keys:
        if not key_is_valid(x_api_key, keys):
            raise HTTPException(401, "Invalid or missing API key", headers={"WWW-Authenticate": "ApiKey"})
        caller = "key:" + hashlib.sha256(x_api_key.encode()).hexdigest()[:10]
    else:
        caller = "ip:" + (request.client.host if request.client else "unknown")
    wait = request.app.state.limiter.check(caller)
    if wait > 0:
        raise HTTPException(429, "Rate limit exceeded", headers={"Retry-After": str(math.ceil(wait))})
    return caller


def create_app(services: Services | None = None) -> FastAPI:
    settings = services.settings if services else get_settings()
    owns_services = services is None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if owns_services:
            setup_logging(settings.log_level, settings.log_json)
            problems = settings.runtime_problems()
            if problems:
                raise ConfigError("; ".join(problems))
            app.state.services = build_services(settings)
            logger.info("service ready", extra={"fields": {"model": settings.groq_model, "env": settings.app_env}})
        yield
        if owns_services:
            app.state.services.close()

    app = FastAPI(
        title="Text-to-SQL Agent", version=__version__, lifespan=lifespan,
        docs_url=None if settings.is_prod else "/docs", redoc_url=None,
        openapi_url=None if settings.is_prod else "/openapi.json",
    )
    if services:
        app.state.services = services
    app.state.limiter = RateLimiter(settings.rate_limit_per_min)

    if settings.cors_origin_list:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                           allow_methods=["GET", "POST"], allow_headers=["X-API-Key", "Content-Type", "X-Request-ID"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001
            logger.exception("unhandled error")
            response = JSONResponse({"detail": "Internal server error", "request_id": rid}, status_code=500)
        ms = (time.perf_counter() - start) * 1000
        route = getattr(request.scope.get("route"), "path", "unmatched")
        response.headers["X-Request-ID"] = rid
        metrics.HTTP_REQUESTS.labels(route, str(response.status_code)).inc()
        logger.info("request", extra={"fields": {
            "method": request.method, "path": request.url.path, "status": response.status_code,
            "duration_ms": round(ms, 1)}})
        request_id_var.reset(token)
        return response

    @app.get("/health", tags=["ops"])
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/ready", tags=["ops"])
    def ready(request: Request):
        svc: Services = request.app.state.services
        checks = {"index": svc.store.ready()}
        try:
            checks["database"] = svc.db.ping()
        except Exception:  # noqa: BLE001
            checks["database"] = False
        if not all(checks.values()):
            raise HTTPException(503, detail=checks)
        return {"status": "ready", **checks}

    @app.get("/metrics", tags=["ops"])
    def prometheus():
        return Response(metrics.generate_latest(), media_type=metrics.CONTENT_TYPE_LATEST)

    @app.get("/v1/schema", tags=["agent"])
    def schema(request: Request, _caller: str = Depends(authenticate)):
        tables = request.app.state.services.db.schema()
        return {"tables": [{k: t[k] for k in ("table", "columns", "references", "row_count")} for t in tables]}

    @app.post("/v1/query", response_model=QueryResponse, tags=["agent"])
    def query(body: QueryRequest, request: Request, caller: str = Depends(authenticate)):
        svc: Services = request.app.state.services
        rid = request_id_var.get()
        question = " ".join(body.question.split())
        if len(question) > svc.settings.max_question_chars:
            raise HTTPException(422, f"Question too long (max {svc.settings.max_question_chars} characters)")
        if not svc.store.ready():
            raise HTTPException(503, "Schema index is not ready")

        start = time.perf_counter()
        cache_key = f"{svc.db.fingerprint}|{question.lower()}"
        payload = svc.cache.get(cache_key)
        if payload:
            payload["cached"] = True
            payload["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
            metrics.QUERIES.labels("cached").inc()
        else:
            try:
                result = svc.agent.run(question)
            except LLMError as exc:
                metrics.QUERIES.labels("llm_error").inc()
                svc.audit.record(request_id=rid, caller=caller, question=question, success=False, error=str(exc))
                raise HTTPException(502, "The language model is unavailable, please retry shortly") from exc
            payload = result.to_dict()
            payload["cached"] = False
            metrics.QUERIES.labels("success" if result.ok else "failed").inc()
            metrics.QUERY_LATENCY.observe(result.latency_ms / 1000)
            metrics.SQL_ATTEMPTS.observe(len(result.attempts))
            if result.ok:
                svc.cache.set(cache_key, payload)

        svc.audit.record(
            request_id=rid, caller=caller, question=question, sql=payload["sql"], success=payload["success"],
            attempts=len(payload["attempts"]), rows=payload["row_count"], cached=payload["cached"],
            latency_ms=payload["latency_ms"], error=payload["error"])
        return QueryResponse(**payload, request_id=rid)

    return app


def app_factory() -> FastAPI:
    return create_app()
