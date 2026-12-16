import hashlib
import re

# Common clinical abbreviations & synonyms in ICMR Standard Treatment Workflows & Guidelines
CLINICAL_ABBREVIATIONS: dict[str, list[str]] = {
    "stemi": ["st-elevation myocardial infarction", "st elevation myocardial infarction", "acute myocardial infarction"],
    "nstemi": ["non-st-elevation myocardial infarction", "non st elevation myocardial infarction"],
    "acs": ["acute coronary syndrome"],
    "cad": ["coronary artery disease"],
    "chf": ["congestive heart failure", "heart failure"],
    "hf": ["heart failure"],
    "htn": ["hypertension", "high blood pressure"],
    "dm": ["diabetes mellitus", "type 2 diabetes mellitus", "t2dm"],
    "t2dm": ["type 2 diabetes mellitus", "diabetes mellitus type 2"],
    "t1dm": ["type 1 diabetes mellitus", "diabetes mellitus type 1"],
    "dka": ["diabetic ketoacidosis"],
    "aki": ["acute kidney injury", "acute renal failure"],
    "ckd": ["chronic kidney disease"],
    "uti": ["urinary tract infection"],
    "aur": ["acute urinary retention"],
    "copd": ["chronic obstructive pulmonary disease"],
    "cap": ["community acquired pneumonia", "community-acquired pneumonia"],
    "ari": ["acute respiratory infection", "acute respiratory infections"],
    "tb": ["tuberculosis", "pulmonary tuberculosis"],
    "ptb": ["pulmonary tuberculosis", "paediatric tuberculosis"],
    "eptb": ["extrapulmonary tuberculosis", "adult extrapulmonary tuberculosis"],
    "tbm": ["tubercular meningitis", "tuberculous meningitis"],
    "mdr-tb": ["multidrug-resistant tuberculosis", "multi-drug resistant tuberculosis"],
    "att": ["antitubercular therapy", "anti-tubercular treatment"],
    "ards": ["acute respiratory distress syndrome"],
    "cva": ["cerebrovascular accident", "stroke"],
    "tia": ["transient ischemic attack"],
    "aes": ["acute encephalitis syndrome"],
    "gbs": ["guillain-barre syndrome", "guillain barre syndrome"],
    "pph": ["postpartum hemorrhage", "postpartum haemorrhage"],
    "hmb": ["heavy menstrual bleeding"],
    "pih": ["pregnancy induced hypertension", "gestational hypertension"],
    "gdm": ["gestational diabetes mellitus"],
    "anc": ["antenatal care", "ante-natal management"],
    "sam": ["severe acute malnutrition"],
    "ors": ["oral rehydration solution", "oral rehydration salts"],
    "osa": ["obstructive sleep apnoea", "obstructive sleep apnea"],
    "mds": ["myelodysplastic syndrome"],
    "cro": ["carbapenem-resistant organisms", "carbapenem resistant organisms"],
    "amr": ["antimicrobial resistance", "antimicrobial use"],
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
    "cbnaat": ["cartridge based nucleic acid amplification test", "xpert mtb/rif"],
    "hba1c": ["glycated hemoglobin", "glycosylated haemoglobin"],
    "bph": ["benign prostatic hyperplasia", "benign prostatic enlargement"],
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
    # British <-> American clinical spelling synonyms
    "diarrhea": ["diarrhoea", "acute watery diarrhoea", "acute gastroenteritis"],
    "diarrhoea": ["diarrhea", "acute gastroenteritis"],
    "hemorrhage": ["haemorrhage"],
    "haemorrhage": ["hemorrhage"],
    "hemoptysis": ["haemoptysis"],
    "haemoptysis": ["hemoptysis"],
    "hematuria": ["haematuria"],
    "haematuria": ["hematuria"],
    "anemia": ["anaemia", "haemolytic anaemia", "iron deficiency anaemia"],
    "anaemia": ["anemia"],
    "otorrhea": ["otorrhoea"],
    "otorrhoea": ["otorrhea"],
    "apnea": ["apnoea", "obstructive sleep apnoea"],
    "apnoea": ["apnea", "obstructive sleep apnea"],
    "edema": ["oedema"],
    "oedema": ["edema"],
}

