"""Configuration is validated at startup: bad settings fail fast with a readable message."""
import builtins

import pytest

from app.config import ConfigError, Settings
from app.generation.llm import OpenAIGenerator
from app.retrieval.embeddings import SentenceTransformerEmbedder
from app.retrieval.reranker import CrossEncoderReranker


def test_defaults_are_valid():
    s = Settings()
    assert (s.llm_provider, s.embedder, s.reranker) == ("extractive", "hashing", "lexical")


@pytest.mark.parametrize("kwargs, message", [
    ({"llm_provider": "opneai"}, "LLM_PROVIDER='opneai' is not one of extractive, openai, ollama"),
    ({"embedder": "bert"}, "EMBEDDER='bert'"),
    ({"reranker": "colbert"}, "RERANKER='colbert'"),
    ({"top_k": 0}, "TOP_K must be at least 1"),
    ({"top_k": 10, "candidates": 5}, "RETRIEVAL_CANDIDATES (5) must be >= TOP_K (10)"),
    ({"chunk_words": 5}, "CHUNK_WORDS must be at least 20"),
    ({"min_grounding": 1.5}, "MIN_GROUNDING must be between 0 and 1"),
])
def test_invalid_settings_are_rejected(kwargs, message):
    with pytest.raises(ConfigError) as err:
        Settings(**kwargs)
    assert message in str(err.value)


def test_all_problems_are_reported_together():
    with pytest.raises(ConfigError) as err:
        Settings(llm_provider="x", top_k=0)
    assert "LLM_PROVIDER" in str(err.value) and "TOP_K" in str(err.value)


def test_missing_data_dir_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="DATA_DIR"):
        Settings(data_dir=tmp_path / "nope")


@pytest.mark.parametrize("var, value", [("TOP_K", "four"), ("MIN_GROUNDING", "high")])
def test_non_numeric_env_values_are_rejected(monkeypatch, var, value):
    monkeypatch.setenv(var, value)
    with pytest.raises(ConfigError, match=f"{var} must be"):
        Settings()


def test_env_values_are_normalised(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "  Extractive ")
    assert Settings().llm_provider == "extractive"


def test_openai_without_key_is_a_config_error(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        OpenAIGenerator("gpt-4o-mini")


@pytest.fixture
def no_optional_packages(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.split(".")[0] in {"sentence_transformers", "openai"}:
            raise ImportError(f"No module named {name!r}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)


@pytest.mark.parametrize("build", [
    lambda: SentenceTransformerEmbedder("m"),
    lambda: CrossEncoderReranker("m"),
])
def test_missing_optional_models_explain_how_to_install(no_optional_packages, build):
    with pytest.raises(ConfigError, match="requirements-optional.txt"):
        build()


def test_missing_openai_package_explains_how_to_install(no_optional_packages, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    with pytest.raises(ConfigError, match="requirements-optional.txt"):
        OpenAIGenerator("gpt-4o-mini")
