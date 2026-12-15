import hashlib
import re

# Common clinical abbreviations & synonyms in ICMR Standard Treatment Workflows
CLINICAL_ABBREVIATIONS: dict[str, list[str]] = {
    "stemi": ["st-elevation myocardial infarction", "st elevation myocardial infarction", "acute myocardial infarction"],
    "nstemi": ["non-st-elevation myocardial infarction", "non st elevation myocardial infarction"],
    "acs": ["acute coronary syndrome"],
    "cad": ["coronary artery disease"],
    "chf": ["congestive heart failure", "heart failure"],
    "hf": ["heart failure"],
    "htn": ["hypertension", "high blood pressure"],
    "dm": ["diabetes mellitus", "type 2 diabetes mellitus", "t2dm"],
    "t2dm": ["type 2 diabetes mellitus", "diabetes mellitus"],
    "t1dm": ["type 1 diabetes mellitus"],
    "dka": ["diabetic ketoacidosis"],
    "aki": ["acute kidney injury", "acute renal failure"],
    "ckd": ["chronic kidney disease"],
    "uti": ["urinary tract infection"],
    "copd": ["chronic obstructive pulmonary disease"],
    "cap": ["community acquired pneumonia", "community-acquired pneumonia"],
    "tb": ["tuberculosis", "pulmonary tuberculosis"],
    "eptb": ["extrapulmonary tuberculosis"],
    "mdr-tb": ["multidrug-resistant tuberculosis", "multi-drug resistant tuberculosis"],
    "ards": ["acute respiratory distress syndrome"],
    "cva": ["cerebrovascular accident", "stroke"],
    "tia": ["transient ischemic attack"],
    "gbs": ["guillain-barre syndrome", "guillain barre syndrome"],
    "pph": ["postpartum hemorrhage", "postpartum haemorrhage"],
    "pih": ["pregnancy induced hypertension", "gestational hypertension"],
    "gdm": ["gestational diabetes mellitus"],
    "anc": ["antenatal care"],
    "sam": ["severe acute malnutrition"],
    "ors": ["oral rehydration solution", "oral rehydration salts"],
    "iv": ["intravenous"],
    "im": ["intramuscular"],
    "po": ["oral", "per os"],
    "od": ["once daily"],
    "bd": ["twice daily"],
    "tds": ["three times daily"],
    "qid": ["four times daily"],
    "cbc": ["complete blood count"],
    "ecg": ["electrocardiogram", "electrocardiography"],
    "ekg": ["electrocardiogram"],
    "lft": ["liver function test", "liver function tests"],
    "rft": ["renal function test", "kidney function test"],
    "kft": ["kidney function test", "renal function test"],
    "cxr": ["chest x-ray", "chest radiograph"],
    "ct": ["computed tomography"],
    "mri": ["magnetic resonance imaging"],
    "usg": ["ultrasonography", "ultrasound"],
    "abg": ["arterial blood gas"],
    "esr": ["erythrocyte sedimentation rate"],
    "crp": ["c-reactive protein"],
    "hba1c": ["glycated hemoglobin", "glycosylated haemoglobin"],
    "bph": ["benign prostatic hyperplasia"],
    "gerd": ["gastroesophageal reflux disease"],
    "pud": ["peptic ulcer disease"],
    "ibd": ["inflammatory bowel disease"],
    "sle": ["systemic lupus erythematosus"],
    "ra": ["rheumatoid arthritis"],
    "oa": ["osteoarthritis"],
    "dvt": ["deep vein thrombosis"],
    "pe": ["pulmonary embolism"],
    "af": ["atrial fibrillation"],
    "svt": ["supraventricular tachycardia"],
    "vt": ["ventricular tachycardia"],
    "phc": ["primary health centre", "primary health center"],
    "chc": ["community health centre", "community health center"],
    "dh": ["district hospital"],
    "icu": ["intensive care unit"],
    "nicu": ["neonatal intensive care unit"],
    "picu": ["pediatric intensive care unit"],
    "ent": ["ear nose throat", "otorhinolaryngology"],
    "obg": ["obstetrics and gynaecology", "obstetrics and gynecology"],
    "gi": ["gastrointestinal"],
    "cns": ["central nervous system"],
    "bmi": ["body mass index"],
    "bp": ["blood pressure"],
    "hr": ["heart rate"],
    "rr": ["respiratory rate"],
    "spo2": ["oxygen saturation"],
}

