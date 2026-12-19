"""The OpenAI and Ollama generators, tested offline with fake transports (no network, no key)."""
from types import SimpleNamespace

import httpx

from app.config import Settings
from app.generation.llm import SYSTEM_PROMPT, OllamaGenerator, OpenAIGenerator, build_generator
from app.models import Chunk
from app.rag import RoleRAG
from tests.conftest import USERS

CTX = [Chunk(id="c1", doc_id="d1", source="docs", title="Leave", text="Annual leave is 24 days per year.",
             allowed_roles=["all"], classification="internal", uri="u", position=0)]


class _FakeOpenAI:
    def __init__(self, reply):
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self._reply = reply

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self._reply))])


def test_openai_sends_system_prompt_and_numbered_contexts():
    fake = _FakeOpenAI("Annual leave is 24 days per year. [1]")
    out = OpenAIGenerator("gpt-4o-mini", client=fake).generate("How much annual leave?", CTX)
    assert out.endswith("[1]")
    call = fake.calls[0]
    assert call["temperature"] == 0 and call["messages"][0]["content"] == SYSTEM_PROMPT
    assert "[1] (Leave)" in call["messages"][1]["content"]


def test_openai_empty_content_becomes_empty_string():
    assert OpenAIGenerator("m", client=_FakeOpenAI(None)).generate("q", CTX) == ""


def _ollama(handler) -> OllamaGenerator:
    return OllamaGenerator("llama3.1:8b", "http://ollama", transport=httpx.MockTransport(handler))


def test_ollama_parses_chat_response():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        return httpx.Response(200, json={"message": {"content": "Annual leave is 24 days per year. [1]"}})

    assert _ollama(handler).generate("q", CTX).endswith("[1]")
    assert seen["path"] == "/api/chat"


def test_ollama_outage_falls_back_to_extractive(tmp_path):
    gen = _ollama(lambda request: httpx.Response(503, text="model loading"))
    rag = RoleRAG(Settings(audit_log=tmp_path / "a.jsonl"), generator=gen)
    ans = rag.answer("How many days of annual leave do I get?", USERS["intern"])
    assert not ans.blocked and ans.citations  # the request still succeeds


def test_llm_hallucination_without_citations_is_refused(tmp_path):
    class Hallucinating:
        name = "fake-llm"

        def generate(self, question, contexts):
            return "Everyone gets 99 days of leave and a free car."

    rag = RoleRAG(Settings(audit_log=tmp_path / "a.jsonl"), generator=Hallucinating())
    ans = rag.answer("How many days of annual leave do I get?", USERS["intern"])
    assert ans.blocked and ans.block_reason == "missing_citations" and "99" not in ans.answer


def test_build_generator_selects_provider():
    assert build_generator("extractive", "m", "m", "u").name == "extractive"
    assert build_generator("ollama", "m", "m", "http://x").name == "ollama"
