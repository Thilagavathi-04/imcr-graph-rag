from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import httpx

from shared.config import settings
from evaluation_pipeline.metrics import aggregate_metrics, evaluate_single


def run_evaluation(
    base_url: str = "http://localhost:8000",
    dataset_path: Path | None = None,
) -> dict:
    ds_path = dataset_path or (Path(__file__).parent / "dataset.json")
    questions = json.loads(ds_path.read_text(encoding="utf-8"))

    results = []
    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        for item in questions:
            resp = client.post("/ask", json={"question": item["question"], "top_k": 8})
            resp.raise_for_status()
            res = evaluate_single(item, resp.json())
            results.append(res)

    summary = aggregate_metrics(results)
    report = {
        "kg_version": settings.kg_version,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "api_base_url": base_url,
        "summary": summary,
        "results": [asdict(r) for r in results],
    }

    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_out = settings.reports_dir / f"eval_report_{settings.kg_version}.json"
    md_out = settings.reports_dir / f"eval_report_{settings.kg_version}.md"
    json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        f"# ICMR Knowledge Graph Q&A Evaluation Report ({settings.kg_version})",
        "",
        f"- **Evaluated At:** {report['evaluated_at']}",
        f"- **Total Questions:** {summary['total_questions']} ({summary['answerable_questions']} answerable, {summary['unanswerable_questions']} out-of-scope)",
        f"- **Primary Guideline Condition Accuracy:** {summary['guideline_retrieval_accuracy'] * 100:.1f}%",
        f"- **Cited Page Relevance:** {summary['cited_page_relevance'] * 100:.1f}%",
        f"- **Citation Provenance & Relevance Accuracy:** {summary['citation_accuracy'] * 100:.1f}%",
        f"- **Out-of-Scope Refusal Accuracy:** {summary['refusal_accuracy'] * 100:.1f}%",
        f"- **False Refusal Rate:** {summary['false_refusal_rate'] * 100:.1f}%",
        f"- **Avg Answer Keyword Coverage:** {summary['avg_answer_keyword_coverage'] * 100:.1f}%",
        f"- **Avg Grounding Score:** {summary['avg_grounding_score']:.3f}",
        "",
        "## Per-Question Results",
        "",
        "| ID | Refusal Expected | Actual Refusal | Condition Hit | Cited Page Relevant | Primary Guideline |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        pg = r.primary_guideline or (r.matched_guidelines[0] if r.matched_guidelines else "-")
        md_lines.append(
            f"| {r.qid} | {r.expected_refusal} | {r.actual_refusal} | {r.guideline_hit} | {r.cited_page_relevant} | {pg} |"
        )
    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(f"[Evaluation] Summary: {json.dumps(summary, indent=2)}")
    print(f"[Evaluation] Saved reports -> {json_out} and {md_out}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run independent evaluation against QA API")
    parser.add_argument("--base-url", default="http://localhost:8000", help="QA API base URL")
    args = parser.parse_args()
    run_evaluation(base_url=args.base_url)


if __name__ == "__main__":
    main()
