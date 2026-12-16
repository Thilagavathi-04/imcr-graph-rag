from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from shared.config import settings
from shared.schemas import ExtractedPage, SourceDocumentMeta
from shared.text_utils import (
    clean_guideline_name,
    is_bibliography_or_reference,
    is_date_or_front_matter_title,
    is_display_fragment,
    is_filler_or_empty,
    is_front_matter_page,
    is_garbled_text,
    normalize_whitespace,
)


class NormalizedPage(BaseModel):
    doc_id: str
    title: str
    source_url: str
    page_number: int
    guideline_name: str
    icd_codes: list[str] = Field(default_factory=list)
    clean_text: str
    sections: dict[str, list[str]] = Field(default_factory=dict)
    table_rows: list[dict[str, Any]] = Field(default_factory=list)
    flowchart_edges: list[dict[str, str]] = Field(default_factory=list)
    extraction_method: str


_SECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("red_flags", re.compile(r"\b(red\s*flags?|danger\s*signs?|warning\s*signs?|alarm\s*features?|emergency\s*signs?)\b", re.I)),
    ("referral_criteria", re.compile(r"\b(referral\s*criteri[ao]n?|when\s*to\s*refer|indications?\s*for\s*referral|refer\s*to\s*(higher|tertiary|secondary|specialist))\b", re.I)),
    ("care_level", re.compile(r"\b(level\s*of\s*care|care\s*level|primary\s*care|secondary\s*care|tertiary\s*care|phc|chc|district\s*hospital)\b", re.I)),
    ("symptoms", re.compile(r"\b(clinical\s*presentation|when\s*to\s*suspect|signs?\s*(and|&)\s*symptoms?|symptoms?|presenting\s*features?|clinical\s*features?|history)\b", re.I)),
    ("investigations", re.compile(r"\b(investigations?|diagnostics?|diagnostic\s*workup|lab(oratory)?\s*tests?|imaging|screening|workup|evaluation)\b", re.I)),
    ("drugs", re.compile(r"\b(pharmacotherapy|drug\s*therapy|medications?|treatment|management|regimen|first[\s-]line|second[\s-]line|antibiotics?|antimicrobial)\b", re.I)),
    ("procedures", re.compile(r"\b(procedures?|interventions?|surgical\s*management|resuscitation|supportive\s*care|non[\s-]pharmacological)\b", re.I)),
    ("recommendations", re.compile(r"\b(recommendations?|follow[\s-]up|monitoring|prevention|counselling|counseling|algorithm|key\s*points?)\b", re.I)),
]

_BOILERPLATE_LINE_RE = re.compile(
    r"^(standard\s+treatment\s+workflow(s)?(\s*\(stw\))?(\s+for\s+(the\s+)?management\s+of)?$|"
    r"icmr\b.*|department\s+of\s+health\s+research.*|ministry\s+of\s+health.*|"
    r"page\s*\d+.*|abbreviations?\s*:?$|references?\s*:?$|keep\s+a\s+high\s+index\s+of\s+suspicion.*|"
    r"this\s+stw\s+has\s+been\s+prepared\s+by.*|disclaimer\s*:?.*)$",
    re.I,
)

_STW_BANNER_RE = re.compile(
    r"standard\s+treatment\s+work(?:fl|\ufb02)ows?\s*(?:\(stws?\))?\s*(?:for\s+(?:the\s+)?management\s+of)?\s*[:|-]?\s*(.*)$",
    re.I,
)

_ICD_RE = re.compile(r"\bICD[-\s]*1[01][-\s:]*([A-Z0-9.]+(?:-[A-Z0-9.]+)?)\b", re.I)


def clean_raw_text(text: str) -> str:
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    lines: list[str] = []
    in_references_tail = False

    for raw_line in text.splitlines():
        line = normalize_whitespace(raw_line)
        if not line:
            continue
        if re.match(r"^(references?|bibliography|further\s+reading|suggested\s+reading)\s*:?$", line, re.I):
            in_references_tail = True
            continue
        if in_references_tail:
            # Stop skipping if a major clinical section starts again on multi-column layout
            if any(pat.search(line) and len(line) < 60 for _, pat in _SECTION_PATTERNS):
                in_references_tail = False
            else:
                continue
        if _BOILERPLATE_LINE_RE.match(line):
            continue
        if is_date_or_front_matter_title(line) or is_bibliography_or_reference(line) or is_garbled_text(line):
            continue
        lines.append(line)
    return "\n".join(lines)


