"""The evaluation metrics are themselves tested, and the documented scores act as a quality gate."""
import pytest

from eval.common import load_golden
from eval.evaluate import context_precision, context_recall, run


def test_context_precision_matches_ragas_formula():
    assert context_precision(["a", "b"], {"a"}) == 1.0
    assert context_precision(["x", "a"], {"a"}) == 0.5          # relevant item at rank 2
    assert context_precision(["a", "x", "b"], {"a", "b"}) == pytest.approx((1 / 1 + 2 / 3) / 2)
    assert context_precision(["x", "y"], {"a"}) == 0.0


def test_context_recall():
    assert context_recall(["a", "x"], {"a", "b"}) == 0.5
    assert context_recall(["a", "b"], {"a", "b"}) == 1.0


def test_golden_set_is_well_formed():
    golden = load_golden()
    assert len(golden) >= 18
    assert len({g["id"] for g in golden}) == len(golden)
    for g in golden:
        assert g["question"] and g["reference"] and g["reference_doc_ids"]
        assert g["user"] in {"intern", "engineer", "hr", "finance", "admin"}


def test_offline_evaluation_meets_documented_scores(rag):
    s = run(rag)["summary"]
    assert s["acl_leakage"] == 0 and s["acl_checks"] > 0
    assert s["context_recall"] == 1.0
    assert s["context_precision"] >= 0.95
    assert s["answer_rate"] == 1.0


@pytest.mark.parametrize("use_bm25, use_dense, rerank", [(True, False, True), (False, True, True), (True, True, False)])
def test_ablation_variants_still_enforce_acl(rag, use_bm25, use_dense, rerank):
    from app.governance.acl import can_access
    from app.retrieval.embeddings import HashingEmbedder
    from app.retrieval.hybrid import HybridRetriever
    from app.retrieval.reranker import LexicalReranker
    from tests.conftest import USERS

    retriever = HybridRetriever(rag.chunks, HashingEmbedder(), LexicalReranker() if rerank else None,
                                use_bm25=use_bm25, use_dense=use_dense)
    results = retriever.search("salary band for Software Engineer II", USERS["intern"])
    assert all(can_access(USERS["intern"], r.chunk.allowed_roles) for r in results)
    assert retriever.search("salary band for Software Engineer II", USERS["hr"])  # non-vacuous


def test_ablation_rejects_disabling_both_retrievers(rag):
    from app.retrieval.embeddings import HashingEmbedder
    from app.retrieval.hybrid import HybridRetriever

    with pytest.raises(ValueError, match="at least one"):
        HybridRetriever(rag.chunks, HashingEmbedder(), None, use_bm25=False, use_dense=False)


def test_evaluate_script_writes_results_and_passes_gate(tmp_path, monkeypatch, capsys):
    import eval.evaluate as evaluate

    monkeypatch.setattr(evaluate, "EVAL_DIR", tmp_path)
    evaluate.main()
    summary = __import__("json").loads((tmp_path / "results" / "offline_results.json").read_text())["summary"]
    assert summary["acl_leakage"] == 0
    assert "acl_leakage         0 /" in capsys.readouterr().out


def test_ablation_script_runs_every_configuration(tmp_path, monkeypatch, capsys):
    import json

    import eval.ablation as ablation

    monkeypatch.setattr(ablation, "EVAL_DIR", tmp_path)
    monkeypatch.setattr(ablation, "optional_models_installed", lambda: False)  # keep the test offline and fast
    ablation.main()
    results = json.loads((tmp_path / "results" / "ablation.json").read_text())
    assert len(results["retriever"]) == 4 and len(results["chunk_words"]) == 5 and len(results["top_k"]) == 5
    for group in ("retriever", "chunk_words", "top_k"):
        for metrics in results[group].values():
            assert metrics["acl_leakage"] == 0 and metrics["refusal_rate"] == 1.0
    out = capsys.readouterr().out
    assert "| Retriever | golden precision |" in out and "Model comparison skipped" in out
