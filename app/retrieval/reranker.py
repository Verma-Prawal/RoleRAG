"""Second-stage reranking of the fused candidate list.

LexicalReranker   offline: query-term coverage, phrase (bigram) matches and title match.
CrossEncoderReranker  MS MARCO cross-encoder that reads query and chunk together.
"""
from __future__ import annotations

from itertools import pairwise
from typing import Protocol

from app.config import OPTIONAL_DEPS_HINT, ConfigError
from app.models import Chunk
from app.retrieval.text import content_tokens


class Reranker(Protocol):
    min_score: float

    def score(self, query: str, chunks: list[Chunk]) -> list[float]: ...


class LexicalReranker:
    min_score = 0.0  # zero means no query term appears in the chunk

    def score(self, query: str, chunks: list[Chunk]) -> list[float]:
        q = content_tokens(query)
        q_set = set(q)
        q_bigrams = set(pairwise(q))
        out = []
        for c in chunks:
            body = content_tokens(c.text)
            body_set = set(body)
            coverage = len(q_set & body_set) / len(q_set) if q_set else 0.0
            bigrams = set(pairwise(body))
            phrase = len(q_bigrams & bigrams) / len(q_bigrams) if q_bigrams else 0.0
            title = len(q_set & set(content_tokens(c.title))) / len(q_set) if q_set else 0.0
            out.append(0.6 * coverage + 0.25 * phrase + 0.15 * title)
        return out


class CrossEncoderReranker:
    min_score = float("-inf")

    def __init__(self, model_name: str):
        try:
            from sentence_transformers import CrossEncoder  # optional dependency
        except ImportError as exc:
            raise ConfigError(f"RERANKER=cross-encoder needs the optional models: {OPTIONAL_DEPS_HINT}") from exc
        self.model = CrossEncoder(model_name)

    def score(self, query: str, chunks: list[Chunk]) -> list[float]:
        if not chunks:
            return []
        return [float(s) for s in self.model.predict([(query, c.text) for c in chunks])]


def build_reranker(kind: str, model_name: str) -> Reranker:
    if kind == "cross-encoder":
        return CrossEncoderReranker(model_name)
    return LexicalReranker()
