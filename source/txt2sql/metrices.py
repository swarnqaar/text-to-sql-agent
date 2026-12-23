"""Prometheus metrics (exposed at /metrics)."""
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP_REQUESTS = Counter("txt2sql_http_requests_total", "HTTP requests", ["route", "status"])
QUERIES = Counter("txt2sql_queries_total", "Agent queries by outcome", ["outcome"])
QUERY_LATENCY = Histogram("txt2sql_query_latency_seconds", "End-to-end agent latency",
                          buckets=(0.5, 1, 2, 4, 8, 16, 32))
SQL_ATTEMPTS = Histogram("txt2sql_sql_attempts", "SQL generation attempts per query", buckets=(1, 2, 3, 4))

__all__ = ["CONTENT_TYPE_LATEST", "HTTP_REQUESTS", "QUERIES", "QUERY_LATENCY", "SQL_ATTEMPTS", "generate_latest"]
