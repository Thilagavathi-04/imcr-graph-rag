from __future__ import annotations

import re
from dataclasses import dataclass, field

from shared.text_utils import CLINICAL_ABBREVIATIONS, canonicalize_entity_name, expand_clinical_terms

_STOPWORDS = {
    "what", "which", "when", "where", "who", "whom", "whose", "why", "how",
    "is", "are", "was", "were", "be", "been", "being", "do", "does", "did",
    "can", "could", "should", "would", "may", "might", "must", "shall", "will",
    "the", "a", "an", "and", "or", "but", "if", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "as", "into", "about", "like", "through",
    "after", "over", "between", "out", "against", "during", "without", "before",
    "under", "around", "among", "according", "icmr", "guideline", "guidelines",
    "stw", "workflow", "patient", "patients", "management", "manage", "treat",
    "treatment", "recommended", "recommendation", "first", "line", "used", "use",
    "give", "given", "tell", "me", "explain", "list", "show", "describe",
    "red", "flag", "flags", "danger", "sign", "signs", "warning", "symptom",
    "symptoms", "investigation", "investigations", "drug", "drugs", "dose",
    "doses", "dosage", "protocol", "initial", "referral", "criteria", "criterion",
    "care", "level", "evaluated", "treated", "diagnosed", "managed", "according",
}

GENERIC_MODIFIERS = {
    "disease", "disorder", "disorders", "syndrome", "acute", "chronic",
    "severe", "mild", "moderate", "early", "late", "adult", "adults",
    "child", "children", "paediatric", "pediatric", "newborn", "infant",
    "image", "guided", "surgical", "medical", "clinical", "therapy",
    "dosing", "city", "population", "recommend", "recommended",
}

_INTENT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("red_flags", re.compile(r"\b(red\s*flags?|danger\s*signs?|warning\s*signs?|emergency|urgent)\b", re.I)),
    ("referral_care_level", re.compile(r"\b(refer|referral|phc|chc|district\s*hospital|primary\s*care|secondary\s*care|tertiary\s*care|care\s*levels?)\b", re.I)),
    ("treatment_drugs", re.compile(r"\b(drugs?|medications?|medicines?|doses?|dosage|regimens?|antibiotics?|therapy|treat|prescribe|mg|iv|oral)\b", re.I)),
    ("investigations", re.compile(r"\b(investigat|diagnos|tests?|lab|imaging|x-ray|cxr|ct|mri|ecg|ultrasound|usg|workup|screen)\b", re.I)),
    ("symptoms", re.compile(r"\b(symptoms?|signs?|present|clinical\s*features?|complaints?)\b", re.I)),
    ("procedures", re.compile(r"\b(procedures?|surgery|surgical|interventions?|resuscitation)\b", re.I)),
]


@dataclass
class ParsedQuestion:
    raw_question: str
    normalized_question: str
    intent: str
    key_terms: list[str] = field(default_factory=list)
    expanded_terms: list[str] = field(default_factory=list)


def understand_question(question: str) -> ParsedQuestion:
    norm = canonicalize_entity_name(question)
    intent = "general_guideline"
    for intent_name, pat in _INTENT_PATTERNS:
        if pat.search(question):
            intent = intent_name
            break

    tokens = re.findall(r"[a-z0-9\-/+]+", norm)
    key_terms = [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]

    # Also build bigrams/trigrams for multi-word clinical conditions
    ngrams: list[str] = []
    for n in (3, 2):
        for i in range(len(key_terms) - n + 1):
            ngrams.append(" ".join(key_terms[i : i + n]))

    expanded = expand_clinical_terms(norm)
    # Add individual key terms and ngrams, prioritizing ngrams and abbreviations
    combined: list[str] = []
    seen: set[str] = set()
    for item in ngrams + key_terms + expanded:
        c = item.strip()
        if c and c not in _STOPWORDS and len(c) >= 2 and c not in seen:
            seen.add(c)
            combined.append(c)

    # Expand any key term that is an abbreviation
    extra: list[str] = []
    for kt in key_terms:
        if kt in CLINICAL_ABBREVIATIONS:
            extra.extend(CLINICAL_ABBREVIATIONS[kt])
    for e in extra:
        if e not in seen:
            seen.add(e)
            combined.append(e)

    return ParsedQuestion(
        raw_question=question,
        normalized_question=norm,
        intent=intent,
        key_terms=key_terms,
        expanded_terms=combined[:20],
    )
