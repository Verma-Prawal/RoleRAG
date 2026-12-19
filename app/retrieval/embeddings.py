"""Dense embeddings behind one small interface.

HashingEmbedder   offline, deterministic: word + character n-gram feature hashing.
                  Catches morphology and partial matches that BM25 misses.
SentenceTransformerEmbedder  real semantic embeddings (MiniLM) when the package and
                  model are available. Swap with EMBEDDER=sentence-transformers.
"""
from __future__ import annotations

import hashlib
from itertools import pairwise
from typing import Protocol

import numpy as np

from app.config import OPTIONAL_DEPS_HINT, ConfigError
from app.retrieval.text import content_tokens


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> np.ndarray: ...


def _bucket(feature: str, dim: int) -> tuple[int, float]:
    h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest(), "little")
    return h % dim, (1.0 if (h >> 63) & 1 else -1.0)


class HashingEmbedder:
    def __init__(self, dim: int = 4096):
        self.dim = dim

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        toks = content_tokens(text)
        for t in toks:
            i, s = _bucket("w:" + t, self.dim)
            v[i] += 2.0 * s
            padded = f"#{t}#"
            for n in (3, 4):
                for j in range(len(padded) - n + 1):
                    i, s = _bucket(f"c{n}:" + padded[j : j + n], self.dim)
                    v[i] += 0.5 * s
        for a, b in pairwise(toks):
            i, s = _bucket(f"b:{a}_{b}", self.dim)
            v[i] += 1.0 * s
        norm = np.linalg.norm(v)
        return v / norm if norm else v

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.vstack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim))


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str):
        try:
            from sentence_transformers import SentenceTransformer  # optional dependency
        except ImportError as exc:
            raise ConfigError(f"EMBEDDER=sentence-transformers needs optional models: {OPTIONAL_DEPS_HINT}") from exc
        self.model = SentenceTransformer(model_name)

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True), dtype=np.float32)


def build_embedder(kind: str, model_name: str) -> Embedder:
    if kind == "sentence-transformers":
        return SentenceTransformerEmbedder(model_name)
    return HashingEmbedder()
