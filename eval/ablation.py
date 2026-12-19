"""Ablation study and hyperparameter sweep on the golden set (offline, about 10 seconds).

Answers "does each component earn its place, and why these settings?":

  1. Retriever ablation   BM25 only, dense only, hybrid without reranking, full pipeline
  2. Chunk size sweep     CHUNK_WORDS in 40 / 60 / 90 / 150 / 250
  3. Top-k sweep          TOP_K in 2 / 3 / 4 / 6 / 8
  4. Model comparison     offline defaults vs MiniLM embeddings and a cross-encoder reranker
                          (runs only when requirements-optional.txt is installed)
  5. Refusal check        out-of-scope questions must get "I couldn't find..." (no hallucinated answer)

Two question sets are scored: the 18-question golden set (everyday wording) and the
17-question challenge set (paraphrases and terse exact-token queries, eval/challenge.jsonl).

Every configuration also re-runs the ACL leakage check (all users x all golden questions).

    python -m eval.ablation            # prints Markdown tables, writes eval/results/ablation.json
"""
from __future__ import annotations

import json
import statistics
import tempfile
from dataclasses import replace
from functools import cache
from pathlib import Path

from app.config import Settings
from app.governance.acl import can_access
from app.rag import NO_ACCESS_OR_NO_DATA, RoleRAG
from app.retrieval.embeddings import HashingEmbedder, build_embedder
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.reranker import LexicalReranker, build_reranker
from eval.common import EVAL_DIR, USERS, load_challenge, load_golden
from eval.evaluate import context_precision, context_recall

OUT_OF_SCOPE = [
    ("intern", "What is the company parking policy for visitors?"),
    ("engineer", "Which Kubernetes version does the data team run?"),
    ("hr", "What will the share price be next quarter?"),
    ("finance", "Who won the office cricket tournament?"),
    ("admin", "What is the recipe served in the cafeteria on Fridays?"),
    ("intern", "How do I book a meeting room in the Berlin office?"),
]

RETRIEVERS = {
    "BM25 only (+ rerank)": {"use_bm25": True, "use_dense": False, "rerank": True},
    "Dense only (+ rerank)": {"use_bm25": False, "use_dense": True, "rerank": True},
    "BM25 + dense, RRF, no rerank": {"use_bm25": True, "use_dense": True, "rerank": False},
    "**Full: BM25 + dense, RRF, rerank**": {"use_bm25": True, "use_dense": True, "rerank": True},
}


def score_set(rag: RoleRAG, samples: list[dict]) -> dict:
    precision, recall, hit1, mrr, answered = [], [], [], [], []
    for s in samples:
        ans = rag.answer(s["question"], USERS[s["user"]])
        doc_ids = [r.chunk.doc_id for r in ans.retrieved]
        rel = set(s["reference_doc_ids"])
        precision.append(context_precision(doc_ids, rel))
        recall.append(context_recall(doc_ids, rel))
        hit1.append(float(bool(doc_ids) and doc_ids[0] in rel))
        first = next((k for k, d in enumerate(doc_ids, start=1) if d in rel), None)
        mrr.append(1 / first if first else 0.0)
        answered.append(float(bool(ans.citations) and not ans.blocked))
    return {
        "context_precision": round(statistics.mean(precision), 3),
        "context_recall": round(statistics.mean(recall), 3),
        "hit_at_1": round(statistics.mean(hit1), 3),
        "mrr": round(statistics.mean(mrr), 3),
        "answer_rate": round(statistics.mean(answered), 3),
    }


def evaluate(rag: RoleRAG) -> dict:
    golden = load_golden()
    challenge = score_set(rag, load_challenge())
    refused = [rag.answer(q, USERS[u]).answer == NO_ACCESS_OR_NO_DATA for u, q in OUT_OF_SCOPE]
    leaks = sum(not can_access(user, r.chunk.allowed_roles)
                for s in golden for user in USERS.values() for r in rag.search(s["question"], user))
    return {
        "golden": score_set(rag, golden),
        "challenge": challenge,
        "refusal_rate": round(sum(refused) / len(refused), 3),
        "acl_leakage": leaks,
    }


def build(tmp: Path, **overrides) -> RoleRAG:
    settings = replace(Settings(audit_log=tmp / "audit.jsonl"), **overrides)
    return RoleRAG(settings)