# Filler / boilerplate / front-matter phrases that must NEVER become KG nodes
FILLER_PATTERNS = [
    r"^page\s*\d+(\s*of\s*\d+)?$",
    r"^standard\s+treatment\s+work(fl|\ufb02)ows?(\s*\(stw\))?(\s+of\s+india)?(\s+for\s+(the\s+)?management\s+of)?$",
    r"^icmr(\s*-\s*dhr)?$",
    r"^department\s+of\s+health\s+research.*$",
    r"^indian\s+council\s+of\s+medical\s+research.*$",
    r"^ministry\s+of\s+health.*$",
    r"^government\s+of\s+india.*$",
    r"^table\s+of\s+contents$",
    r"^contents$",
    r"^abbreviations?$",
    r"^references?$",
    r"^bibliography$",
    r"^disclaimer$",
    r"^copyright.*$",
    r"^all\s+rights\s+reserved.*$",
    r"^suggested\s+citation.*$",
    r"^printed\s+in\s+india.*$",
    r"^advisory\s+committee.*$",
    r"^editorial\s+board.*$",
    r"^expert\s+group.*$",
    r"^list\s+of\s+contributors.*$",
    r"^contributors.*$",
    r"^acknowledg(e)?ments?.*$",
    r"^foreword$",
    r"^preface$",
    r"^p\s*a\s*r\s*t\s*n\s*e\s*r\s*s$",
    r"^introduction$",
    r"^•?\s*introduction$",
    r"^goal$",
    r"^isbn\b.*$",
    r"^issn\b.*$",
    r"^diary\s+no\.?.*$",
    r"^volume\s*\d+.*$",
    r"^vol\.?\s*\d+.*$",
    r"^ICD[-\s]*1[01][-\s:A-Z0-9.]+$",
    r"^table\s*\d+[:.]?$",
    r"^figure\s*\d+[:.]?$",
    r"^fig\.?\s*\d+[:.]?$",
    r"^box\s*\d+[:.]?$",
    r"^annexure\s*[a-z0-9IVX]*$",
    r"^step\s*\d+[:.]?$",
    r"^note:?$",
    r"^yes$",
    r"^no$",
    r"^none$",
    r"^nil$",
    r"^unknown$",
    r"^n/?a$",
    r"^na$",
    r"^-+$",
    r"^\d+([./-]\d+)*$",
    r"^(essential\s+tests|indications|contraindications|ask\s+examine|general\s+measures|"
    r"supportive\s+care|clinical\s+features|investigations|treatment|management|"
    r"follow[\s-]*up|complications|prognosis|prevention|classification|etiology|"
    r"pathophysiology|epidemiology)$",
]
_FILLER_RE = [re.compile(p, re.IGNORECASE) for p in FILLER_PATTERNS]

_ADMIN_AFFILIATION_RE = re.compile(
    r"\b(union\s+minister|minister\s+of\s+(?:state\s+for\s+)?health|director\s+general|"
    r"secretary,?\s*(?:dhr|dept\.?\s*of\s*health)|scientist\s+['\"]?[a-g]['\"]?\b|"
    r"icmr\s+hqrs?\.?|prof\.?\s*(?:&|and)\s*head|head,\s+division\s+of|"
    r"concept\s+and\s+compilation|drafting\s+committee|task\s+force|working\s+group|"
    r"member\s+secretary|chairperson|co-chair|convener|"
    r"(?:lhmc|ucms|mamc|aiims|vmmc|rml|gtb|ilbs),?\s*new\s+delhi|"
    r"mdrf,?\s*chennai|pgimer|jipmer|nimhans|govt\.?\s+of\s+india|mohfw|"
    r"icmr,?\s*new\s+delhi|team\s+lead,?\s*icmr)\b",
    re.I,
)

