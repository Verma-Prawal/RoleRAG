"""Ingestion: load -> redact PII -> chunk. Redaction happens before indexing, so personal
data never enters the index, the embeddings, the prompt or the logs."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app.governance.pii import redact
from app.ingestion.chunker import chunk_document
from app.ingestion.loaders import load_all
from app.models import Chunk, Document


@dataclass
class IngestionReport:
    documents: int
    chunks: int
    by_source: dict[str, int]
    redactions: dict[str, int]


def ingest(data_dir: Path, max_words: int = 90) -> tuple[list[Chunk], IngestionReport]:
    docs = load_all(data_dir)
    redactions: Counter = Counter()
    clean: list[Document] = []
    for d in docs:
        r = redact(d.text)
        redactions.update(r.counts)
        clean.append(d.model_copy(update={"text": r.text}))

    chunks = [c for d in clean for c in chunk_document(d, max_words)]
    report = IngestionReport(
        documents=len(clean),
        chunks=len(chunks),
        by_source=dict(Counter(d.source for d in clean)),
        redactions=dict(redactions),
    )
    return chunks, report
