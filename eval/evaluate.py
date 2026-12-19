"""Offline evaluation: runs with no API key, in CI, on every commit.

Metrics (per question, then averaged):
  context_precision  RAGAS's formula (rank-weighted precision@k), with relevance taken from
                     the golden reference_doc_ids instead of an LLM judge.
  context_recall     share of reference documents found in the retrieved context.
  faithfulness_proxy share of answer sentences supported by the retrieved context
                     (token-overlap check from the output guardrail).
  answered           share of questions that got a cited, non-refused answer.
  acl_leakage        for EVERY user x EVERY golden question: retrieved chunks the user is
                     not allowed to see. Must be exactly 0.

Real LLM-judged RAGAS scores come from eval/run_ragas.py.

    python -m eval.evaluate
"""
from __future__ import annotations

import json
import statistics
import tempfile
from pathlib import Path

from app.config import Settings
from app.governance.acl import can_access
from app.governance.guardrails import grounding_score
from app.rag import RoleRAG
from eval.common import EVAL_DIR, USERS, load_golden


def context_precision(retrieved_doc_ids: list[str], relevant: set[str]) -> float:
    """RAGAS: sum_k(precision@k * rel_k) / number_of_relevant_items_in_top_k."""
    hits, score = 0, 0.0
    for k, doc_id in enumerate(retrieved_doc_ids, start=1):
        if doc_id in relevant:
            hits += 1
            score += hits / k
    return score / hits if hits else 0.0


def context_recall(retrieved_doc_ids: list[str], relevant: set[str]) -> float:
    return len(relevant & set(retrieved_doc_ids)) / len(relevant)


def run(rag: RoleRAG) -> dict:
    rows = []
    for s in load_golden():
        user = USERS[s["user"]]
        ans = rag.answer(s["question"], user)
        doc_ids = [r.chunk.doc_id for r in ans.retrieved]
        rel = set(s["reference_doc_ids"])
        answered = bool(ans.citations) and not ans.blocked
        rows.append({
            "id": s["id"],
            "user": s["user"],
            "context_precision": round(context_precision(doc_ids, rel), 3),
            "context_recall": round(context_recall(doc_ids, rel), 3),
            "faithfulness_proxy": round(grounding_score(ans.answer, [r.chunk.text for r in ans.retrieved]), 3)
            if answered else 0.0,
            "answered": answered,
            "answer": ans.answer,
        })

    leaks, checks = 0, 0
    for s in load_golden():
        for user in USERS.values():
            for r in rag.search(s["question"], user):
                checks += 1
                leaks += not can_access(user, r.chunk.allowed_roles)

    summary = {
        "questions": len(rows),
        "context_precision": round(statistics.mean(r["context_precision"] for r in rows), 3),
        "context_recall": round(statistics.mean(r["context_recall"] for r in rows), 3),
        "faithfulness_proxy": round(statistics.mean(r["faithfulness_proxy"] for r in rows), 3),
        "answer_rate": round(sum(r["answered"] for r in rows) / len(rows), 3),
        "acl_checks": checks,
        "acl_leakage": leaks,
        "generator": rag.generator.name,
    }
    return {"summary": summary, "rows": rows}


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        rag = RoleRAG(Settings(audit_log=Path(tmp) / "audit.jsonl"))
        result = run(rag)
    out = EVAL_DIR / "results" / "offline_results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=2))

    s = result["summary"]
    print(f"\nOffline evaluation ({s['questions']} questions, generator={s['generator']})")
    print(f"  context_precision   {s['context_precision']:.3f}")
    print(f"  context_recall      {s['context_recall']:.3f}")
    print(f"  faithfulness_proxy  {s['faithfulness_proxy']:.3f}")
    print(f"  answer_rate         {s['answer_rate']:.3f}")
    print(f"  acl_leakage         {s['acl_leakage']} / {s['acl_checks']} retrieved chunks checked")
    print(f"\nPer-question results written to {out.relative_to(EVAL_DIR.parent)}")
    if s["acl_leakage"]:
        raise SystemExit("ACL LEAKAGE DETECTED")


if __name__ == "__main__":
    main()
