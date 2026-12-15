from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import pdfplumber
import pymupdf
from PIL import Image

from shared.config import settings
from shared.schemas import ExtractedPage, SourceDocumentMeta
from shared.text_utils import normalize_whitespace

# Lazy singleton for PaddleOCR so it loads only when needed
_PADDLE_OCR_INSTANCE = None


def _get_paddle_ocr():
    global _PADDLE_OCR_INSTANCE
    if _PADDLE_OCR_INSTANCE is None:
        os.environ.setdefault("DISABLE_MODEL_SOURCE_CHECK", "True")
        os.environ.setdefault("FLAGS_use_mkldnn", "0")
        from paddleocr import PaddleOCR

        _PADDLE_OCR_INSTANCE = PaddleOCR(
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            lang="en",
        )
    return _PADDLE_OCR_INSTANCE


def _sort_blocks_multicolumn(blocks: list[tuple], page_width: float) -> list[dict[str, Any]]:
    """Sort PyMuPDF text blocks respecting multi-column layouts (left column then right column)."""
    text_blocks = []
    mid_x = page_width * 0.5
    for b in blocks:
        if len(b) < 5:
            continue
        x0, y0, x1, y1, text = b[0], b[1], b[2], b[3], b[4]
        if b[6] != 0 if len(b) > 6 else False:
            continue
        cleaned = normalize_whitespace(text)
        if not cleaned:
            continue
        # Full-width header/banner vs left column vs right column
        width = x1 - x0
        if width > page_width * 0.65:
            col_group = 0 if y0 < 120 else 3  # top banner first, bottom banner last
        elif x0 < mid_x and x1 <= mid_x + 40:
            col_group = 1
        else:
            col_group = 2
        text_blocks.append(
            {
                "x0": round(x0, 1),
                "y0": round(y0, 1),
                "x1": round(x1, 1),
                "y1": round(y1, 1),
                "col_group": col_group,
                "text": cleaned,
            }
        )
    text_blocks.sort(key=lambda blk: (blk["col_group"], blk["y0"], blk["x0"]))
    return text_blocks


def _run_paddle_ocr_on_page(page: pymupdf.Page) -> list[str]:
    """Render a PDF page to an image and extract text lines via PaddleOCR."""
    pix = page.get_pixmap(dpi=150)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    img_np = np.array(img)

    ocr = _get_paddle_ocr()
    result = ocr.predict(img_np) if hasattr(ocr, "predict") else ocr.ocr(img_np)

    lines: list[str] = []
    if not result:
        return lines

    # Handle PaddleOCR v3 predict() output or v2 ocr() output
    for item in result:
        if isinstance(item, dict) and "rec_texts" in item:
            for t in item.get("rec_texts", []):
                nt = normalize_whitespace(str(t))
                if nt:
                    lines.append(nt)
        elif isinstance(item, list):
            for det in item:
                if isinstance(det, (list, tuple)) and len(det) >= 2:
                    txt_info = det[1]
                    if isinstance(txt_info, (list, tuple)) and txt_info:
                        nt = normalize_whitespace(str(txt_info[0]))
                        if nt:
                            lines.append(nt)
    return lines