def _valid_topic_candidate(txt: str) -> bool:
    s = normalize_whitespace(txt).strip(" -:|•")
    if len(s) < 4 or len(s) > 105:
        return False
    if s.endswith("."):
        return False
    if is_date_or_front_matter_title(s) or is_garbled_text(s) or is_bibliography_or_reference(s):
        return False
    if _ICD_RE.fullmatch(s):
        return False
    # Avoid picking generic section headers or drug lines as a guideline title
    if re.match(
        r"^(when\s+to\s+suspect|clinical\s+presentation|investigations?|management|treatment|"
        r"red\s+flags?|referral\s+criteria|follow[\s-]*up|introduction|goal|note|caution|"
        r"first\s+line|second\s+line|step\s+\d|table\s+\d|box\s+\d|fig(ure)?\s+\d|"
        r"chapter[\s-]*\d+|section[\s-]*\d+|unit[\s-]*\d+|part[\s-]*[ab12]|"
        r"add\s+|start\s+|give\s+|dose\s+|inj\.|tab\.|cap\.)\b",
        s,
        re.I,
    ):
        return False
    if re.search(r"\b\d+\s*(mg|mcg|µg|ml|iu|puffs?|tabs?)\b", s, re.I):
        return False
    return True


def detect_guideline_name(page: ExtractedPage, clean_text: str, fallback_title: str) -> str:
    """Accurately detect the workflow/guideline topic name without dates, front-matter, or garbled text."""
    top_blocks = sorted(
        [b for b in page.blocks if float(b.get("y0", 999)) < 225],
        key=lambda b: (float(b.get("y0", 0)), float(b.get("x0", 0))),
    )

    # 1. Explicit STW banner matching ("Standard Treatment Workflow (STW) [for the Management of] <TOPIC>")
    for idx, blk in enumerate(top_blocks):
        txt = normalize_whitespace(blk.get("text", ""))
        m = _STW_BANNER_RE.search(txt)
        if m:
            inline_topic = normalize_whitespace(m.group(1)).strip(" -:|•")
            if _valid_topic_candidate(inline_topic):
                return clean_guideline_name(inline_topic, page.title)
            # Topic is in the next 1-2 centered banner blocks immediately below
            for nxt in top_blocks[idx + 1 : idx + 4]:
                ntxt = normalize_whitespace(nxt.get("text", ""))
                ntxt = _ICD_RE.sub("", ntxt).strip(" -:|•")
                if _valid_topic_candidate(ntxt):
                    return clean_guideline_name(ntxt, page.title)

    # 2. For multi-page clinical guidelines (non-STW posters), look for clean chapter/syndrome headings near top
    for blk in top_blocks[:5]:
        if float(blk.get("y0", 999)) > 140:
            break
        txt = normalize_whitespace(blk.get("text", ""))
        txt = re.sub(r"^(?:chapter|section|unit)\s+\d+[:.\s-]*", "", txt, flags=re.I)
        txt = re.sub(r"^\d+(?:\.\d+){0,2}\s+", "", txt).strip()
        if (
            _valid_topic_candidate(txt)
            and not is_display_fragment(txt)
            and (txt.isupper() or txt.istitle())
            and 5 <= len(txt) <= 80
        ):
            return clean_guideline_name(txt, page.title)

    return fallback_title


def segment_into_sections(clean_text: str) -> dict[str, list[str]]:
    """Segment page text into clinical sections."""
    sections: dict[str, list[str]] = {
        "symptoms": [],
        "investigations": [],
        "drugs": [],
        "procedures": [],
        "red_flags": [],
        "referral_criteria": [],
        "care_level": [],
        "recommendations": [],
        "general": [],
    }
    current = "general"

    for line in clean_text.splitlines():
        sub_items = re.split(r"(?:^|\s)[•▪➢►]\s*", line)
        for item in sub_items:
            item = normalize_whitespace(item.lstrip("-*•▪➢► "))
            if not item or len(item) < 4:
                continue
            if is_bibliography_or_reference(item) or is_garbled_text(item):
                continue

            matched_section = None
            for sec_name, pat in _SECTION_PATTERNS:
                if pat.search(item) and len(item) <= 110:
                    matched_section = sec_name
                    break

            if matched_section:
                current = matched_section
                if ":" in item:
                    after = normalize_whitespace(item.split(":", 1)[1])
                    if len(after) >= 5 and not is_filler_or_empty(after):
                        sections[current].append(after)
            else:
                sections[current].append(item)

    return sections


