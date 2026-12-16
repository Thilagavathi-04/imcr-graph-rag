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
from shared.text_utils import is_display_fragment, is_filler_or_empty, normalize_whitespace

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
    """Sort PyMuPDF text blocks respecting top header banner + multi-column reading order."""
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
        width = x1 - x0
        if y0 < 175 and (width > page_width * 0.35 or (x0 > 100 and x1 < page_width - 100)):
            col_group = 0  # centered/full-width title banner at top of workflow page
        elif width > page_width * 0.65:
            col_group = 3  # full-width footer/table banner lower down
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


def _extract_flowchart_edges_from_page(page: pymupdf.Page) -> list[dict[str, str]]:
    """Extract box-to-box flowchart transitions from PDF vector rectangles & directed connectors."""
    try:
        drawings = page.get_drawings()
    except Exception:
        return []
    if len(drawings) < 15:
        return []

    raw_rects: list[pymupdf.Rect] = []
    segments: list[tuple[pymupdf.Point, pymupdf.Point]] = []

    for d in drawings:
        r = d.get("rect")
        items = d.get("items", [])
        if r and 45 <= r.width <= page.rect.width * 0.92 and 16 <= r.height <= 320 and r.y0 > 130:
            if any(it[0] in ("re", "qu") for it in items) or len(items) >= 4:
                raw_rects.append(r)
        for it in items:
            if it[0] == "l":
                p1, p2 = it[1], it[2]
                dist = ((p1.x - p2.x) ** 2 + (p1.y - p2.y) ** 2) ** 0.5
                if dist >= 8.0:
                    segments.append((p1, p2))
            elif it[0] == "c":
                p1, p2 = it[1], it[4]
                dist = ((p1.x - p2.x) ** 2 + (p1.y - p2.y) ** 2) ** 0.5
                if dist >= 10.0:
                    segments.append((p1, p2))

    if not segments:
        return []

    # Deduplicate nearly identical container rectangles (e.g. fill + stroke of same box)
    container_rects: list[pymupdf.Rect] = []
    for r in sorted(raw_rects, key=lambda x: x.get_area()):
        if any(
            abs(r.x0 - c.x0) < 6 and abs(r.y0 - c.y0) < 6 and abs(r.x1 - c.x1) < 6 and abs(r.y1 - c.y1) < 6
            for c in container_rects
        ):
            continue
        container_rects.append(r)

    # Map text blocks into their tightest enclosing vector box (or standalone block rect)
    raw_blocks = [
        (pymupdf.Rect(b[:4]), normalize_whitespace(b[4]))
        for b in page.get_text("blocks")
        if len(b) >= 5 and (len(b) <= 6 or b[6] == 0) and b[1] > 135 and normalize_whitespace(b[4])
    ]
    if len(raw_blocks) < 2:
        return []

    box_texts: dict[int, list[tuple[float, float, str]]] = {}
    unboxed_nodes: list[tuple[pymupdf.Rect, str]] = []

    for brect, btxt in raw_blocks:
        center = pymupdf.Point((brect.x0 + brect.x1) * 0.5, (brect.y0 + brect.y1) * 0.5)
        enclosing_idx = None
        best_area = float("inf")
        for idx, crect in enumerate(container_rects):
            if crect.contains(center) and crect.get_area() < best_area:
                best_area = crect.get_area()
                enclosing_idx = idx
        if enclosing_idx is not None:
            box_texts.setdefault(enclosing_idx, []).append((brect.y0, brect.x0, btxt))
        else:
            unboxed_nodes.append((brect, btxt))

    flowchart_boxes: list[tuple[pymupdf.Rect, str]] = []
    for idx, items in box_texts.items():
        items.sort()
        merged = normalize_whitespace(" ".join(t for _, _, t in items))
        if not is_filler_or_empty(merged) and not is_display_fragment(merged) and len(merged) <= 240:
            flowchart_boxes.append((container_rects[idx], merged))

    for brect, btxt in unboxed_nodes:
        if not is_filler_or_empty(btxt) and not is_display_fragment(btxt) and len(btxt) <= 240:
            flowchart_boxes.append((brect, btxt))

    if len(flowchart_boxes) < 2 or len(flowchart_boxes) > 90:
        return []

    tol = 18.0
    expanded = [
        pymupdf.Rect(r.x0 - tol, r.y0 - tol, r.x1 + tol, r.y1 + tol)
        for r, _ in flowchart_boxes
    ]

    edges: list[dict[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()

    for i, (r1, t1) in enumerate(flowchart_boxes):
        er1 = expanded[i]
        for j, (r2, t2) in enumerate(flowchart_boxes):
            if i == j or t1 == t2:
                continue
            if r1.intersects(r2):
                continue
            # Enforce top-down or left-to-right flow direction to prevent undirected back-edges
            going_down = r2.y0 >= r1.y1 - 8
            going_right = abs(r2.y0 - r1.y0) <= 35 and r2.x0 >= r1.x1 - 8
            if not (going_down or going_right):
                continue
            # Limit spatial jump so decorative page borders don't connect distant unrelated boxes
            if (r2.y0 - r1.y1) > 160 or abs(r2.x0 - r1.x0) > 420:
                continue

            er2 = expanded[j]
            connected = False
            for p1, p2 in segments:
                if (er1.contains(p1) and er2.contains(p2)) or (er1.contains(p2) and er2.contains(p1)):
                    connected = True
                    break
            if connected:
                pair = (t1[:160], t2[:160])
                if pair not in seen_pairs:
                    seen_pairs.add(pair)
                    edges.append({"source": pair[0], "target": pair[1]})

    return edges[:35]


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
    """Extract text, multi-column blocks, tables, vector flowcharts, and PaddleOCR from a single PDF."""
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

                # 2. Vector flowchart box-to-box edges
                flowchart_edges = _extract_flowchart_edges_from_page(m_page)

                # 3. Tables via pdfplumber (or PyMuPDF fallback)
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

                # 4. PaddleOCR for scanned/raster pages (low text + contains raster images)
                low_text = len(block_text) < 80
                has_raster_images = len(m_page.get_images(full=False)) > 0
                ocr_used = False
                method = "pymupdf_multicolumn+vector_flowchart+pdfplumber_table"

                if use_paddle_ocr and (ocr_all_pages or (low_text and has_raster_images)):
                    try:
                        ocr_lines = _run_paddle_ocr_on_page(m_page)
                        if ocr_lines:
                            ocr_used = True
                            method = "paddleocr+pymupdf+vector_flowchart+pdfplumber"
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
                        flowchart_edges=flowchart_edges,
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


def _cache_has_flowcharts_schema(jsonl_path: Path) -> bool:
    try:
        with jsonl_path.open("r", encoding="utf-8") as f:
            first = f.readline()
            if not first:
                return False
            data = json.loads(first)
            return "flowchart_edges" in data
    except Exception:
        return False


def run_extraction(
    manifest_path: Path | None = None,
    use_paddle_ocr: bool = True,
    ocr_all_pages: bool = False,
) -> dict[str, int]:
    """Run extraction across all discovered PDFs in manifest_sources.json."""
    m_path = manifest_path or (settings.raw_pdfs_dir / "manifest_sources.json")
    metas = [SourceDocumentMeta(**item) for item in json.loads(m_path.read_text(encoding="utf-8"))]
    summary: dict[str, int] = {}
    for idx, meta in enumerate(metas, start=1):
        out_file = settings.extracted_dir / f"{meta.doc_id}.jsonl"
        if out_file.exists() and out_file.stat().st_size > 0 and _cache_has_flowcharts_schema(out_file):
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
