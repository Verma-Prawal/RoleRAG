import re

from app.generation.llm import ExtractiveGenerator, build_user_prompt
from app.models import Chunk
from app.rag import RoleRAG


def _chunk(i, text):
    return Chunk(id=f"c{i}", doc_id=f"d{i}", source="docs", title=f"T{i}", text=text,
                 allowed_roles=["all"], classification="internal", uri="u", position=0)


CTX = [_chunk(1, "Sick leave is 12 days per year. It cannot be carried forward."),
       _chunk(2, "Annual leave is 24 days per year.")]


def test_extractive_cites_valid_contexts():
    out = ExtractiveGenerator().generate("How many days of annual leave?", CTX)
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", out)}
    assert cited and cited <= {1, 2}
    assert "24 days" in out


def test_extractive_says_nothing_when_unrelated():
    assert ExtractiveGenerator().generate("What is the parking policy?", CTX) == ""


def test_prompt_numbers_contexts():
    p = build_user_prompt("q", CTX)
    assert "[1] (T1)" in p and "[2] (T2)" in p


class _Broken:
    name = "broken"

    def generate(self, question, contexts):
        raise TimeoutError("LLM down")


def test_llm_failure_falls_back_to_extractive(tmp_path):
    from app.config import Settings

    rag = RoleRAG(Settings(audit_log=tmp_path / "a.jsonl"), generator=_Broken())
    from tests.conftest import USERS

    ans = rag.answer("How many days of annual leave do I get?", USERS["intern"])
    assert not ans.blocked and ans.citations