def normalize_tables(tables: list[list[list[str]]]) -> list[dict[str, Any]]:
    """Convert extracted 2D tables into clean structured row records with headers."""
    rows_out: list[dict[str, Any]] = []
    for tbl in tables:
        if len(tbl) < 2:
            for r in tbl:
                cells = [
                    normalize_whitespace(c)
                    for c in r
                    if c and not is_filler_or_empty(c) and not is_garbled_text(c)
                ]
                if cells:
                    rows_out.append({"headers": [], "cells": cells, "pairs": {}})
            continue
        headers = [normalize_whitespace(h) for h in tbl[0]]
        for r in tbl[1:]:
            cells = [normalize_whitespace(c) for c in r]
            if not any(cells):
                continue
            if all(is_filler_or_empty(c) for c in cells if c):
                continue
            row_dict = {
                "headers": headers,
                "cells": [c for c in cells if c and not is_garbled_text(c)],
                "pairs": {
                    headers[i]: cells[i]
                    for i in range(min(len(headers), len(cells)))
                    if headers[i] and cells[i] and not is_garbled_text(headers[i]) and not is_garbled_text(cells[i])
                },
            }
            if row_dict["cells"]:
                rows_out.append(row_dict)
    return rows_out


def normalize_document(extracted_jsonl: Path, seen_page_hashes: set[str]) -> list[NormalizedPage]:
    pages_out: list[NormalizedPage] = []
    current_topic: str | None = None

    with extracted_jsonl.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            ep = ExtractedPage(**json.loads(line))
            if is_front_matter_page(ep.text):
                continue

            clean = clean_raw_text(ep.text)
            if len(clean) < 45 and not ep.tables:
                continue

            # Page-level content deduplication across corpus
            fp = hashlib.sha256(re.sub(r"\W+", "", clean.lower())[:1500].encode("utf-8")).hexdigest()
            if fp in seen_page_hashes:
                continue
            seen_page_hashes.add(fp)

            fallback = current_topic or clean_guideline_name(ep.title, ep.title)
            guideline_name = detect_guideline_name(ep, clean, fallback_title=fallback)
            current_topic = guideline_name

            icd_codes = sorted(set(_ICD_RE.findall(ep.text)))[:5]
            sections = segment_into_sections(clean)
            table_rows = normalize_tables(ep.tables)

            pages_out.append(
                NormalizedPage(
                    doc_id=ep.doc_id,
                    title=ep.title,
                    source_url=ep.source_url,
                    page_number=ep.page_number,
                    guideline_name=guideline_name,
                    icd_codes=icd_codes,
                    clean_text=clean,
                    sections=sections,
                    table_rows=table_rows,
                    flowchart_edges=ep.flowchart_edges,
                    extraction_method=ep.extraction_method,
                )
            )
    return pages_out


def run_normalization(
    extracted_dir: Path | None = None,
    manifest_path: Path | None = None,
) -> list[NormalizedPage]:
    ext_dir = extracted_dir or settings.extracted_dir
    m_path = manifest_path or (settings.raw_pdfs_dir / "manifest_sources.json")
    active_doc_ids = {
        SourceDocumentMeta(**item).doc_id
        for item in json.loads(m_path.read_text(encoding="utf-8"))
    }

    all_pages: list[NormalizedPage] = []
    seen_page_hashes: set[str] = set()

    for doc_id in sorted(active_doc_ids):
        jsonl_file = ext_dir / f"{doc_id}.jsonl"
        if not jsonl_file.exists():
            continue
        norm_pages = normalize_document(jsonl_file, seen_page_hashes)
        all_pages.extend(norm_pages)

    norm_out = ext_dir / "all_normalized.jsonl"
    with norm_out.open("w", encoding="utf-8") as f:
        for npage in all_pages:
            f.write(npage.model_dump_json() + "\n")
    print(f"[Normalization] Normalized {len(all_pages)} unique clinical pages -> {norm_out}")
    return all_pages


if __name__ == "__main__":
    run_normalization()
