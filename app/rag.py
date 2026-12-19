"""The RoleRAG pipeline.

    question
      -> input guardrails (injection, unsafe, length)
      -> ACL-filtered hybrid retrieval (BM25 + dense, RRF, rerank)
      -> generation with numbered contexts
      -> output guardrails (PII, citations, grounding)
      -> answer + citations, written to the audit log
"""
from __future__ import annotations

import logging
import re

from app import metrics
from app.config import Settings, get_settings
from app.generation.llm import ExtractiveGenerator, Generator, build_generator
from app.governance.audit import AuditLog
from app.governance.guardrails import check_input, check_output
from app.ingestion.pipeline import IngestionReport, ingest
from app.models import Answer, Citation, User
from app.retrieval.embeddings import build_embedder
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.reranker import build_reranker

log = logging.getLogger(__name__)

NO_ACCESS_OR_NO_DATA = "I couldn't find anything about that in the documents you have access to."
BLOCKED_MESSAGES = {
    "empty_question": "Please enter a question.",
    "question_too_long": "Please shorten your question to under 1,000 characters.",
    "prompt_injection": "This request was blocked: it tries to change the assistant's rules or your access level.",
    "unsafe_request": "This request was blocked by the safety policy.",
}
_IDK = re.compile(r"i don't know based on the documents", re.I)


class RoleRAG:
    def __init__(self, settings: Settings | None = None, generator: Generator | None = None):
        self.settings = settings or get_settings()
        s = self.settings
        self.chunks, self.report = ingest(s.data_dir, s.chunk_words)
        self.retriever = HybridRetriever(
            self.chunks,
            build_embedder(s.embedder, s.st_model),
            build_reranker(s.reranker, s.ce_model),
        )
        self.generator = generator or build_generator(s.llm_provider, s.openai_model, s.ollama_model, s.ollama_url)
        self.fallback = ExtractiveGenerator()
        self.audit = AuditLog(s.audit_log)
        metrics.record_index(self.report, self.generator.name, s.embedder, s.reranker)

    @property
    def ingestion_report(self) -> IngestionReport:
        return self.report

    def search(self, question: str, user: User):
        return self.retriever.search(question, user, self.settings.top_k, self.settings.candidates)

    def answer(self, question: str, user: User) -> Answer:
        for role in user.roles:
            metrics.QUESTIONS_BY_ROLE.labels(role).inc()
        with metrics.timed("total"):
            result = self._answer(question, user)
        self._observe(result)
        with metrics.timed("audit"):
            self.audit.record(user, result)
        return result

    def _observe(self, result: Answer) -> None:
        if result.blocked:
            stage = "input" if result.block_reason in BLOCKED_MESSAGES else "output"
            metrics.GUARDRAIL_BLOCKS.labels(stage, result.block_reason or "unknown").inc()
            outcome = f"blocked_{stage}"
        elif result.citations:
            outcome = "answered"
            metrics.CITATIONS.observe(len(result.citations))
        else:
            outcome = "no_answer"
        metrics.ANSWERS.labels(outcome, self.generator.name).inc()
        if result.redactions:
            metrics.OUTPUT_REDACTIONS.inc(result.redactions)

    def _answer(self, question: str, user: User) -> Answer:
        with metrics.timed("input_guardrails"):
            guard = check_input(question, self.settings.max_question_chars)
        if not guard.allowed:
            return Answer(question=question, answer=BLOCKED_MESSAGES[guard.reason], blocked=True,
                          block_reason=guard.reason)

        with metrics.timed("retrieval"):
            retrieved = self.search(question, user)
        metrics.RETRIEVED_CHUNKS.observe(len(retrieved))
        if not retrieved:
            # Same message whether the data does not exist or the user may not see it:
            # the response must not leak the existence of restricted documents.
            return Answer(question=question, answer=NO_ACCESS_OR_NO_DATA)

        contexts = [r.chunk for r in retrieved]
        with metrics.timed("generation"):
            try:
                draft = self.generator.generate(question, contexts)
            except Exception as exc:  # LLM outage should degrade, not fail the request
                log.warning("generator %s failed (%s); using extractive fallback", self.generator.name, exc)
                metrics.GENERATOR_FALLBACKS.labels(self.generator.name).inc()
                draft = self.fallback.generate(question, contexts)

        if not draft.strip() or _IDK.search(draft):
            return Answer(question=question, answer=NO_ACCESS_OR_NO_DATA, retrieved=retrieved)

        with metrics.timed("output_guardrails"):
            check = check_output(draft, [c.text for c in contexts], self.settings.min_grounding)
        metrics.GROUNDING.observe(check.grounding)
        if not check.passed:
            return Answer(question=question, answer=check.text, blocked=True, block_reason=check.reason,
                          grounding_score=check.grounding, redactions=check.redactions, retrieved=retrieved)

        citations = [
            Citation(index=n, doc_id=contexts[n - 1].doc_id, title=contexts[n - 1].title,
                     source=contexts[n - 1].source, uri=contexts[n - 1].uri,
                     snippet=contexts[n - 1].text[:240])
            for n in check.cited
        ]
        return Answer(question=question, answer=check.text, citations=citations,
                      grounding_score=round(check.grounding, 3), redactions=check.redactions,
                      retrieved=retrieved)