def with_retriever(rag: RoleRAG, use_bm25: bool, use_dense: bool, rerank: bool) -> RoleRAG:
    rag.retriever = HybridRetriever(rag.chunks, HashingEmbedder(), LexicalReranker() if rerank else None,
                                    use_bm25=use_bm25, use_dense=use_dense)
    return rag


MODELS = {  # (embedder, reranker)
    "**hashing + lexical** (offline default)": ("hashing", "lexical"),
    "MiniLM + lexical": ("sentence-transformers", "lexical"),
    "hashing + cross-encoder": ("hashing", "cross-encoder"),
    "MiniLM + cross-encoder": ("sentence-transformers", "cross-encoder"),
}


@cache
def _embedder(kind: str, model_name: str):
    return build_embedder(kind, model_name)  # each pretrained model is loaded once


@cache
def _reranker(kind: str, model_name: str):
    return build_reranker(kind, model_name)


def with_models(rag: RoleRAG, embedder: str, reranker: str) -> RoleRAG:
    s = rag.settings
    rag.retriever = HybridRetriever(rag.chunks, _embedder(embedder, s.st_model), _reranker(reranker, s.ce_model))
    return rag


def optional_models_installed() -> bool:
    try:
        import sentence_transformers  # noqa: F401
    except ImportError:
        return False
    return True


COLUMNS = [  # (header, getter)
    ("golden precision", lambda m: m["golden"]["context_precision"]),
    ("golden answered", lambda m: m["golden"]["answer_rate"]),
    ("challenge precision", lambda m: m["challenge"]["context_precision"]),
    ("challenge recall", lambda m: m["challenge"]["context_recall"]),
    ("challenge hit@1", lambda m: m["challenge"]["hit_at_1"]),
    ("challenge MRR", lambda m: m["challenge"]["mrr"]),
    ("challenge answered", lambda m: m["challenge"]["answer_rate"]),
    ("out-of-scope refused", lambda m: m["refusal_rate"]),
    ("ACL leaks", lambda m: m["acl_leakage"]),
]


def table(title: str, label: str, rows: dict[str, dict]) -> str:
    head = f"| {label} | " + " | ".join(h for h, _ in COLUMNS) + " |"
    sep = "|---|" + "---:|" * len(COLUMNS)
    body = [f"| {name} | " + " | ".join(str(get(m)) for _, get in COLUMNS) + " |" for name, m in rows.items()]
    return "\n".join([f"**{title}**", "", head, sep, *body, ""])


def main() -> None:
    results: dict[str, dict] = {"retriever": {}, "chunk_words": {}, "top_k": {}, "models": {}}
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        for name, cfg in RETRIEVERS.items():
            results["retriever"][name] = evaluate(with_retriever(build(tmp), **cfg))
        for words in (40, 60, 90, 150, 250):
            key = f"**{words}** (default)" if words == 90 else str(words)
            results["chunk_words"][key] = evaluate(build(tmp, chunk_words=words))
        for k in (2, 3, 4, 6, 8):
            key = f"**{k}** (default)" if k == 4 else str(k)
            results["top_k"][key] = evaluate(build(tmp, top_k=k, candidates=max(20, k)))
        if optional_models_installed():
            for name, (embedder, reranker) in MODELS.items():
                results["models"][name] = evaluate(with_models(build(tmp), embedder, reranker))

    out = EVAL_DIR / "results" / "ablation.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2))
    print(table("1. Retriever ablation (CHUNK_WORDS=90, TOP_K=4)", "Retriever", results["retriever"]))
    print(table("2. Chunk size (full pipeline, TOP_K=4)", "CHUNK_WORDS", results["chunk_words"]))
    print(table("3. Top-k (full pipeline, CHUNK_WORDS=90)", "TOP_K", results["top_k"]))
    if results["models"]:
        print(table("4. Models (full pipeline, extractive generator)", "Embedder + reranker", results["models"]))
    else:
        print("4. Model comparison skipped: pip install -r requirements-optional.txt to run it.\n")
    print(f"Written to {out.relative_to(EVAL_DIR.parent)}")
    if any(m["acl_leakage"] for group in results.values() for m in group.values()):
        raise SystemExit("ACL LEAKAGE DETECTED in at least one configuration")


if __name__ == "__main__":
    main()
