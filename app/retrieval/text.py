"""Shared text utilities: tokenisation, stop words, sentence splitting."""
from __future__ import annotations

import re

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[])")

STOP_WORDS = frozenset(
    """a an and are as at be been but by can could do does did for from had has have how i if in
    into is it its me my no not of on or our so than that the their them then there these they this
    to up was we were what when where which who why will with would you your about after any all
    also per each much many should must""".split()
)


def _stem(tok: str) -> str:
    # Tiny, predictable stemmer: enough to match "deploys"/"deploy", "policies"/"policy".
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN_RE.findall(text.lower())]


def content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in STOP_WORDS]


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_RE.split(text.strip()) if s.strip()]
