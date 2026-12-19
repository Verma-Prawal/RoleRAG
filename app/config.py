"""Runtime settings, read once from environment variables (see .env.example).

Settings are validated when they are created, so a typo such as LLM_PROVIDER=opneai or
TOP_K=abc stops the service at startup with a clear message instead of silently falling
back to a default or failing on the first request.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LLM_PROVIDERS = ("extractive", "openai", "ollama")
EMBEDDERS = ("hashing", "sentence-transformers")
RERANKERS = ("lexical", "cross-encoder")
OPTIONAL_DEPS_HINT = "pip install -r requirements-optional.txt"


class ConfigError(ValueError):
    """Invalid configuration. Raised at startup, never during a request."""


def _env(name: str, default: str) -> str:
    return os.getenv(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name, str(default))
    try:
        return int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from None


def _env_float(name: str, default: float) -> float:
    raw = _env(name, str(default))
    try:
        return float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from None


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", str(ROOT / "data"))))
    # "extractive" runs fully offline; "openai" / "ollama" use a real LLM.
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "extractive").lower())
    openai_model: str = field(default_factory=lambda: _env("OPENAI_MODEL", "gpt-4o-mini"))
    ollama_model: str = field(default_factory=lambda: _env("OLLAMA_MODEL", "llama3.1:8b"))
    ollama_url: str = field(default_factory=lambda: _env("OLLAMA_URL", "http://localhost:11434"))
    # "hashing" is offline and deterministic; "sentence-transformers" gives better semantics.
    embedder: str = field(default_factory=lambda: _env("EMBEDDER", "hashing").lower())
    st_model: str = field(default_factory=lambda: _env("ST_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))
    # "lexical" is offline; "cross-encoder" uses a MS MARCO cross-encoder.
    reranker: str = field(default_factory=lambda: _env("RERANKER", "lexical").lower())
    ce_model: str = field(default_factory=lambda: _env("CE_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"))
    candidates: int = field(default_factory=lambda: _env_int("RETRIEVAL_CANDIDATES", 20))
    top_k: int = field(default_factory=lambda: _env_int("TOP_K", 4))
    chunk_words: int = field(default_factory=lambda: _env_int("CHUNK_WORDS", 90))
    min_grounding: float = field(default_factory=lambda: _env_float("MIN_GROUNDING", 0.6))
    audit_log: Path = field(default_factory=lambda: Path(_env("AUDIT_LOG", str(ROOT / "logs" / "audit.jsonl"))))
    max_question_chars: int = 1000

    def __post_init__(self) -> None:
        problems = []
        for name, value, allowed in (("LLM_PROVIDER", self.llm_provider, LLM_PROVIDERS),
                                     ("EMBEDDER", self.embedder, EMBEDDERS),
                                     ("RERANKER", self.reranker, RERANKERS)):
            if value not in allowed:
                problems.append(f"{name}={value!r} is not one of {', '.join(allowed)}")
        if self.top_k < 1:
            problems.append(f"TOP_K must be at least 1, got {self.top_k}")
        if self.candidates < self.top_k:
            problems.append(f"RETRIEVAL_CANDIDATES ({self.candidates}) must be >= TOP_K ({self.top_k})")
        if self.chunk_words < 20:
            problems.append(f"CHUNK_WORDS must be at least 20, got {self.chunk_words}")
        if not 0.0 <= self.min_grounding <= 1.0:
            problems.append(f"MIN_GROUNDING must be between 0 and 1, got {self.min_grounding}")
        if not self.data_dir.is_dir():
            problems.append(f"DATA_DIR {str(self.data_dir)!r} does not exist")
        if problems:
            raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(problems))


def get_settings() -> Settings:
    return Settings()