_DATE_LIKE_RE = re.compile(
    r"^(?:(january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\s*[/,-]?\s*\d{2,4}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}\s+edition)$",
    re.I,
)

_STW_PREFIX_RE = re.compile(
    r"^\s*standard\s+treatment\s+work(?:\ufb02|fl)ows?\s*(?:\(stws?\))?\s*(?:for\s+(?:(?:the\s+)?management\s+of\s+)?)?",
    re.I,
)

_FRAGMENT_END_RE = re.compile(
    r"\b(or|of|and|the|to|with|in|for|a|an|by|on|at|from|than|if|as|is|are|was|were|that|which|who|within|into|per|via)$",
    re.I,
)
_FRAGMENT_START_RE = re.compile(
    r"^(and|or|but|nor|of|for|to|from|by|with|than|then|also|because|whereas|thereby)\b",
    re.I,
)

_BIBLIOGRAPHY_RE = re.compile(
    r"\bet\s+al\.?\b"
    r"|\bdoi\s*:"
    r"|https?://"
    r"|www\."
    r"|\b(eds?|editors?)\)"
    r"|\b(lancet|nejm|n\s+engl\s+j\s+med|jama|bmj|eur\s+heart\s+j|european\s+heart\s+j|indian\s+j\s+med|plos\s+one|cochrane)\b"
    r"|\b\d{4}\s*;\s*\d+\s*(\(\d+\))?\s*:\s*\d+"
    r"|\(\s*(19|20)\d{2}\s*\)\s*\d+\s*[,:]\s*\d+\s*-\s*\d+"
    r"|\bguidelines?\s+for\s+the\s+management\s+of\b.*\b(19|20)\d{2}\b"
    r"|\bpp\.?\s*\d+\s*-\s*\d+"
    r"|\bisbn\b|\bissn\b|\bpmid\b",
    re.I,
)

_FRONT_MATTER_PAGE_CUES = [
    re.compile(r"suggested\s+citation\s*:", re.I),
    re.compile(r"all\s+rights\s+reserved\.\s+no\s+part\s+of\s+these\s+work", re.I),
    re.compile(r"p\s+a\s+r\s+t\s+n\s+e\s+r\s+s", re.I),
    re.compile(r"these\s+stws\s+have\s+been\s+prepared\s+by\s+national\s+experts", re.I),
    re.compile(r"to\s+empower\s+the\s+primary,\s+secondary\s+and\s+tertiary\s+care\s+physicians", re.I),
    re.compile(r"\badvisory\s+committee\b", re.I),
    re.compile(r"\blist\s+of\s+contributors\b", re.I),
    re.compile(r"\beditorial\s+board\b", re.I),
    re.compile(r"\bprinted\s+in\s+india\b", re.I),
    re.compile(r"\bspeciali?ties\s+covered\s+in\s+this\s+edition\b", re.I),
    re.compile(r"\bconcept\s+and\s+compilation\b", re.I),
    re.compile(r"\bunion\s+minister\s+of\s+health\b", re.I),
    re.compile(r"\bdrafting\s+committee\b", re.I),
]


def normalize_whitespace(text: str) -> str:
    s = (text or "").replace("\ufb02", "fl").replace("\ufb01", "fi").replace("\u00ad", "")
    return re.sub(r"\s+", " ", s).strip()


def is_garbled_text(text: str) -> bool:
    """Detect broken PDF font-encoding strings, (cid:...) tokens, or non-Latin symbol soup."""
    if not text:
        return True
    if "(cid:" in text or "\ufffd" in text:
        return True
    # Reject strings containing unexpected non-Latin scripts (e.g. Arabic/symbol corruption from broken PDF cmaps)
    if re.search(r"[\u0600-\u06FF\u0750-\u077F\uE000-\uF8FF]", text):
        return True
    non_space = [ch for ch in text if not ch.isspace() and not ch.isdigit()]
    if not non_space:
        return True
    ascii_letters = sum(1 for ch in non_space if ch.isascii() and ch.isalpha())
    allowed_punct = sum(1 for ch in non_space if ch in "-/+().,;:%'\"&<>≤≥±µμ°")
    if (ascii_letters + allowed_punct) / len(non_space) < 0.85:
        return True
    if ascii_letters / len(non_space) < 0.45:
        return True
    # Detect random mixed-case symbol tokens like "O§ vU j W-§"
    if re.search(r"[A-Za-z]§|§[A-Za-z]", text):
        return True
    return False


