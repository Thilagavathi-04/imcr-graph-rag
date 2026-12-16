from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
import pymupdf

from shared.config import settings
from shared.schemas import SourceDocumentMeta

ICMR_STW_INDEX_URL = "https://www.icmr.gov.in/standard-treatment-workflows-stws"
ICMR_GUIDELINES_INDEX_URL = "https://www.icmr.gov.in/guidelines"

# Curated clinical treatment guidelines from https://www.icmr.gov.in/guidelines
# (excludes administrative/ethical/brand/veterinary/SOP documents)
CLINICAL_GUIDELINE_BASENAMES = {
    "treatment_amr_2022.pdf": "ICMR Guideline - Antimicrobial Use in Common Syndromes (2022)",
    "ICMR_GuidelinesType2diabetes2018_0.pdf": "ICMR Guideline - Management of Type 2 Diabetes",
    "ICMR_Guidelines_for_Management_of_Type_1_Diabetes.pdf": "ICMR Guideline - Management of Type 1 Diabetes",
    "Diagnosis_and_management_of_CROs.pdf": "ICMR Guideline - Carbapenem-Resistant Organisms",
    "INOSA_english.pdf": "ICMR Guideline - Obstructive Sleep Apnoea (INOSA)",
    "Breast_Cancer.pdf": "ICMR Consensus Guideline - Breast Cancer",
    "Ovarian_Cancer.pdf": "ICMR Consensus Guideline - Ovarian Cancer",
    "Prostate_Cancer_Consensus_Doc.pdf": "ICMR Consensus Guideline - Prostate Cancer",
    "Uterine_Cancer.pdf": "ICMR Consensus Guideline - Uterine Cancer",
    "MSS_Myelodysplastic_Syndrome_MDS.pdf": "ICMR Consensus Guideline - Myelodysplastic Syndrome",
    "candida_Auris.pdf": "ICMR Guideline - Candida auris Infection",
}

# Standalone STWs that are NOT bundled inside any specialty *_all.pdf compendium
STANDALONE_STW_BASENAMES = {
    "1742815718_tibialplateaufractures.pdf": "ICMR STW - Tibial Plateau Fractures",
    "1765885318_maleinfertility2.pdf": "ICMR STW - Male Infertility",
}


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _specialty_key(filename: str) -> str:
    """Group duplicate compendium revisions (e.g. old vs new urology_all.pdf),
    while keeping Vol 3 vs Vol 4 Orthopaedics distinct."""
    low = filename.lower()
    if "12_orthopaedics_all" in low:
        return "orthopaedics_vol4"
    if "orthopaedics_all" in low:
        return "orthopaedics_vol3"
    name = re.sub(r"^\d+_", "", low)
    name = re.sub(r"^\d+_", "", name)
    name = re.sub(r"([-_]all(-\d+)?|all)\.pdf$", "", name)
    name = re.sub(r"\.pdf$", "", name)
    return name.strip("_- ")


def discover_official_icmr_urls(
    stw_url: str = ICMR_STW_INDEX_URL,
    guidelines_url: str = ICMR_GUIDELINES_INDEX_URL,
) -> list[str]:
    """Discover non-overlapping official ICMR STW compendiums + clinical guidelines."""
    with httpx.Client(timeout=30.0, follow_redirects=True, verify=False) as client:
        stw_html = client.get(stw_url, headers={"User-Agent": "ICMR-GraphRAG-Ingestor/1.2"}).text
        g_html = client.get(guidelines_url, headers={"User-Agent": "ICMR-GraphRAG-Ingestor/1.2"}).text

    raw_stw = sorted(
        set(re.findall(r'https?://[^\s"\'<>]+/uploads/STWs/[^\s"\'<>]+\.pdf', stw_html, re.I))
    )

    # 1. Select ONLY specialty compendiums (never single-topic files that duplicate a compendium)
    compendium_pattern = re.compile(
        r"(_all|-all|cardiologyall|obg_all-\d+|_ent|_endocrinology|_nephrology)\.pdf$",
        re.I,
    )
    by_specialty: dict[str, list[str]] = {}
    for u in raw_stw:
        fname = Path(urlparse(u).path).name
        if compendium_pattern.search(fname):
            key = _specialty_key(fname)
            by_specialty.setdefault(key, []).append(u)

    # Keep latest timestamp URL per specialty (sorted ascending, so [-1] is newest)
    selected_stw: list[str] = [urls[-1] for _, urls in sorted(by_specialty.items())]

    # 2. Add standalone STWs not inside any specialty compendium
    for u in raw_stw:
        fname = Path(urlparse(u).path).name
        if fname in STANDALONE_STW_BASENAMES and u not in selected_stw:
            selected_stw.append(u)

    # 3. Add curated clinical treatment guidelines from icmr.gov.in/guidelines
    raw_guidelines = sorted(
        set(re.findall(r'https?://[^\s"\'<>]+/resource-guidelines/[^\s"\'<>]+\.pdf', g_html, re.I))
    )
    selected_guidelines = [
        u for u in raw_guidelines
        if Path(urlparse(u).path).name in CLINICAL_GUIDELINE_BASENAMES
    ]

    return list(dict.fromkeys(selected_stw + selected_guidelines))


