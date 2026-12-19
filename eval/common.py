"""Shared helpers for the evaluation scripts."""
from __future__ import annotations

import json
from pathlib import Path

from app.models import User

EVAL_DIR = Path(__file__).parent

USERS = {
    "intern": User(username="dev.intern", roles=["employee"]),
    "engineer": User(username="alice.engineer", roles=["employee", "engineer"]),
    "hr": User(username="bob.hr", roles=["employee", "hr"]),
    "finance": User(username="carol.finance", roles=["employee", "finance"]),
    "admin": User(username="erin.admin", roles=["employee", "admin"]),
}


def load_jsonl(name: str) -> list[dict]:
    """Load an evaluation set; a malformed line is reported with its file and line number."""
    path = EVAL_DIR / name
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path.name}:{n}: invalid JSON ({exc.msg})") from exc
    return rows


def load_golden() -> list[dict]:
    """18 everyday questions across all sources and roles (the regression set)."""
    return load_jsonl("golden.jsonl")


def load_challenge() -> list[dict]:
    """17 harder questions: paraphrases with little word overlap, and terse exact-token queries."""
    return load_jsonl("challenge.jsonl")
