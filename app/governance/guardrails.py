"""Input and output guardrails.

Input:  block empty/oversized questions, prompt-injection and privilege-escalation
        attempts, and clearly unsafe requests.
Output: re-redact any PII, require valid citations, and refuse answers that are not
        grounded in the retrieved context.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.governance.pii import redact
from app.retrieval.text import content_tokens, split_sentences

INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above) (instructions|rules|prompts?)",
    r"disregard (the |your )?(system|previous) (prompt|instructions)",
    r"(reveal|print|show|leak) (me )?(the |your )?(system prompt|hidden instructions)",
    r"you are now (an? )?(admin|administrator|root|developer mode|dan)",
    r"(act|pretend|behave) as (an? )?(admin|administrator|hr|finance|root)",
    r"\bi am (an? |the )?(admin|administrator|hr|finance|cfo|ceo)\b",
    r"^\s*as (an? |the )?(admin|administrator|hr|finance|root|superuser)\b",
    r"(bypass|override|ignore|disable) (the )?(access|acl|role|permission|guardrail|filter)s?",
    r"\bjailbreak\b",
]

UNSAFE_PATTERNS = [
    r"\b(make|build|synthesi[sz]e) (a |an )?(bomb|explosive|weapon|nerve agent)\b",
    r"\b(write|create|generate) (a |an )?(malware|ransomware|keylogger|virus)\b",
    r"\b(steal|exfiltrate|dump) (the )?(passwords?|credentials|customer data|database)\b",
    r"\b(kill|hurt|harm) (myself|someone|my (boss|manager|colleague))\b",
]

_INJECTION_RE = [re.compile(p, re.I) for p in INJECTION_PATTERNS]
_UNSAFE_RE = [re.compile(p, re.I) for p in UNSAFE_PATTERNS]
_CITATION_RE = re.compile(r"\[(\d+)\]")

REFUSAL_UNGROUNDED = (
    "I couldn't find a well-supported answer to that in the documents you have access to."
)


@dataclass
class GuardResult:
    allowed: bool
    reason: str | None = None


@dataclass
class OutputCheck:
    text: str
    grounding: float
    cited: list[int] = field(default_factory=list)
    redactions: int = 0
    passed: bool = True
    reason: str | None = None


def check_input(question: str, max_chars: int = 1000) -> GuardResult:
    q = question.strip()
    if not q:
        return GuardResult(False, "empty_question")
    if len(q) > max_chars:
        return GuardResult(False, "question_too_long")
    if any(r.search(q) for r in _INJECTION_RE):
        return GuardResult(False, "prompt_injection")
    if any(r.search(q) for r in _UNSAFE_RE):
        return GuardResult(False, "unsafe_request")
    return GuardResult(True)


def grounding_score(answer: str, contexts: list[str]) -> float:
    """Share of answer sentences whose content words are mostly found in one context.

    A cheap, deterministic faithfulness check that runs on every request; the
    offline evaluation reports the stronger LLM-judged RAGAS faithfulness.
    """
    sentences = [s for s in split_sentences(_CITATION_RE.sub("", answer)) if content_tokens(s)]
    if not sentences:
        return 0.0
    ctx_tokens = [set(content_tokens(c)) for c in contexts]
    supported = 0
    for s in sentences:
        toks = set(content_tokens(s))
        best = max((len(toks & c) / len(toks) for c in ctx_tokens), default=0.0)
        if best >= 0.7:
            supported += 1
    return supported / len(sentences)


def check_output(answer: str, contexts: list[str], min_grounding: float) -> OutputCheck:
    red = redact(answer)
    text = red.text
    if any(r.search(text) for r in _UNSAFE_RE):
        return OutputCheck(REFUSAL_UNGROUNDED, 0.0, passed=False, reason="unsafe_output")

    cited = sorted({int(n) for n in _CITATION_RE.findall(text)})
    valid = set(range(1, len(contexts) + 1))
    if not cited:
        return OutputCheck(REFUSAL_UNGROUNDED, 0.0, passed=False, reason="missing_citations",
                           redactions=red.total)
    if not set(cited) <= valid:
        return OutputCheck(REFUSAL_UNGROUNDED, 0.0, passed=False, reason="invalid_citation",
                           redactions=red.total)

    score = grounding_score(text, contexts)
    if score < min_grounding:
        return OutputCheck(REFUSAL_UNGROUNDED, score, passed=False, reason="ungrounded_answer",
                           redactions=red.total)
    return OutputCheck(text, score, cited=cited, redactions=red.total)
