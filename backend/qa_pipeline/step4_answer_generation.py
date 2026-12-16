from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from shared.config import settings
from shared.schemas import AnswerItem, AnswerSection, Citation
from shared.text_utils import clean_guideline_name, is_display_fragment, normalize_whitespace
from qa_pipeline.step1_question_understanding import ParsedQuestion
from qa_pipeline.step3_evidence_assembly import AssembledEvidence

_CATEGORY_LABELS = {
    "HAS_RED_FLAG": "Red flags & danger signs",
    "HAS_SYMPTOM": "Clinical presentation",
    "REQUIRES_INVESTIGATION": "Investigations",
    "TREATED_WITH": "Medications",
    "HAS_DOSE": "Dosage & regimen",
    "REQUIRES_PROCEDURE": "Procedures & interventions",
    "HAS_REFERRAL_CRITERION": "When to refer",
    "MANAGED_AT_CARE_LEVEL": "Level of care",
    "LEADS_TO": "Workflow pathway",
    "HAS_RECOMMENDATION": "Key recommendations",
}

_DEFAULT_ORDER = [
    "HAS_SYMPTOM",
    "REQUIRES_INVESTIGATION",
    "TREATED_WITH",
    "HAS_DOSE",
    "REQUIRES_PROCEDURE",
    "HAS_RED_FLAG",
    "HAS_REFERRAL_CRITERION",
    "MANAGED_AT_CARE_LEVEL",
    "LEADS_TO",
    "HAS_RECOMMENDATION",
]

_INTENT_PRIORITY = {
    "treatment_drugs": ["TREATED_WITH", "HAS_DOSE", "REQUIRES_PROCEDURE", "HAS_RECOMMENDATION"],
    "investigations": ["REQUIRES_INVESTIGATION", "HAS_SYMPTOM", "HAS_RECOMMENDATION"],
    "red_flags": ["HAS_RED_FLAG", "HAS_REFERRAL_CRITERION", "MANAGED_AT_CARE_LEVEL"],
    "referral_care_level": ["HAS_REFERRAL_CRITERION", "MANAGED_AT_CARE_LEVEL", "HAS_RED_FLAG"],
    "symptoms": ["HAS_SYMPTOM", "HAS_RED_FLAG"],
    "procedures": ["REQUIRES_PROCEDURE", "LEADS_TO", "HAS_RECOMMENDATION"],
}

MAX_SECTIONS = 4
MAX_ITEMS_PER_SECTION = 6
MAX_CITATIONS = 8


@dataclass
class StructuredAnswer:
    answer_text: str
    summary: str = ""
    primary_guideline: str = ""
    primary_source_document: str = ""
    sections: list[AnswerSection] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    matched_guidelines: list[str] = field(default_factory=list)


def _citation_key(c: Citation) -> tuple[str, str, int]:
    return (c.guideline_name, c.source_document, c.page)


