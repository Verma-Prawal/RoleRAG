"""Typed data passed between pipeline stages."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["docs", "wiki", "sql"]


class Document(BaseModel):
    id: str
    source: Source
    title: str
    text: str
    allowed_roles: list[str]
    classification: str = "internal"
    uri: str


class Chunk(BaseModel):
    id: str
    doc_id: str
    source: Source
    title: str
    text: str
    allowed_roles: list[str]
    classification: str
    uri: str
    position: int


class User(BaseModel):
    username: str
    roles: list[str]


class RetrievedChunk(BaseModel):
    chunk: Chunk
    score: float
    bm25_rank: int | None = None
    vector_rank: int | None = None


class Citation(BaseModel):
    index: int
    doc_id: str
    title: str
    source: Source
    uri: str
    snippet: str


class Answer(BaseModel):
    question: str
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    blocked: bool = False
    block_reason: str | None = None
    grounding_score: float | None = None
    redactions: int = 0
    retrieved: list[RetrievedChunk] = Field(default_factory=list)
