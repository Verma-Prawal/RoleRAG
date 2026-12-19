"""PII detection and redaction.

Rule-based on purpose: it is deterministic, fast, testable and has no model to download.
Order matters: longer / more specific patterns run first so a card number is not
half-matched as a phone number.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass


def _luhn_ok(digits: str) -> bool:
    nums = [int(d) for d in digits][::-1]
    total = 0
    for i, n in enumerate(nums):
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?:\+\d{1,3}[ -]?)?\b[6-9]\d{4}[ -]?\d{5}\b|\+\d{1,3}[ -]?\d{3}[ -]?\d{3}[ -]?\d{4}\b")),
    ("CREDIT_CARD", re.compile(r"\b(?:\d[ -]?){12,15}\d\b")),
    ("AADHAAR", re.compile(r"\b[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("IP_ADDRESS", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
]


@dataclass
class RedactionResult:
    text: str
    counts: Counter

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def redact(text: str) -> RedactionResult:
    counts: Counter = Counter()
    for label, pattern in PATTERNS:

        def _sub(m: re.Match[str], label: str = label) -> str:
            if label == "CREDIT_CARD" and not _luhn_ok(re.sub(r"\D", "", m.group())):
                return m.group()  # long number that is not a card (e.g. an ID): leave it
            counts[label] += 1
            return f"[REDACTED_{label}]"

        text = pattern.sub(_sub, text)
    return RedactionResult(text=text, counts=counts)


def contains_pii(text: str) -> bool:
    return redact(text).total > 0