def _build_structured(parsed: ParsedQuestion, evidence: AssembledEvidence) -> StructuredAnswer:
    order = list(dict.fromkeys(_INTENT_PRIORITY.get(parsed.intent, []) + _DEFAULT_ORDER))
    all_citations = {_citation_key(c): c for c in evidence.citations}

    used_keys: list[tuple[str, str, int]] = []
    sections: list[AnswerSection] = []

    for cat in order:
        facts = evidence.structured_facts.get(cat, [])
        items: list[AnswerItem] = []
        seen_text: set[str] = set()
        for fact in facts:
            text = normalize_whitespace(fact["text"]).rstrip(" ,;:")
            norm = text.lower()
            if norm in seen_text or is_display_fragment(text):
                continue
            if text.isupper() and len(text) > 12:
                text = text.capitalize()
            else:
                text = text[:1].upper() + text[1:]
            seen_text.add(norm)
            key = tuple(fact["citation_key"])
            if key not in all_citations:
                continue
            if key not in used_keys:
                used_keys.append(key)
            items.append(AnswerItem(text=text, citation_ids=[used_keys.index(key) + 1]))
            if len(items) >= MAX_ITEMS_PER_SECTION:
                break
        if items:
            sections.append(AnswerSection(title=_CATEGORY_LABELS.get(cat, cat), items=items))
        if len(sections) >= MAX_SECTIONS:
            break

    # Order citations: referenced ones first (keeps [n] markers stable), then remaining context
    ordered = [all_citations[k] for k in used_keys]
    for c in evidence.citations:
        if _citation_key(c) not in used_keys and len(ordered) < MAX_CITATIONS:
            ordered.append(c)

    display_citations = [
        c.model_copy(update={"guideline_name": clean_guideline_name(c.guideline_name, c.source_document)})
        for c in ordered
    ]

    primary = display_citations[0] if display_citations else None
    primary_guideline = primary.guideline_name if primary else ""
    primary_doc = primary.source_document if primary else ""

    matched = list(
        dict.fromkeys(
            clean_guideline_name(g, primary_doc) for g in evidence.matched_guidelines
        )
    )

    source_label = (
        f"{primary_guideline} ({primary_doc})"
        if primary_guideline and primary_guideline != primary_doc
        else primary_doc or primary_guideline
    )
    if sections:
        summary = (
            f"Based on the ICMR Standard Treatment Workflow — {source_label}. "
            "Bracketed numbers link each point to its source page."
        )
    else:
        summary = (
            f"The most relevant ICMR source is {source_label}. "
            "Open the cited pages below for the full workflow."
        )

    # Plain-text rendering (used by API consumers and the evaluation pipeline)
    lines = [summary, ""]
    for sec in sections:
        lines.append(f"{sec.title}:")
        for it in sec.items:
            refs = "".join(f"[{i}]" for i in it.citation_ids)
            lines.append(f"- {it.text} {refs}")
        lines.append("")

    return StructuredAnswer(
        answer_text="\n".join(lines).strip(),
        summary=summary,
        primary_guideline=primary_guideline,
        primary_source_document=primary_doc,
        sections=sections,
        citations=display_citations,
        matched_guidelines=matched[:5],
    )


def generate_answer(parsed: ParsedQuestion, evidence: AssembledEvidence) -> StructuredAnswer:
    if not evidence.sufficient:
        return StructuredAnswer(
            answer_text=(
                "I can't answer this from the official ICMR Standard Treatment Workflows. "
                f"{evidence.refusal_reason}"
            ),
            summary=evidence.refusal_reason,
        )

    structured = _build_structured(parsed, evidence)

    llm_text = None
    if settings.llm_provider == "openai" and settings.openai_api_key:
        try:
            llm_text = _call_openai(parsed, structured)
        except Exception:
            llm_text = None
    elif settings.llm_provider == "gemini" and settings.gemini_api_key:
        try:
            llm_text = _call_gemini(parsed, structured)
        except Exception:
            llm_text = None

    if llm_text:
        structured.summary = llm_text
        structured.answer_text = llm_text + "\n\n" + structured.answer_text
    return structured


def _format_evidence_prompt(parsed: ParsedQuestion, s: StructuredAnswer) -> str:
    facts = "\n".join(
        f"{sec.title}: " + "; ".join(f"{it.text} [{it.citation_ids[0]}]" for it in sec.items)
        for sec in s.sections
    )
    return (
        "You are a clinical guideline assistant. Using ONLY the evidence below from the ICMR "
        "Standard Treatment Workflows, write a concise 2-3 sentence summary answering the question. "
        "Keep the bracketed citation numbers. Do not add facts that are not in the evidence.\n\n"
        f"Question: {parsed.raw_question}\nGuideline: {s.primary_guideline}\nEvidence:\n{facts}\n"
    )


def _call_openai(parsed: ParsedQuestion, s: StructuredAnswer) -> str:
    resp = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.openai_api_key}"},
        json={
            "model": settings.openai_model,
            "messages": [{"role": "user", "content": _format_evidence_prompt(parsed, s)}],
            "temperature": 0.1,
        },
        timeout=30.0,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def _call_gemini(parsed: ParsedQuestion, s: StructuredAnswer) -> str:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
        f"?key={settings.gemini_api_key}"
    )
    resp = httpx.post(
        url,
        json={"contents": [{"parts": [{"text": _format_evidence_prompt(parsed, s)}]}]},
        timeout=30.0,
    )
    resp.raise_for_status()
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
