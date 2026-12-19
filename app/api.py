"""HTTP API (FastAPI) and the demo web UI.

    uvicorn app.api:app --reload      ->  http://localhost:8000
"""
from __future__ import annotations

import logging
import os
import uuid
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from app import metrics
from app.auth import UserDirectory
from app.config import get_settings
from app.models import Answer, RetrievedChunk, User
from app.rag import RoleRAG

STATIC = Path(__file__).parent / "static"

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("rolerag.api")


@lru_cache
def get_rag() -> RoleRAG:
    return RoleRAG()


@lru_cache
def get_users() -> UserDirectory:
    return UserDirectory(get_settings().data_dir / "users.yaml")


def current_user(x_api_key: str | None = Header(default=None)) -> User:
    user = get_users().authenticate(x_api_key)
    if user is None:
        metrics.AUTH_FAILURES.inc()
        raise HTTPException(status_code=401, detail="Missing or invalid X-API-Key")
    return user


class AskRequest(BaseModel):
    # Hard transport limit (422 above it). The input guardrail applies the friendlier 1,000-char limit.
    question: str = Field(..., max_length=2000, examples=["How many days of annual leave do I get?"])


class SearchResponse(BaseModel):
    results: list[RetrievedChunk]


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Build the index before the first request. A bad setting or a broken data file
    # (ConfigError / LoaderError) stops startup here with a clear message: fail fast.
    rag = get_rag()
    log.info("index ready: %d documents, %d chunks, generator=%s",
             rag.ingestion_report.documents, rag.ingestion_report.chunks, rag.generator.name)
    yield


app = FastAPI(
    title="RoleRAG",
    version="1.0.0",
    description="Role-aware enterprise RAG: ACL-filtered hybrid retrieval, PII redaction, citations, guardrails.",
    lifespan=lifespan,
)
app.add_middleware(metrics.PrometheusMiddleware)


@app.middleware("http")
async def request_id(request: Request, call_next):
    """Tag every request with an ID (client-supplied or generated) that is echoed back and logged."""
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    request.state.request_id = rid
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    return response


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    """Last line of defence: log the full error server-side, return no internals to the client."""
    rid = getattr(request.state, "request_id", "-")
    log.exception("unhandled error on %s %s (request_id=%s)", request.method, request.url.path, rid)
    return JSONResponse(status_code=500, headers={"X-Request-ID": rid},
                        content={"detail": "Internal server error", "request_id": rid})


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health() -> dict:
    rag = get_rag()
    r = rag.ingestion_report
    return {"status": "ok", "documents": r.documents, "chunks": r.chunks, "by_source": r.by_source,
            "pii_redacted": r.redactions, "generator": rag.generator.name}


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics() -> Response:
    """Prometheus scrape endpoint (HTTP, pipeline-stage, guardrail and index metrics)."""
    return metrics.metrics_response()


@app.get("/demo-users")
def demo_users() -> list[dict]:
    return get_users().demo_accounts()


@app.get("/me")
def me(user: User = Depends(current_user)) -> User:
    return user


@app.post("/ask", response_model=Answer)
def ask(req: AskRequest, user: User = Depends(current_user)) -> Answer:
    return get_rag().answer(req.question, user)


@app.post("/search", response_model=SearchResponse)
def search(req: AskRequest, user: User = Depends(current_user)) -> SearchResponse:
    """Retrieval only (no LLM). Still ACL-filtered: useful for debugging relevance."""
    return SearchResponse(results=get_rag().search(req.question, user))
