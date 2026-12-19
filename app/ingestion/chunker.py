"""Structure-aware chunking.

Markdown is split on headings first, then packed paragraph by paragraph up to a word
budget. Each chunk keeps its section heading, so a chunk like "12 days per year" still
says it is about *sick leave*. Chunks inherit the parent document's ACL unchanged.
"""
from __future__ import annotations

import re

from app.models import Chunk, Document

_HEADING_RE = re.compile(r"^#{1,6}\s+(.*)$")


def _sections(text: str) -> list[tuple[str, str]]:
    sections, heading, buf = [], "", []
    for line in text.splitlines():
        m = _HEADING_RE.match(line)
        if m:
            if "".join(buf).strip():
                sections.append((heading, "\n".join(buf).strip()))
            heading, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append((heading, "\n".join(buf).strip()))
    return sections


def _pack(paragraphs: list[str], max_words: int) -> list[str]:
    out, cur, n = [], [], 0
    for p in paragraphs:
        w = len(p.split())
        if cur and n + w > max_words:
            out.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(p)
        n += w
    if cur:
        out.append("\n\n".join(cur))
    return out


def chunk_document(doc: Document, max_words: int = 90) -> list[Chunk]:
    chunks: list[Chunk] = []
    for heading, body in _sections(doc.text):
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        for piece in _pack(paragraphs, max_words):
            text = f"{heading}: {piece}" if heading and heading != doc.title else piece
            chunks.append(
                Chunk(
                    id=f"{doc.id}#{len(chunks)}",
                    doc_id=doc.id,
                    source=doc.source,
                    title=doc.title,
                    text=text,
                    allowed_roles=doc.allowed_roles,
                    classification=doc.classification,
                    uri=doc.uri,
                    position=len(chunks),
                )
            )
    return chunks
