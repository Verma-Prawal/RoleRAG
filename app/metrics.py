"""Prometheus metrics: HTTP golden signals plus RAG- and governance-specific signals.

Scraped from GET /metrics. Every label has a small, fixed set of values (route templates,
outcome names, guardrail reasons, role names), so cardinality stays bounded: the
question text and usernames are never used as labels.
"""
from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, Info, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

_LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)

# --- HTTP ---------------------------------------------------------------------------------
HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram("http_request_duration_seconds", "HTTP request latency", ["method", "route"],
                         buckets=_LATENCY_BUCKETS)
HTTP_IN_FLIGHT = Gauge("http_requests_in_flight", "HTTP requests currently being served")
AUTH_FAILURES = Counter("rag_auth_failures_total", "Requests rejected for a missing or invalid API key")

# --- RAG pipeline -------------------------------------------------------------------------
ANSWERS = Counter("rag_answers_total", "Answers by outcome (answered, no_answer, blocked_input, blocked_output)",
                  ["outcome", "generator"])
QUESTIONS_BY_ROLE = Counter("rag_questions_by_role_total", "Questions asked, counted once per role of the asker",
                            ["role"])
GUARDRAIL_BLOCKS = Counter("rag_guardrail_blocks_total", "Requests or answers blocked by a guardrail",
                           ["stage", "reason"])
STAGE_LATENCY = Histogram("rag_stage_duration_seconds", "Time spent in each pipeline stage", ["stage"],
                          buckets=_LATENCY_BUCKETS)
RETRIEVED_CHUNKS = Histogram("rag_retrieved_chunks", "Chunks returned by ACL-filtered retrieval per question",
                             buckets=(0, 1, 2, 3, 4, 6, 8, 12, 20))
GROUNDING = Histogram("rag_grounding_score", "Grounding score of answers that reached the output guard",
                      buckets=(0, 0.2, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0))
CITATIONS = Histogram("rag_citations_per_answer", "Citations attached to an answered question",
                      buckets=(0, 1, 2, 3, 4, 6))
OUTPUT_REDACTIONS = Counter("rag_output_pii_redactions_total", "PII spans redacted from generated answers")
GENERATOR_FALLBACKS = Counter("rag_generator_fallbacks_total", "LLM failures that fell back to extractive",
                              ["generator"])
ACL_INVARIANT_VIOLATIONS = Counter("rag_acl_invariant_violations_total",
                                   "Forbidden chunk reached the result set (must always be 0)")

# --- Index (set at startup) ---------------------------------------------------------------
INDEX_DOCUMENTS = Gauge("rag_index_documents", "Documents in the index", ["source"])
INDEX_CHUNKS = Gauge("rag_index_chunks", "Chunks in the index")
INGEST_REDACTIONS = Gauge("rag_ingestion_pii_redactions", "PII spans redacted at ingestion", ["type"])
BUILD_INFO = Info("rag_build", "Pipeline configuration")


@contextmanager
def timed(stage: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        STAGE_LATENCY.labels(stage).observe(time.perf_counter() - start)


def record_index(report, generator: str, embedder: str, reranker: str) -> None:
    INDEX_CHUNKS.set(report.chunks)
    for source, n in report.by_source.items():
        INDEX_DOCUMENTS.labels(source).set(n)
    for kind, n in report.redactions.items():
        INGEST_REDACTIONS.labels(kind).set(n)
    BUILD_INFO.info({"generator": generator, "embedder": embedder, "reranker": reranker})
    # Export zeros up front so dashboards and alerts show 0 rather than "No data" before the first event.
    GENERATOR_FALLBACKS.labels(generator)
    for outcome in ("answered", "no_answer", "blocked_input", "blocked_output"):
        ANSWERS.labels(outcome, generator)


def _route_template(request: Request) -> str:
    """Use the matched route ('/ask'), never the raw path, so unknown URLs can't explode cardinality."""
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


class PrometheusMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/metrics":
            return await call_next(request)
        method = request.method
        start = time.perf_counter()
        HTTP_IN_FLIGHT.inc()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            HTTP_IN_FLIGHT.dec()
            route = _route_template(request)
            HTTP_REQUESTS.labels(method, route, str(status)).inc()
            HTTP_LATENCY.labels(method, route).observe(time.perf_counter() - start)


def metrics_response() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