# Filler / boilerplate phrases that must NOT become KG nodes
FILLER_PATTERNS = [
    r"^page\s*\d+(\s*of\s*\d+)?$",
    r"^standard treatment workflow(s)?$",
    r"^icmr(\s*-\s*dhr)?$",
    r"^department of health research$",
    r"^indian council of medical research$",
    r"^ministry of health",
    r"^table of contents$",
    r"^abbreviations$",
    r"^references$",
    r"^disclaimer$",
    r"^copyright",
    r"^isbn",
    r"^volume\s*\d+$",
    r"^note:?$",
    r"^none$",
    r"^nil$",
    r"^n/?a$",
    r"^na$",
    r"^-+$",
    r"^\d+$",
]
_FILLER_RE = [re.compile(p, re.IGNORECASE) for p in FILLER_PATTERNS]


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def canonicalize_entity_name(name: str) -> str:
    cleaned = normalize_whitespace(name).lower()
    cleaned = re.sub(r"[\u2010-\u2015]", "-", cleaned)
    cleaned = re.sub(r"[^\w\s\-/+().%]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def is_filler_or_empty(text: str) -> bool:
    if not text:
        return True
    s = normalize_whitespace(text)
    if len(s) < 2 or len(s) > 350:
        return True
    # Must contain at least 2 alphabetic characters
    if len(re.findall(r"[A-Za-z]", s)) < 2:
        return True
    for pat in _FILLER_RE:
        if pat.match(s):
            return True
    return False


def make_stable_id(prefix: str, *parts: str) -> str:
    raw = "|".join(p.strip().lower() for p in parts if p)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}_{digest}"


_STW_PREFIX_RE = re.compile(
    r"^\s*standard\s+treatment\s+work(?:\ufb02|fl)ow\s*(?:\(stw\))?\s*(?:for\s+(?:the\s+)?management\s+of)?\s*",
    re.I,
)
_DATE_LIKE_RE = re.compile(
    r"^(january|february|march|april|may|june|july|august|september|october|november|december)\s*/?\s*\d{4}$",
    re.I,
)


def clean_guideline_name(name: str, source_document: str = "") -> str:
    """Produce a human-readable guideline title for display (provenance fields remain untouched)."""
    raw = normalize_whitespace((name or "").replace("\ufb02", "fl"))
    cleaned = _STW_PREFIX_RE.sub("", raw).strip(" -:\u2022")
    fallback = normalize_whitespace(source_document or raw)
    if not cleaned or _DATE_LIKE_RE.match(cleaned) or len(cleaned) < 4 or cleaned.startswith("\u2022"):
        return fallback
    # Reject garbled OCR titles (low ratio of ASCII letters)
    letters = sum(1 for ch in cleaned if ch.isascii() and ch.isalpha())
    if letters / max(1, len(cleaned)) < 0.6:
        return fallback
    if cleaned.isupper():
        cleaned = _smart_title(cleaned)
    return cleaned


_SMALL_WORDS = {"of", "in", "with", "and", "the", "for", "to", "a", "an", "or", "on", "at", "by"}


def _smart_title(text: str) -> str:
    out = []
    for i, tok in enumerate(text.split()):
        if tok.startswith("(") and tok.endswith(")"):
            out.append(tok)  # keep acronyms like (STEMI)
        elif i > 0 and tok.lower() in _SMALL_WORDS:
            out.append(tok.lower())
        else:
            out.append(tok[:1].upper() + tok[1:].lower())
    return " ".join(out)


_FRAGMENT_END_RE = re.compile(r"\b(or|of|and|the|to|with|in|for|a|an|by|on|at|from|than|if)$", re.I)
_REFERENCE_RE = re.compile(r"\bet al\b|\bdoi\b|https?://|\beds\)|\bguidelines? for the management\b|\bjournal\b", re.I)


def is_display_fragment(text: str) -> bool:
    """Detect broken/unhelpful fragments that should not be shown as answer bullets."""
    s = normalize_whitespace(text)
    if len(s) < 6 or is_filler_or_empty(s):
        return True
    if s.count("(") != s.count(")"):
        return True
    if _FRAGMENT_END_RE.search(s.rstrip(" .,;:-")):
        return True
    if _REFERENCE_RE.search(s):
        return True
    if _DATE_LIKE_RE.match(s):
        return True
    if s.count(":") >= 2:  # abbreviation legends e.g. "HFrEF: ...; STEMI: ..."
        return True
    if "|" in s:  # flattened table header rows
        return True
    if re.search(r"\b(19|20)\d{2}\b.*\d+\s*-\s*\d+", s) or re.search(r"\bheart j\b|\blancet\b|\bjama\b", s, re.I):
        return True
    words = s.split()
    if len(words) < 2:
        return True
    if s[0].islower() and len(words) < 4:  # continuation fragments e.g. "in last 6 months"
        return True
    return False


def expand_clinical_terms(text: str) -> list[str]:
    """Return original tokens/phrases plus expanded clinical synonyms/abbreviations."""
    norm = canonicalize_entity_name(text)
    terms: list[str] = []
    if norm:
        terms.append(norm)
    tokens = re.findall(r"[a-z0-9\-/+]+", norm)
    for tok in tokens:
        if tok in CLINICAL_ABBREVIATIONS:
            terms.extend(CLINICAL_ABBREVIATIONS[tok])
    # Reverse lookup: if full form appears, add abbreviation
    for abbr, expansions in CLINICAL_ABBREVIATIONS.items():
        for exp in expansions:
            if exp in norm:
                terms.append(abbr)
    # Deduplicate preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for t in terms:
        if t not in seen:
            seen.add(t)
            unique.append(t)
    return unique