def is_bibliography_or_reference(text: str) -> bool:
    if not text:
        return False
    s = normalize_whitespace(text)
    if _BIBLIOGRAPHY_RE.search(s):
        return True
    # Numbered reference entry like "1. Sharma SK, Ryan H..."
    if re.match(r"^\d{1,3}\.\s+[A-Z][a-z]+\s+[A-Z]{1,3}\s*,", s):
        return True
    return False


def is_date_or_front_matter_title(text: str) -> bool:
    s = normalize_whitespace(text).strip(" •-:|.,")
    if not s:
        return True
    if _DATE_LIKE_RE.match(s):
        return True
    for pat in _FILLER_RE:
        if pat.match(s):
            return True
    if re.search(
        r"\b(advisory\s+committee|editorial\s+board|printed\s+in\s+india|all\s+rights\s+reserved|"
        r"suggested\s+citation|acknowledg(e)?ment|foreword|preface|table\s+of\s+contents|"
        r"list\s+of\s+contributors|expert\s+group|ministry\s+of\s+health|department\s+of\s+health\s+research|"
        r"indian\s+council\s+of\s+medical\s+research|diary\s+no|speciali?ties\s+covered)\b",
        s,
        re.I,
    ):
        return True
    if _ADMIN_AFFILIATION_RE.search(s):
        return True
    return False


def is_front_matter_page(text: str) -> bool:
    """Return True if an entire PDF page is cover, copyright, foreword, committee list, or generic STW intro."""
    s = normalize_whitespace(text)
    if len(s) < 60:
        return True
    for pat in _FRONT_MATTER_PAGE_CUES:
        if pat.search(s):
            return True
    # Pure table of contents page (many dotted leaders or "• INTRODUCTION" + short all-caps list)
    if s.count("...") >= 4 or re.search(r"^•\s*INTRODUCTION\b", s, re.I):
        return True
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # Author / committee / ministerial roster pages
    admin_lines = sum(1 for ln in lines[:30] if _ADMIN_AFFILIATION_RE.search(ln))
    if admin_lines >= 3:
        return True
    # Short all-caps TOC entries with no verbs/punctuation
    if len(lines) >= 6:
        toc_lines = sum(
            1 for ln in lines[:25]
            if len(ln) <= 65 and ln.isupper() and not re.search(r"[.,;:]", ln)
        )
        if toc_lines / min(len(lines), 25) >= 0.55:
            return True
    # Pure references / bibliography page
    if lines and re.match(r"^(references|bibliography|further\s+reading)$", lines[0], re.I):
        return True
    bib_lines = sum(1 for ln in lines[:15] if is_bibliography_or_reference(ln))
    if len(lines) >= 4 and bib_lines / min(len(lines), 15) >= 0.5:
        return True
    return False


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
    if len(s) < 3 or len(s) > 320:
        return True
    if len(re.findall(r"[A-Za-z]", s)) < 3:
        return True
    if is_garbled_text(s) or is_date_or_front_matter_title(s) or is_bibliography_or_reference(s):
        return True
    return False


def is_display_fragment(text: str) -> bool:
    """Detect broken/unhelpful fragments; applied BEFORE KG node creation AND at answer rendering."""
    s = normalize_whitespace(text).strip(" •▪➢►-–—")
    if len(s) < 5 or is_filler_or_empty(s):
        return True
    if "|" in s:
        return True
    if s.count("(") != s.count(")") or s.count("[") != s.count("]"):
        return True
    stripped = s.rstrip(" .,;:-")
    if _FRAGMENT_END_RE.search(stripped):
        return True
    if _FRAGMENT_START_RE.search(s):
        return True
    if s.count(":") >= 2:  # multi-colon abbreviation legends
        return True
    words = s.split()
    if len(words) < 2 and len(s) < 8:
        return True
    if s[0].islower() and len(words) < 4:
        return True
    # Reject table numbers / naked measurements with no clinical subject
    if re.match(r"^[\d.,\s/%+-]+(mmhg|mg|ml|kg|yrs?|years?|days?|hrs?|mins?|weeks?|months?)$", s, re.I):
        return True
    return False


