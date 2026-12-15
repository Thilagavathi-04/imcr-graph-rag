from __future__ import annotations

import httpx

from shared.config import settings
from qa_pipeline.step1_question_understanding import ParsedQuestion
from qa_pipeline.step3_evidence_assembly import AssembledEvidence

_CATEGORY_LABELS = {
    "HAS_SYMPTOM": "Clinical Presentation / Symptoms",
    "REQUIRES_INVESTIGATION": "Investigations & Diagnosis",
    "TREATED_WITH": "Medications / Pharmacotherapy",
    "HAS_DOSE": "Dosage & Regimen",
    "REQUIRES_PROCEDURE": "Procedures & Interventions",
    "HAS_RED_FLAG": "Red Flags / Danger Signs",
    "HAS_REFERRAL_CRITERION": "Referral Criteria",
    "MANAGED_AT_CARE_LEVEL": "Level of Care",
    "HAS_RECOMMENDATION": "Key Clinical Recommendations",
}


def _build_deterministic_answer(parsed: ParsedQuestion, evidence: AssembledEvidence) -> str:
    primary_guideline = evidence.matched_guidelines[0] if evidence.matched_guidelines else "ICMR STW"
    lines = [
        f"Based on the official ICMR Standard Treatment Workflow (**{primary_guideline}**):",
        "",
    ]

    # Prioritize categories relevant to the question intent
    priority_order = list(_CATEGORY_LABELS.keys())
    if parsed.intent == "treatment_drugs":
        priority_order = ["TREATED_WITH", "HAS_DOSE", "REQUIRES_PROCEDURE", "HAS_RECOMMENDATION"] + priority_order
    elif parsed.intent == "investigations":
        priority_order = ["REQUIRES_INVESTIGATION", "HAS_SYMPTOM"] + priority_order
    elif parsed.intent == "red_flags":
        priority_order = ["HAS_RED_FLAG", "HAS_REFERRAL_CRITERION", "MANAGED_AT_CARE_LEVEL"] + priority_order
    elif parsed.intent == "referral_care_level":
        priority_order = ["HAS_REFERRAL_CRITERION", "MANAGED_AT_CARE_LEVEL", "HAS_RED_FLAG"] + priority_order

    seen_cats: set[str] = set()
    for cat in priority_order:
        if cat in seen_cats:
            continue
        seen_cats.add(cat)
        items = evidence.facts_by_category.get(cat, [])
        if not items:
            continue
        lines.append(f"**{_CATEGORY_LABELS.get(cat, cat)}:**")
        for item in items[:10]:
            lines.append(f"- {item}")
        lines.append("")

    if len(lines) <= 2 and evidence.citations:
        lines.append("**Key Source Context:**")
        for c in evidence.citations[:4]:
            lines.append(f"- {c.snippet} [{c.guideline_name}, p. {c.page}]")

    return "\n".join(lines).strip()


def generate_answer(parsed: ParsedQuestion, evidence: AssembledEvidence) -> str:
    if not evidence.sufficient:
        return (
            "I cannot answer this question from the available official ICMR Standard Treatment Workflow "
            f"sources. {evidence.refusal_reason}"
        )

    if settings.llm_provider == "openai" and settings.openai_api_key:
        try:
            return _call_openai(parsed, evidence)
        except Exception:
            pass
    elif settings.llm_provider == "gemini" and settings.gemini_api_key:
        try:
            return _call_gemini(parsed, evidence)
        except Exception:
            pass

    return _build_deterministic_answer(parsed, evidence)


def _format_evidence_prompt(parsed: ParsedQuestion, evidence: AssembledEvidence) -> str:
    facts_str = "\n".join(
        f"{k}: " + "; ".join(v[:6])
        for k, v in evidence.facts_by_category.items()
    )
    return (
        "You are a clinical guideline assistant. Answer ONLY using the provided ICMR Knowledge Graph evidence.\n"
        "Always cite [Guideline Name, p. X]. If the evidence does not cover the question, refuse to guess.\n\n"
        f"Question: {parsed.raw_question}\n\n"
        f"Guidelines: {', '.join(evidence.matched_guidelines)}\n"
        f"Evidence:\n{facts_str}\n"
    )


def _call_openai(parsed: ParsedQuestion, evidence: AssembledEvidence) -> str:
    prompt = _format_evidence_prompt(parsed, evidence)
    resp = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.openai_api_key}"},
        json={
            "model": settings.openai_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
        },
        timeout=30.0,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def _call_gemini(parsed: ParsedQuestion, evidence: AssembledEvidence) -> str:
    prompt = _format_evidence_prompt(parsed, evidence)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
    resp = httpx.post(
        url,
        json={"contents": [{"parts": [{"text": prompt}]}]},
        timeout=30.0,
    )
    resp.raise_for_status()
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
