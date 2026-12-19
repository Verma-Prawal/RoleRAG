import pytest

from app.ingestion.chunker import chunk_document
from app.ingestion.loaders import LoaderError, load_markdown
from app.models import Document
from app.retrieval.hybrid import rrf
from eval.common import load_golden
from tests.conftest import USERS

GOLDEN = load_golden()


def test_rrf_rewards_agreement():
    fused = rrf([[1, 2, 3], [3, 1, 4]])
    assert max(fused, key=fused.get) == 1  # ranked high by both lists
    assert fused[3] > fused[2] and fused[4] < fused[2]


def test_all_three_sources_are_indexed(rag):
    assert {c.source for c in rag.chunks} == {"docs", "wiki", "sql"}


@pytest.mark.parametrize("sample", GOLDEN, ids=[g["id"] for g in GOLDEN])
def test_golden_question_hits_reference_doc_in_top3(rag, sample):
    results = rag.search(sample["question"], USERS[sample["user"]])
    top3 = [r.chunk.doc_id for r in results[:3]]
    assert set(sample["reference_doc_ids"]) & set(top3), (sample["question"], top3)


def test_chunks_keep_section_heading_and_acl():
    doc = Document(id="d", source="docs", title="T", text="# T\n\n## Sick leave\n\n12 days per year.",
                   allowed_roles=["hr"], uri="docs/d.md")
    [chunk] = chunk_document(doc)
    assert chunk.text.startswith("Sick leave:")
    assert chunk.allowed_roles == ["hr"]


def test_loader_fails_closed_without_acl(tmp_path):
    (tmp_path / "x.md").write_text("---\nid: x\ntitle: X\n---\nbody")
    with pytest.raises(LoaderError):
        load_markdown(tmp_path)