_DRUG_PREFIX_STRIP_RE = re.compile(
    r"^(?:tab(?:let)?s?|cap(?:sule)?s?|inj(?:ection)?s?|syp|syrup|susp(?:ension)?|oint(?:ment)?|"
    r"cream|drops?|neb(?:ulization)?|infusion|oral|iv|im|sc|po|topical|inhaled|"
    r"add|start|give|administer|prescribe|continue|consider|use|prefer|first[\s-]*line|second[\s-]*line|"
    r"drug\s*of\s*choice|emp(?:irical)?|prophylaxis)\b[.:/\s-]*",
    re.I,
)

_NON_DRUG_WORDS_RE = re.compile(
    r"\b(blood\s+pressure|heart\s+rate|respiratory\s+rate|temperature|weight|height|age|child|children|"
    r"adult|patient|patients|hospital|clinic|centre|center|ward|icu|refer|referral|transfer|monitor|"
    r"follow[\s-]*up|history|symptom|examination|assessment|diagnosis|investigation|ultrasound|x-ray|"
    r"ct\s+scan|mri|ecg|biopsy|surgery|incision|drainage|catheter|fluid\s+intake|urine\s+output|"
    r"every|weekly|monthly|daily|dose|dosage|table|figure|step|stage|grade|class|score|"
    r"glucose\s+tolerance|tolerance\s+test|hemoglobin|haemoglobin|serum|creatinine|bilirubin|platelet|"
    r"normal|abnormal|positive|negative|mild|moderate|severe|acute|chronic)\b",
    re.I,
)


def clean_and_validate_drug_name(raw_drug: str) -> str | None:
    """Clean formulation prefixes and strictly validate that the candidate is a plausible drug/therapeutic name."""
    s = normalize_whitespace(raw_drug).strip(" •▪➢►-–—:;,()[]0123456789.")
    # Iteratively strip leading verbs/formulations ("Add Tab. Amoxicillin" -> "Amoxicillin")
    for _ in range(3):
        new_s = _DRUG_PREFIX_STRIP_RE.sub("", s).strip(" :;,-()[]")
        if new_s == s:
            break
        s = new_s

    if not s or len(s) < 3 or len(s) > 65:
        return None
    if is_filler_or_empty(s) or is_garbled_text(s):
        return None
    if s.count("(") != s.count(")"):
        s = re.sub(r"[()]", "", s).strip()
    words = s.split()
    if len(words) > 6:
        return None
    if _FRAGMENT_END_RE.search(s) or _FRAGMENT_START_RE.search(s):
        return None
    if _NON_DRUG_WORDS_RE.search(s):
        return None
    # Must start with an uppercase or lowercase ASCII letter and look like a chemical/generic/regimen name
    if not re.match(r"^[A-Za-z][A-Za-z0-9\s/+&-]{2,64}$", s):
        return None
    # Reject pure common English verbs/prepositions
    if s.lower() in {"and", "with", "plus", "then", "after", "before", "until", "over", "under", "only"}:
        return None
    if s.isupper() and len(s) > 6:
        s = s.title()
    else:
        s = s[:1].upper() + s[1:]
    return s


def make_stable_id(prefix: str, *parts: str) -> str:
    raw = "|".join(p.strip().lower() for p in parts if p)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}_{digest}"


_SMALL_WORDS = {"of", "in", "with", "and", "the", "for", "to", "a", "an", "or", "on", "at", "by"}


