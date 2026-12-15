from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import fitz  # PyMuPDF
import httpx

from shared.config import settings
from shared.schemas import SourceDocumentMeta

ICMR_STW_INDEX_URL = "https://www.icmr.gov.in/standard-treatment-workflows-stws"


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def discover_stw_pdf_urls(index_url: str = ICMR_STW_INDEX_URL) -> list[str]:
    """Fetch official ICMR STW page and extract official PDF links."""
    with httpx.Client(timeout=30.0, follow_redirects=True, verify=False) as client:
        resp = client.get(index_url, headers={"User-Agent": "ICMR-GraphRAG-Ingestor/1.0"})
        resp.raise_for_status()
        html = resp.text

    raw_urls = set(re.findall(r'https?://[^\s"\'<>]+/uploads/STWs/[^\s"\'<>]+\.pdf', html, re.I))

    # Prefer specialty compendium PDFs (*_all.pdf / *all*.pdf) to avoid duplicate pages,
    # plus standalone specialty PDFs (e.g. ent.pdf) where no _all exists.
    compendium_urls = sorted(
        u for u in raw_urls
        if re.search(r"(_all|cardiologyall|ent)\.pdf$", u, re.I)
    )
    # Also include endocrinology / nephrology individual PDFs if not in compendium_urls
    extra_specialties = sorted(
        u for u in raw_urls
        if any(s in u.lower() for s in ["nephrology", "endocrinology", "ent_"])
        and u not in compendium_urls
    )
    # Combine compendiums + extra specialties (deduplicated)
    selected = list(dict.fromkeys(compendium_urls + extra_specialties))
    return selected


def clean_title_from_url(url: str) -> str:
    filename = Path(urlparse(url).path).stem
    # Strip leading unix timestamp e.g. 1725952325_
    name = re.sub(r"^\d+_", "", filename)
    name = re.sub(r"^\d+_", "", name)
    name = name.replace("_all", "").replace("-all", "").replace("all", "")
    name = name.replace("_", " ").replace("-", " ").strip()
    return f"ICMR STW - {name.title()}" if name else f"ICMR STW - {filename}"


def run_discovery(
    output_dir: Path | None = None,
    max_pdfs: int | None = None,
) -> list[SourceDocumentMeta]:
    """Discover, download, and checksum official ICMR STW PDFs."""
    out_dir = output_dir or settings.raw_pdfs_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest_sources.json"

    urls = discover_stw_pdf_urls()
    if max_pdfs is not None:
        urls = urls[:max_pdfs]

    print(f"[Discovery] Found {len(urls)} official ICMR STW PDF URLs.")
    metas: list[SourceDocumentMeta] = []

    with httpx.Client(timeout=60.0, follow_redirects=True, verify=False) as client:
        for idx, url in enumerate(urls, start=1):
            filename = Path(urlparse(url).path).name
            local_path = out_dir / filename
            if not local_path.exists() or local_path.stat().st_size == 0:
                print(f"[Discovery] ({idx}/{len(urls)}) Downloading {filename}...")
                resp = client.get(url, headers={"User-Agent": "ICMR-GraphRAG-Ingestor/1.0"})
                resp.raise_for_status()
                if not resp.content[:5].startswith(b"%PDF"):
                    print(f"[Discovery] Skipping {filename}: response is not a valid PDF")
                    continue
                local_path.write_bytes(resp.content)
            else:
                if not local_path.read_bytes()[:5].startswith(b"%PDF"):
                    print(f"[Discovery] Skipping cached {filename}: not a valid PDF")
                    continue
                print(f"[Discovery] ({idx}/{len(urls)}) Cached {filename}")

            sha = compute_sha256(local_path)
            size = local_path.stat().st_size
            try:
                with fitz.open(local_path) as doc:
                    page_count = doc.page_count
            except Exception:
                page_count = 0

            doc_id = f"icmr_{sha[:12]}"
            metas.append(
                SourceDocumentMeta(
                    doc_id=doc_id,
                    title=clean_title_from_url(url),
                    source_url=url,
                    local_path=str(local_path),
                    sha256=sha,
                    file_size_bytes=size,
                    page_count=page_count,
                    downloaded_at=datetime.now(timezone.utc).isoformat(),
                )
            )

    manifest_path.write_text(
        json.dumps([m.model_dump() for m in metas], indent=2),
        encoding="utf-8",
    )
    print(f"[Discovery] Saved manifest with {len(metas)} documents -> {manifest_path}")
    return metas


if __name__ == "__main__":
    run_discovery()
