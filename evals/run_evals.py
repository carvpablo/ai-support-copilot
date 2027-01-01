import json
import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

from langfuse import Langfuse
from openai import RateLimitError

from app.agent.orquestrator import run_agent
from app.core.config import settings
from evals.evaluate_answer import evaluate_answer

T = TypeVar("T")

DATASET_PATH = Path(__file__).parent / "dataset" / "golden_dataset_mini.json"
REPORT_PATH = Path(__file__).parent / "results" / "baseline.json"

_RETRY_AFTER_RE = re.compile(r"try again in\s+(\d+(?:\.\d+)?)s", re.IGNORECASE)

langfuse = Langfuse(
    public_key=settings.LANGFUSE_PUBLIC_KEY,
    secret_key=settings.LANGFUSE_SECRET_KEY,
    base_url=settings.LANGFUSE_HOST,
)


def call_with_retry(
    fn: Callable[..., T],
    *args,
    max_attempts: int = 5,
    default_wait: float = 12.0,
) -> T:
    for attempt in range(1, max_attempts + 1):
        try:
            return fn(*args)
        except RateLimitError as exc:
            error_msg = str(exc)
            if "requests per day" in error_msg.lower() or "rpd" in error_msg.lower():
                raise
            if attempt == max_attempts:
                raise
            match = _RETRY_AFTER_RE.search(error_msg)
            wait = float(match.group(1)) + 1.5 if match else default_wait
            print(
                f"Rate limit (429) na tentativa {attempt}/{max_attempts}. "
                f"Aguardando {wait:.1f}s..."
            )
            time.sleep(wait)
    raise RuntimeError("Falha inesperada no loop de retry.")


def build_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    found_matches = sum(1 for r in results if r["found_match"])
    positives = [r for r in results if r["should_find"]]
    doc_matches = sum(1 for r in positives if r["doc_id_match"])
    page_matches = sum(1 for r in positives if r["page_match"])

    faithfulness = [
        r["faithfulness_score"] for r in results if r["faithfulness_score"] is not None
    ]
    relevance = [
        r["relevance_score"] for r in results if r["relevance_score"] is not None
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": DATASET_PATH.name,
        "agent_model": settings.GROQ_MODEL,
        "judge_model": settings.JUDGE_MODEL,
        "total_cases": total,
        "found_accuracy": round(found_matches / total, 4) if total else 0.0,
        "citation_doc_accuracy": round(doc_matches / len(positives), 4)
        if positives
        else 0.0,
        "citation_page_accuracy": round(page_matches / len(positives), 4)
        if positives
        else 0.0,
        "avg_faithfulness": round(sum(faithfulness) / len(faithfulness), 2)
        if faithfulness
        else None,
        "avg_relevance": round(sum(relevance) / len(relevance), 2)
        if relevance
        else None,
    }


def save_report(results: list[dict[str, Any]]) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "summary": build_summary(results),
        "results": results,
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


def main() -> None:
    with open(DATASET_PATH, "r", encoding="utf-8") as f:
        dataset = json.load(f)

    results: list[dict[str, Any]] = []

    try:
        for item in dataset:
            print(f"\n{'=' * 60}")
            print(f"[{item['id']}] ({item['category']}) {item['question']}")
            print("-" * 60)

            result = call_with_retry(run_agent, item["question"])
            found_match = result.found_in_docs == item["should_find"]

            first_citation = result.citations[0] if result.citations else None
            doc_id_match = (
                first_citation.doc_id == item["expected_doc_id"]
                if item["should_find"] and first_citation
                else None
            )
            page_match = (
                first_citation.page_number == item["expected_page"]
                if item["should_find"] and first_citation
                else None
            )

            critique = None

            if found_match:
                print(
                    f"found_in_docs: {result.found_in_docs} == {item['should_find']}"
                )
                if item["should_find"]:
                    if first_citation:
                        print(
                            f"doc_id: {first_citation.doc_id} | esperado: {item['expected_doc_id']}"
                        )
                        print(
                            f"page:   {first_citation.page_number} | esperado: {item['expected_page']}"
                        )
                    else:
                        print(
                            "AVISO: found_in_docs=True mas nenhuma citação foi retornada."
                        )

                    critique = call_with_retry(
                        evaluate_answer,
                        item["question"],
                        item["expected_answer"],
                        result.answer,
                        result.retrieved_context,
                    )
                    print(critique)

                    if result.trace_id:
                        langfuse.create_score(
                            trace_id=result.trace_id,
                            name="faithfulness",
                            value=critique.faithfulness_score,
                            data_type="NUMERIC",
                            comment=critique.reasoning,
                        )
                        langfuse.create_score(
                            trace_id=result.trace_id,
                            name="relevance",
                            value=critique.relevance_score,
                            data_type="NUMERIC",
                            comment=critique.reasoning,
                        )
            else:
                print(
                    f"FALHOU: found_in_docs={result.found_in_docs} "
                    f"(esperado {item['should_find']})"
                )
                print(f"Resposta: {result.answer}")

            results.append(
                {
                    "id": item["id"],
                    "category": item["category"],
                    "question": item["question"],
                    "should_find": item["should_find"],
                    "found_in_docs": result.found_in_docs,
                    "found_match": found_match,
                    "answer": result.answer,
                    "expected_answer": item["expected_answer"],
                    "citations": [c.model_dump() for c in result.citations],
                    "expected_doc_id": item["expected_doc_id"],
                    "expected_page": item["expected_page"],
                    "doc_id_match": doc_id_match,
                    "page_match": page_match,
                    "faithfulness_score": critique.faithfulness_score
                    if critique
                    else None,
                    "relevance_score": critique.relevance_score if critique else None,
                    "reasoning": critique.reasoning if critique else None,
                    "trace_id": result.trace_id,
                }
            )

            time.sleep(2)
    finally:
        if results:
            save_report(results)
            print(f"\nRelatório salvo em: {REPORT_PATH}")
        langfuse.flush()


if __name__ == "__main__":
    main()