def extract_pdf(
    doc_meta: SourceDocumentMeta,
    output_dir: Path | None = None,
    use_paddle_ocr: bool = True,
    ocr_all_pages: bool = False,
) -> list[ExtractedPage]:
    """Extract text, multi-column blocks, tables, and flowchart OCR from a single PDF."""
    out_dir = output_dir or settings.extracted_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{doc_meta.doc_id}.jsonl"

    pdf_path = Path(doc_meta.local_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if not pdf_path.read_bytes()[:5].startswith(b"%PDF"):
        print(f"[Extraction] Skipping non-PDF file: {pdf_path.name}")
        return []

    pages: list[ExtractedPage] = []

    plumber_doc = None
    try:
        plumber_doc = pdfplumber.open(pdf_path)
    except Exception as exc:
        print(f"[Extraction] pdfplumber fallback to PyMuPDF tables for {pdf_path.name}: {exc}")

    try:
        with pymupdf.open(pdf_path) as mupdf_doc:
            for page_idx in range(mupdf_doc.page_count):
                page_num = page_idx + 1
                m_page = mupdf_doc[page_idx]

                # 1. Multi-column text blocks
                raw_blocks = m_page.get_text("blocks")
                sorted_blocks = _sort_blocks_multicolumn(raw_blocks, m_page.rect.width)
                block_text = "\n".join(b["text"] for b in sorted_blocks)

                # 2. Tables via pdfplumber (or PyMuPDF fallback)
                extracted_tables: list[list[list[str]]] = []
                try:
                    if plumber_doc is not None and page_idx < len(plumber_doc.pages):
                        raw_tables = plumber_doc.pages[page_idx].extract_tables() or []
                    else:
                        finder = m_page.find_tables()
                        raw_tables = [t.extract() for t in finder.tables] if finder else []
                    for tbl in raw_tables:
                        clean_tbl = [
                            [normalize_whitespace(cell or "") for cell in row]
                            for row in tbl
                            if any(normalize_whitespace(cell or "") for cell in row)
                        ]
                        if clean_tbl:
                            extracted_tables.append(clean_tbl)
                except Exception:
                    extracted_tables = []

                # 3. PaddleOCR for scanned pages or low-text flowchart pages
                low_text = len(block_text) < 80
                ocr_used = False
                method = "pymupdf_multicolumn+pdfplumber_table"

                if use_paddle_ocr and (ocr_all_pages or low_text):
                    try:
                        ocr_lines = _run_paddle_ocr_on_page(m_page)
                        if ocr_lines:
                            ocr_used = True
                            method = "paddleocr+pymupdf+pdfplumber"
                            existing_lower = block_text.lower()
                            extra_lines = [
                                ln for ln in ocr_lines
                                if len(ln) > 3 and ln.lower() not in existing_lower
                            ]
                            if extra_lines:
                                block_text = (block_text + "\n" + "\n".join(extra_lines)).strip()
                    except Exception as exc:
                        print(f"[Extraction] PaddleOCR warning on {doc_meta.doc_id} p.{page_num}: {exc}")

                pages.append(
                    ExtractedPage(
                        doc_id=doc_meta.doc_id,
                        title=doc_meta.title,
                        source_url=doc_meta.source_url,
                        page_number=page_num,
                        text=block_text,
                        tables=extracted_tables,
                        blocks=sorted_blocks,
                        extraction_method=method,
                        ocr_used=ocr_used,
                    )
                )
    finally:
        if plumber_doc is not None:
            plumber_doc.close()

    with out_path.open("w", encoding="utf-8") as f:
        for p in pages:
            f.write(p.model_dump_json() + "\n")

    return pages


def run_extraction(
    manifest_path: Path | None = None,
    use_paddle_ocr: bool = True,
    ocr_all_pages: bool = False,
) -> dict[str, int]:
    """Run extraction across all discovered PDFs."""
    m_path = manifest_path or (settings.raw_pdfs_dir / "manifest_sources.json")
    metas = [SourceDocumentMeta(**item) for item in json.loads(m_path.read_text(encoding="utf-8"))]
    summary: dict[str, int] = {}
    for idx, meta in enumerate(metas, start=1):
        out_file = settings.extracted_dir / f"{meta.doc_id}.jsonl"
        if out_file.exists() and out_file.stat().st_size > 0:
            line_count = sum(1 for _ in out_file.open("r", encoding="utf-8"))
            print(f"[Extraction] ({idx}/{len(metas)}) Cached {meta.title} ({line_count} pages)")
            summary[meta.doc_id] = line_count
            continue
        print(f"[Extraction] ({idx}/{len(metas)}) Extracting {meta.title} ({meta.page_count} pages)...")
        pages = extract_pdf(meta, use_paddle_ocr=use_paddle_ocr, ocr_all_pages=ocr_all_pages)
        summary[meta.doc_id] = len(pages)
    return summary


if __name__ == "__main__":
    run_extraction()
