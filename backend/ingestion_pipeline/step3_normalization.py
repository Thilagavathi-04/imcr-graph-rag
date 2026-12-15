from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from shared.config import settings
from shared.schemas import ExtractedPage
from shared.text_utils import is_filler_or_empty, normalize_whitespace


class NormalizedPage(BaseModel):
    doc_id: str
    title: str
    source_url: str
    page_number: int
    guideline_name: str
    clean_text: str
    sections: dict[str, list[str]] = Field(default_factory=dict)
    table_rows: list[dict[str, Any]] = Field(default_factory=list)
    extraction_method: str


_SECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("red_flags", re.compile(r"\b(red\s*flags?|danger\s*signs?|warning\s*signs?|alarm\s*features?|emergency\s*signs?)\b", re.I)),
    ("referral_criteria", re.compile(r"\b(referral\s*criteri[ao]n?|when\s*to\s*refer|indications?\s*for\s*referral|refer\s*to\s*(higher|tertiary|secondary|specialist))\b", re.I)),
    ("care_level", re.compile(r"\b(level\s*of\s*care|care\s*level|primary\s*care|secondary\s*care|tertiary\s*care|phc|chc|district\s*hospital)\b", re.I)),
    ("symptoms", re.compile(r"\b(clinical\s*presentation|signs?\s*(and|&)\s*symptoms?|symptoms?|presenting\s*features?|clinical\s*features?|history)\b", re.I)),
    ("investigations", re.compile(r"\b(investigations?|diagnostics?|diagnostic\s*workup|lab(oratory)?\s*tests?|imaging|screening|workup)\b", re.I)),
    ("drugs", re.compile(r"\b(pharmacotherapy|drug\s*therapy|medications?|treatment|management|regimen|first[\s-]line|second[\s-]line|antibiotics?)\b", re.I)),
    ("procedures", re.compile(r"\b(procedures?|interventions?|surgical\s*management|resuscitation|supportive\s*care|non[\s-]pharmacological)\b", re.I)),
    ("recommendations", re.compile(r"\b(recommendations?|follow[\s-]up|monitoring|prevention|counselling|counseling|algorithm)\b", re.I)),
]

_BOILERPLATE_LINE_RE = re.compile(
    r"^(standard treatment workflow.*|icmr.*|department of health research.*|page \d+.*|abbreviations.*|keep a high index of suspicion.*)$",
    re.I,
)


def clean_raw_text(text: str) -> str:
    # Join hyphenated line breaks
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    lines = []
    for raw_line in text.splitlines():
        line = normalize_whitespace(raw_line)
        if not line:
            continue
        if _BOILERPLATE_LINE_RE.match(line):
            continue
        lines.append(line)
    return "\n".join(lines)


def detect_guideline_name(page: ExtractedPage, clean_text: str) -> str:
    """Detect the specific clinical guideline/topic name on this page."""
    # Check top blocks first (ICMR STWs put the condition title at y0 < 160 in uppercase or title case)
    for blk in page.blocks[:6]:
        txt = normalize_whitespace(blk.get("text", ""))
        if not txt or is_filler_or_empty(txt):
            continue
        if _BOILERPLATE_LINE_RE.match(txt):
            continue
        if re.search(r"standard treatment workflow|icmr|department of health|volume\s*\d", txt, re.I):
            continue
        if 4 <= len(txt) <= 100 and not txt.endswith("."):
            return txt

    # Fallback to first meaningful line
    for line in clean_text.splitlines()[:8]:
        if 4 <= len(line) <= 100 and not is_filler_or_empty(line):
            return line
    return page.title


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
        # Split bullet items if multiple bullets on one line
        sub_items = re.split(r"(?:^|\s)[•▪➢►]\s*", line)
        for item in sub_items:
            item = normalize_whitespace(item.lstrip("-*•▪➢► "))
            if not item or len(item) < 3:
                continue

            matched_section = None
            for sec_name, pat in _SECTION_PATTERNS:
                if pat.search(item) and len(item) <= 120:
                    matched_section = sec_name
                    break

            if matched_section:
                current = matched_section
                # If the heading line also has content after ':', keep it
                if ":" in item:
                    after = normalize_whitespace(item.split(":", 1)[1])
                    if len(after) >= 4:
                        sections[current].append(after)
            else:
                sections[current].append(item)

    return sections


def normalize_tables(tables: list[list[list[str]]]) -> list[dict[str, Any]]:
    """Convert extracted 2D tables into structured row records with headers."""
    rows_out: list[dict[str, Any]] = []
    for tbl in tables:
        if len(tbl) < 2:
            # Single-row or key-value table
            for r in tbl:
                cells = [c for c in r if c and not is_filler_or_empty(c)]
                if cells:
                    rows_out.append({"headers": [], "cells": cells})
            continue
        headers = [normalize_whitespace(h) for h in tbl[0]]
        for r in tbl[1:]:
            cells = [normalize_whitespace(c) for c in r]
            if not any(cells):
                continue
            row_dict = {
                "headers": headers,
                "cells": cells,
                "pairs": {
                    headers[i]: cells[i]
                    for i in range(min(len(headers), len(cells)))
                    if headers[i] and cells[i]
                },
            }
            rows_out.append(row_dict)
    return rows_out


def normalize_document(extracted_jsonl: Path) -> list[NormalizedPage]:
    pages_out: list[NormalizedPage] = []
    with extracted_jsonl.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            ep = ExtractedPage(**json.loads(line))
            clean = clean_raw_text(ep.text)
            if len(clean) < 20 and not ep.tables:
                continue
            guideline_name = detect_guideline_name(ep, clean)
            sections = segment_into_sections(clean)
            table_rows = normalize_tables(ep.tables)
            pages_out.append(
                NormalizedPage(
                    doc_id=ep.doc_id,
                    title=ep.title,
                    source_url=ep.source_url,
                    page_number=ep.page_number,
                    guideline_name=guideline_name,
                    clean_text=clean,
                    sections=sections,
                    table_rows=table_rows,
                    extraction_method=ep.extraction_method,
                )
            )
    return pages_out


def run_normalization(extracted_dir: Path | None = None) -> list[NormalizedPage]:
    ext_dir = extracted_dir or settings.extracted_dir
    all_pages: list[NormalizedPage] = []
    for jsonl_file in sorted(ext_dir.glob("*.jsonl")):
        if jsonl_file.name.endswith("_normalized.jsonl"):
            continue
        norm_pages = normalize_document(jsonl_file)
        all_pages.extend(norm_pages)
    norm_out = ext_dir / "all_normalized.jsonl"
    with norm_out.open("w", encoding="utf-8") as f:
        for npage in all_pages:
            f.write(npage.model_dump_json() + "\n")
    print(f"[Normalization] Normalized {len(all_pages)} pages -> {norm_out}")
    return all_pages


if __name__ == "__main__":
    run_normalization()