def clean_title_from_url(url: str) -> str:
    fname = Path(urlparse(url).path).name
    if fname in CLINICAL_GUIDELINE_BASENAMES:
        return CLINICAL_GUIDELINE_BASENAMES[fname]
    if fname in STANDALONE_STW_BASENAMES:
        return STANDALONE_STW_BASENAMES[fname]
    if "12_orthopaedics_all" in fname.lower():
        return "ICMR STW - Orthopaedics (Trauma & Spine)"
    if "orthopaedics_all" in fname.lower():
        return "ICMR STW - Orthopaedics (Paediatric & Infection)"
    if "obg_all" in fname.lower():
        return "ICMR STW - Obstetrics & Gynaecology"
    if "adult-extrapulmonary-tuberculosis" in fname.lower():
        return "ICMR STW - Adult Extrapulmonary Tuberculosis"
    if "investigations__treatment_all" in fname.lower():
        return "ICMR STW - TB Investigations & Treatment"

    stem = Path(fname).stem
    name = re.sub(r"^\d+_", "", stem)
    name = re.sub(r"^\d+_", "", name)
    name = re.sub(r"(_all|-all|all)$", "", name, flags=re.I)
    name = name.replace("_", " ").replace("-", " ").strip()
    upper_acronyms = {"ent": "ENT", "ctvs": "CTVS", "obg": "OBG"}
    if name.lower() in upper_acronyms:
        return f"ICMR STW - {upper_acronyms[name.lower()]}"
    return f"ICMR STW - {name.title()}" if name else f"ICMR STW - {stem}"


def run_discovery(
    output_dir: Path | None = None,
    max_pdfs: int | None = None,
) -> list[SourceDocumentMeta]:
    """Discover, download, validate (%PDF magic bytes + SHA-256 deduplication), and checksum official ICMR PDFs."""
    out_dir = output_dir or settings.raw_pdfs_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest_sources.json"

    urls = discover_official_icmr_urls()
    if max_pdfs is not None:
        urls = urls[:max_pdfs]

    print(f"[Discovery] Selected {len(urls)} non-overlapping official ICMR PDF URLs.")
    metas: list[SourceDocumentMeta] = []
    seen_sha: set[str] = set()

    with httpx.Client(timeout=90.0, follow_redirects=True, verify=False) as client:
        for idx, url in enumerate(urls, start=1):
            filename = Path(urlparse(url).path).name
            local_path = out_dir / filename
            if not local_path.exists() or local_path.stat().st_size == 0 or not local_path.read_bytes()[:5].startswith(b"%PDF"):
                print(f"[Discovery] ({idx}/{len(urls)}) Downloading {filename}...")
                try:
                    resp = client.get(url, headers={"User-Agent": "ICMR-GraphRAG-Ingestor/1.2"})
                    resp.raise_for_status()
                except Exception as exc:
                    print(f"[Discovery] Skipping {filename}: download error ({exc})")
                    continue
                if not resp.content[:5].startswith(b"%PDF"):
                    print(f"[Discovery] Skipping {filename}: response is not a valid PDF")
                    continue
                local_path.write_bytes(resp.content)
            else:
                print(f"[Discovery] ({idx}/{len(urls)}) Cached {filename}")

            sha = compute_sha256(local_path)
            if sha in seen_sha:
                print(f"[Discovery] Skipping {filename}: duplicate SHA-256")
                continue
            seen_sha.add(sha)

            size = local_path.stat().st_size
            try:
                with pymupdf.open(local_path) as doc:
                    page_count = doc.page_count
            except Exception as exc:
                print(f"[Discovery] Skipping corrupt PDF {filename}: {exc}")
                continue
            if page_count == 0:
                continue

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
    total_pages = sum(m.page_count for m in metas)
    print(f"[Discovery] Saved manifest with {len(metas)} non-overlapping documents ({total_pages} pages) -> {manifest_path}")
    return metas


if __name__ == "__main__":
    run_discovery()
