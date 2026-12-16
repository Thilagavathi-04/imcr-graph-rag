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
    "stw", "workflow", "workflows", "standard", "patient", "patients", "management",
    "manage", "managed", "treat", "treated", "treatment", "recommended", "recommend",
    "recommendation", "recommendations", "first", "second", "line", "used", "use",
    "give", "given", "tell", "me", "explain", "list", "show", "describe",
    "red", "flag", "flags", "danger", "sign", "signs", "warning", "symptom",
    "symptoms", "investigation", "investigations", "drug", "drugs", "medication",
    "medications", "medicine", "medicines", "dose", "doses", "dosage", "protocol",
    "schedule", "initial", "referral", "refer", "criteria", "criterion", "care",
    "level", "levels", "evaluated", "evaluate", "diagnosed", "diagnose", "diagnostic",
    "investigated", "investigate", "approach", "india", "indian",
}

# Generic clinical adjectives/nouns that appear across many diseases and must NEVER
# alone justify answering an out-of-scope disease/drug question
GENERIC_MODIFIERS = {
    "disease", "diseases", "disorder", "disorders", "syndrome", "syndromes",
    "acute", "chronic", "severe", "mild", "moderate", "early", "late",
    "adult", "adults", "child", "children", "paediatric", "pediatric",
    "newborn", "neonatal", "infant", "infants", "men", "women", "female", "male",
    "image", "guided", "intervention", "interventional", "surgical", "surgery",
    "medical", "clinical", "therapy", "dosing", "city", "population",
    "infection", "infections", "infectious", "fever", "hemorrhagic", "haemorrhagic",
    "viral", "bacterial", "fungal", "weight", "loss", "gain", "pain", "bleeding",
    "failure", "injury", "attack", "stage", "type", "primary", "secondary", "tertiary",
    "post", "exposure", "prophylaxis", "vaccine", "vaccination", "benign", "common",
    "bronchial",
    # Specialty names (mentions like "in neurology" or "in paediatrics" frame context, not the condition)
    "cardiology", "pulmonology", "psychiatry", "neurology", "ent", "dermatology",
    "gastroenterology", "oncology", "ophthalmology", "orthopaedics", "orthopedics",
    "urology", "nephrology", "endocrinology", "obg", "gynaecology", "gynecology",
    "obstetrics", "radiology", "neurosurgery", "ctvs",
}

_INTENT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("red_flags", re.compile(r"\b(red\s*flags?|danger\s*signs?|warning\s*signs?|emergency|urgent)\b", re.I)),
    ("referral_care_level", re.compile(r"\b(refer|referral|phc|chc|district\s*hospital|primary\s*care|secondary\s*care|tertiary\s*care|care\s*levels?)\b", re.I)),
    ("treatment_drugs", re.compile(r"\b(drugs?|medications?|medicines?|doses?|dosage|regimens?|antibiotics?|therapy|treat|prescribe|mg|iv|oral)\b", re.I)),
    ("investigations", re.compile(r"\b(investigat|diagnos|tests?|lab|imaging|x-ray|cxr|ct|mri|ecg|ultrasound|usg|workup|screen)\b", re.I)),
    ("symptoms", re.compile(r"\b(symptoms?|signs?|present|clinical\s*features?|complaints?)\b", re.I)),
    ("procedures", re.compile(r"\b(procedures?|surgery|surgical|interventions?|resuscitation|algorithm|flowchart)\b", re.I)),
]


@dataclass
class ParsedQuestion:
    raw_question: str
    normalized_question: str
    intent: str
    key_terms: list[str] = field(default_factory=list)
    specific_terms: list[str] = field(default_factory=list)
    specific_phrases: list[str] = field(default_factory=list)
    expanded_terms: list[str] = field(default_factory=list)
    concept_groups: list[list[str]] = field(default_factory=list)


def understand_question(question: str) -> ParsedQuestion:
    norm = canonicalize_entity_name(question)
    intent = "general_guideline"
    for intent_name, pat in _INTENT_PATTERNS:
        if pat.search(question):
            intent = intent_name
            break

    raw_tokens = re.findall(r"[a-z0-9\-/+]+", norm)
    key_terms = [t.strip("-/+") for t in raw_tokens if len(t.strip("-/+")) >= 2 and t.strip("-/+") not in _STOPWORDS]

    # Specific non-generic clinical tokens (also filter hyphenated combinations of generic modifiers like "image-guided")
    specific_terms = [
        t for t in key_terms
        if t not in GENERIC_MODIFIERS
        and not ("-" in t and t not in CLINICAL_ABBREVIATIONS and all(part in GENERIC_MODIFIERS or part in _STOPWORDS for part in t.split("-")))
    ]

    # Multi-word phrases from consecutive key_terms (captures "heart failure", "respiratory failure",
    # "fever in children", "acute kidney injury", "gall stone", "sore throat", "vaginal bleeding")
    specific_phrases: list[str] = []
    for n in (3, 2):
        for i in range(len(key_terms) - n + 1):
            window = key_terms[i : i + n]
            # Keep phrase if at least one word is specific OR it's a 2+ word clinical syndrome
            # (excluding pure specialty/generic pairs like "acute disease")
            phrase = " ".join(window)
            if any(w not in GENERIC_MODIFIERS for w in window) or phrase in {
                "heart failure", "liver failure", "renal failure", "kidney injury",
                "acute kidney injury", "chronic kidney disease", "vaginal bleeding",
                "heavy menstrual bleeding", "fever in children", "severe pneumonia",
                "neck pain", "back pain", "head injury", "chest pain",
            }:
                specific_phrases.append(phrase)

    # Build concept groups: each specific_term gets its synonym/abbreviation equivalence class
    # so coverage checks test whether EVERY distinct clinical concept in the query is supported
    concept_groups: list[list[str]] = []
    seen_concepts: set[str] = set()
    for st in specific_terms:
        if st in seen_concepts:
            continue
        equiv = [st]
        if st in CLINICAL_ABBREVIATIONS:
            equiv.extend(CLINICAL_ABBREVIATIONS[st])
        for abbr, exps in CLINICAL_ABBREVIATIONS.items():
            if any(st == exp or st in exp.split() for exp in exps) and st == abbr:
                equiv.append(abbr)
        seen_concepts.add(st)
        concept_groups.append(list(dict.fromkeys(equiv)))

    # If the question had ONLY compound generic terms (e.g., "fever in children" or "vaginal bleeding"),
    # use the multi-word phrase itself as the required concept group
    if not concept_groups and specific_phrases:
        concept_groups.append(specific_phrases[:2])

    expanded = expand_clinical_terms(norm)
    combined: list[str] = []
    seen: set[str] = set()
    for item in specific_phrases + specific_terms + expanded + key_terms:
        c = item.strip()
        if c and c not in _STOPWORDS and len(c) >= 2 and c not in seen:
            seen.add(c)
            combined.append(c)

    for st in specific_terms:
        for exp in CLINICAL_ABBREVIATIONS.get(st, []):
            if exp not in seen:
                seen.add(exp)
                combined.insert(0, exp)

    return ParsedQuestion(
        raw_question=question,
        normalized_question=norm,
        intent=intent,
        key_terms=key_terms,
        specific_terms=specific_terms,
        specific_phrases=specific_phrases,
        expanded_terms=combined[:24],
        concept_groups=concept_groups,
    )
