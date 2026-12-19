"""LLM-judged evaluation with RAGAS (faithfulness, context precision, context recall).

Needs an LLM judge, so it is not part of the offline test run:

    pip install -r requirements-eval.txt
    export OPENAI_API_KEY=...
    LLM_PROVIDER=openai python -m eval.run_ragas

Each golden question is answered by the pipeline as its golden user, so the contexts
RAGAS judges are exactly the ACL-filtered contexts that user would get.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from app.config import Settings
from app.rag import RoleRAG
from eval.common import EVAL_DIR, USERS, load_golden


def build_samples(rag: RoleRAG) -> list[dict]:
    samples = []
    for s in load_golden():
        ans = rag.answer(s["question"], USERS[s["user"]])
        samples.append({
            "user_input": s["question"],
            "retrieved_contexts": [r.chunk.text for r in ans.retrieved] or [""],
            "response": ans.answer,
            "reference": s["reference"],
        })
    return samples


def main() -> None:
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY: RAGAS uses an LLM as the judge.")

    from langchain_openai import ChatOpenAI
    from ragas import EvaluationDataset, evaluate
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import Faithfulness, LLMContextPrecisionWithReference, LLMContextRecall

    with tempfile.TemporaryDirectory() as tmp:
        rag = RoleRAG(Settings(audit_log=Path(tmp) / "audit.jsonl"))
        samples = build_samples(rag)

    judge = LangchainLLMWrapper(ChatOpenAI(model=os.getenv("RAGAS_JUDGE_MODEL", "gpt-4o-mini"), temperature=0))
    result = evaluate(
        dataset=EvaluationDataset.from_list(samples),
        metrics=[Faithfulness(), LLMContextPrecisionWithReference(), LLMContextRecall()],
        llm=judge,
    )
    df = result.to_pandas()
    summary = {c: round(float(df[c].mean()), 3) for c in df.columns if df[c].dtype.kind == "f"}
    summary["generator"] = rag.generator.name

    out = EVAL_DIR / "results" / "ragas_results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "rows": json.loads(df.to_json(orient="records"))}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