def _smart_title(text: str) -> str:
    out = []
    for i, tok in enumerate(text.split()):
        if (tok.startswith("(") and tok.endswith(")")) or (tok.isupper() and 2 <= len(tok) <= 5 and tok.lower() not in _SMALL_WORDS and tok not in {"ACUTE", "HEART", "LIVER", "RENAL", "CHEST", "LOWER", "UPPER", "ADULT", "CHILD", "EARLY", "FEVER", "STONE", "ULCER", "TUMOR", "BRAIN", "SPINE", "ANKLE", "FEMUR"}):
            out.append(tok)
        elif i > 0 and tok.lower() in _SMALL_WORDS:
            out.append(tok.lower())
        else:
            out.append(tok[:1].upper() + tok[1:].lower())
    return " ".join(out)


def clean_guideline_name(name: str, source_document: str = "") -> str:
    """Produce a human-readable guideline title for display & KG Guideline nodes."""
    raw = normalize_whitespace(name or "")
    cleaned = _STW_PREFIX_RE.sub("", raw).strip(" -:\u2022|")
    fallback = normalize_whitespace(source_document or raw)
    if (
        not cleaned
        or is_date_or_front_matter_title(cleaned)
        or is_garbled_text(cleaned)
        or len(cleaned) < 4
    ):
        return fallback
    if cleaned.isupper():
        cleaned = _smart_title(cleaned)
    return cleaned


_CONDITION_WRAPPER_RE = re.compile(
    r"^(?:icmr\s+(?:stw|consensus\s+guideline|guideline)\s*[-:]\s*|"
    r"standard\s+treatment\s+workflow\s*(?:\(stw\))?\s*(?:for\s+(?:the\s+)?management\s+of)?\s*|"
    r"image[\s-]+guided\s+(?:management|drainage)\s+of\s*|"
    r"surgical\s+management\s+of\s*|"
    r"diagnosis\s+and\s+management\s+of\s*|"
    r"management\s+of\s*|"
    r"therapies\s+for\s*|"
    r"approach\s+to\s*(?:a\s+patient\s+with\s*)?|"
    r"evaluation\s+of\s*|"
    r"treatment\s+of\s*|"
    r"updated\s+)+",
    re.I,
)

_CONDITION_SUFFIX_RE = re.compile(
    r"(?:\s*[-:]\s*part\s+[ab12]|\s*:\s*a\s+breathless\s+patient|\s+\(\d{4}\))$",
    re.I,
)

_GENERIC_SPECIALTY_NAMES = {
    "cardiology", "pulmonology", "psychiatry", "paediatrics", "pediatrics",
    "neurology", "ent", "dermatology", "gastroenterology", "general surgery",
    "infertility", "neonatology", "oncology", "ophthalmology", "paediatric surgery",
    "ctvs", "interventional radiology", "neurosurgery", "orthopaedics",
    "orthopaedics (trauma & spine)", "orthopaedics (paediatric & infection)",
    "pediatric cardiology", "urology", "obstetrics & gynaecology", "endocrinology",
    "nephrology", "tb investigations & treatment", "antimicrobial use in common syndromes",
}


def extract_condition_from_title(guideline_title: str) -> str | None:
    """Derive a genuine clinical Condition name from a workflow/chapter title (distinct from Guideline)."""
    s = clean_guideline_name(guideline_title)
    for _ in range(3):
        ns = _CONDITION_WRAPPER_RE.sub("", s).strip(" -:|•")
        if ns == s:
            break
        s = ns
    s = _CONDITION_SUFFIX_RE.sub("", s).strip(" -:|•")
    if not s or len(s) < 4 or is_filler_or_empty(s):
        return None
    if s.lower() in _GENERIC_SPECIALTY_NAMES:
        return None
    if s.isupper():
        s = _smart_title(s)
    return s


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
    for abbr, expansions in CLINICAL_ABBREVIATIONS.items():
        for exp in expansions:
            if exp in norm:
                terms.append(abbr)
    seen: set[str] = set()
    unique: list[str] = []
    for t in terms:
        if t not in seen:
            seen.add(t)
            unique.append(t)
    return unique
