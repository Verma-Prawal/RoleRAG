"""Role-based access control for retrieval.

The policy is evaluated BEFORE scoring (pre-filtering), so a forbidden chunk is never
a candidate: it cannot appear in results, influence ranking, or reach the LLM prompt.
"""
from __future__ import annotations

from collections.abc import Iterable

import numpy as np

from app.models import Chunk, User

EVERYONE = "all"


def can_access(user: User, allowed_roles: Iterable[str]) -> bool:
    allowed = set(allowed_roles)
    if not user.roles:
        return False  # deny by default: no roles, no data
    return EVERYONE in allowed or bool(allowed & set(user.roles))


def access_mask(user: User, chunks: list[Chunk]) -> np.ndarray:
    """Boolean vector, True where the user may see chunk i."""
    return np.fromiter((can_access(user, c.allowed_roles) for c in chunks), dtype=bool, count=len(chunks))
