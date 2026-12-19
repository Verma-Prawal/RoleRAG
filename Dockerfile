# syntax=docker/dockerfile:1
# Multi-stage build: dependencies are compiled into a venv in the builder stage, and only
# that venv plus the app is copied into a slim, non-root runtime image.
#
#   docker build -t rolerag .
#   docker build --build-arg INSTALL_OPTIONAL=true -t rolerag:full .   # + sentence-transformers, openai

ARG PYTHON_VERSION=3.12

FROM python:${PYTHON_VERSION}-slim AS builder
ARG INSTALL_OPTIONAL=false
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt requirements-optional.txt ./
RUN pip install -r requirements.txt \
    && if [ "$INSTALL_OPTIONAL" = "true" ]; then pip install -r requirements-optional.txt; fi

FROM python:${PYTHON_VERSION}-slim AS runtime
LABEL org.opencontainers.image.title="rolerag" \
      org.opencontainers.image.description="RoleRAG: role-aware enterprise RAG with hybrid retrieval, PII redaction, citations and guardrails"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    AUDIT_LOG=/app/logs/audit.jsonl
WORKDIR /app
RUN useradd --create-home --uid 10001 appuser && mkdir -p logs && chown appuser logs
COPY --from=builder /opt/venv /opt/venv
COPY app ./app
COPY data ./data
USER appuser
EXPOSE 8000
# slim has no curl: use the Python stdlib for the container health check
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
