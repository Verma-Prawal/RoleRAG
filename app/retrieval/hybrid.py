"""Hybrid retriever: ACL pre-filter -> BM25 + dense -> Reciprocal Rank Fusion -> rerank.

Why RRF: BM25 and cosine scores live on different scales; fusing by rank needs no
score normalisation or tuning, and is robust when one retriever is weak for a query.
"""
from __future__ import annotations

import numpy as np

from app.governance.acl import access_mask
from app.metrics import ACL_INVARIANT_VIOLATIONS
from app.models import Chunk, RetrievedChunk, User
from app.retrieval.bm25 import BM25
from app.retrieval.embeddings import Embedder
from app.retrieval.reranker import Reranker

RRF_K = 60


def rrf(rankings: list[list[int]], k: int = RRF_K) -> dict[int, float]:
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, idx in enumerate(ranking, start=1):
            fused[idx] = fused.get(idx, 0.0) + 1.0 / (k + rank)
    return fused


def _ranked(scores: np.ndarray, mask: np.ndarray, limit: int, floor: float) -> list[int]:
    idx = [i for i in np.argsort(-scores) if mask[i] and scores[i] > floor]
    return idx[:limit]


class HybridRetriever:
    """use_bm25 / use_dense / reranker=None switch stages off for the ablation study
    (eval/ablation.py); production always runs all three."""

    def __init__(self, chunks: list[Chunk], embedder: Embedder, reranker: Reranker | None,
                 use_bm25: bool = True, use_dense: bool = True):
        if not (use_bm25 or use_dense):
            raise ValueError("at least one of BM25 or dense retrieval must be enabled")
        self.chunks = chunks
        self.embedder = embedder
        self.reranker = reranker
        self.use_bm25, self.use_dense = use_bm25, use_dense
        texts = [f"{c.title}. {c.text}" for c in chunks]
        self.bm25 = BM25(texts)
        self.vectors = embedder.embed(texts)

    def search(self, query: str, user: User, top_k: int = 4, candidates: int = 20) -> list[RetrievedChunk]:
        mask = access_mask(user, self.chunks)  # 1. governance first
        if not mask.any():
            return []

        bm25_rank: list[int] = []
        dense_rank: list[int] = []
        if self.use_bm25:
            bm25_rank = _ranked(self.bm25.scores(query, mask), mask, candidates, floor=0.0)  # 2a
        if self.use_dense:
            q_vec = self.embedder.embed([query])[0]
            dense = self.vectors @ q_vec
            dense[~mask] = -np.inf
            dense_rank = _ranked(dense, mask, candidates, floor=0.05)  # 2b

        fused = rrf([bm25_rank, dense_rank])  # 3
        pool = sorted(fused, key=fused.get, reverse=True)[:candidates]
        if not pool:
            return []

        if self.reranker is None:  # ablation only: keep the fused order
            rerank = [fused[i] for i in pool]
            min_score = 0.0
        else:
            rerank = self.reranker.score(query, [self.chunks[i] for i in pool])  # 4
            min_score = self.reranker.min_score
        order = sorted(range(len(pool)), key=lambda j: (rerank[j], fused[pool[j]]), reverse=True)

        results = []
        for j in order[:top_k]:
            i = pool[j]
            if not mask[i]:  # defence in depth; explicit raise survives python -O
                ACL_INVARIANT_VIOLATIONS.inc()
                raise PermissionError("ACL invariant violated")
            if rerank[j] <= min_score:
                continue  # no real overlap with the question
            results.append(
                RetrievedChunk(
                    chunk=self.chunks[i],
                    score=float(rerank[j]),
                    bm25_rank=bm25_rank.index(i) + 1 if i in bm25_rank else None,
                    vector_rank=dense_rank.index(i) + 1 if i in dense_rank else None,
                )
            )
        return results
