"""Append-only JSONL audit trail: who asked what, which documents were used, what was blocked.

The question is PII-redacted before it is written, so the audit log does not become
a new store of personal data.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.governance.pii import redact
from app.models import Answer, User

_lock = threading.Lock()


class AuditLog:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, user: User, answer: Answer) -> None:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "user": user.username,
            "roles": user.roles,
            "question": redact(answer.question).text,
            "blocked": answer.blocked,
            "block_reason": answer.block_reason,
            "retrieved_doc_ids": sorted({r.chunk.doc_id for r in answer.retrieved}),
            "cited_doc_ids": sorted({c.doc_id for c in answer.citations}),
            "grounding_score": answer.grounding_score,
        }
        with _lock, self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
