"""Okapi BM25 over chunks (keyword / exact-term retrieval)."""
from __future__ import annotations

import math
from collections import Counter

import numpy as np

from app.retrieval.text import content_tokens


class BM25:
    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = [Counter(content_tokens(t)) for t in texts]
        self.lengths = np.array([sum(d.values()) for d in self.docs], dtype=float)
        self.avgdl = float(self.lengths.mean()) if len(self.docs) else 0.0
        df: Counter = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: str, mask: np.ndarray | None = None) -> np.ndarray:
        """Score every chunk; masked-out chunks get -inf and are never returned."""
        q_terms = content_tokens(query)
        out = np.full(len(self.docs), -np.inf)
        for i, doc in enumerate(self.docs):
            if mask is not None and not mask[i]:
                continue
            s = 0.0
            for t in q_terms:
                tf = doc.get(t, 0)
                if tf:
                    norm = tf + self.k1 * (1 - self.b + self.b * self.lengths[i] / self.avgdl)
                    s += self.idf.get(t, 0.0) * tf * (self.k1 + 1) / norm
            out[i] = s
        return out
