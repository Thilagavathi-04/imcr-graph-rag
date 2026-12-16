from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from shared.config import settings

ACTIVE_VERSION_FILE = settings.snapshots_dir / "active_version.json"

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?$")


def normalize_version_tag(ver: str) -> str:
    v = (ver or "").strip()
    if not v.startswith("v"):
        v = f"v{v}"
    if not _VERSION_RE.match(v):
        raise ValueError(f"Invalid KG version format: {ver!r} (expected e.g. v1.0, v1.1, v1.0.1)")
    return v


def parse_version(ver: str) -> tuple[int, int, int]:
    m = _VERSION_RE.match((ver or "").strip())
    if not m:
        return (0, 0, 0)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def _manifest_path(kg_version: str) -> Path:
    ver = normalize_version_tag(kg_version)
    return settings.snapshots_dir / f"kg_{ver}" / "build_manifest.json"


def get_active_kg_version() -> str:
    """Return currently active KG version from snapshots/active_version.json, falling back to settings."""
    if ACTIVE_VERSION_FILE.exists():
        try:
            data = json.loads(ACTIVE_VERSION_FILE.read_text(encoding="utf-8"))
            ver = normalize_version_tag(data.get("kg_version", ""))
            if _manifest_path(ver).exists():
                return ver
        except Exception:
            pass
    return normalize_version_tag(settings.kg_version)


def set_active_kg_version(kg_version: str) -> str:
    """Persist the active KG version after verifying its snapshot manifest exists."""
    ver = normalize_version_tag(kg_version)
    if not _manifest_path(ver).exists():
        raise FileNotFoundError(f"Snapshot manifest not found for {ver}: {_manifest_path(ver)}")
    settings.snapshots_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "kg_version": ver,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    ACTIVE_VERSION_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return ver


def list_kg_versions() -> list[dict[str, Any]]:
    """Scan snapshots/kg_*/build_manifest.json, attach eval summaries, and sort newest-first."""
    if not settings.snapshots_dir.exists():
        return []
    active = get_active_kg_version()
    items: list[dict[str, Any]] = []

    for snap_dir in settings.snapshots_dir.glob("kg_*"):
        manifest_file = snap_dir / "build_manifest.json"
        if not manifest_file.exists():
            continue
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        ver = normalize_version_tag(manifest.get("kg_version") or snap_dir.name.removeprefix("kg_"))

        eval_summary = None
        evaluated_at = None
        eval_file = settings.reports_dir / f"eval_report_{ver}.json"
        if eval_file.exists():
            try:
                eval_data = json.loads(eval_file.read_text(encoding="utf-8"))
                eval_summary = eval_data.get("summary")
                evaluated_at = eval_data.get("evaluated_at")
            except Exception:
                pass

        items.append(
            {
                "kg_version": ver,
                "active": ver == active,
                "created_at": manifest.get("created_at"),
                "total_nodes": manifest.get("total_nodes", 0),
                "total_relationships": manifest.get("total_relationships", 0),
                "source_documents_count": len(manifest.get("source_documents", [])),
                "validation_passed": bool(manifest.get("validation_passed", False)),
                "snapshot_checksum": manifest.get("snapshot_checksum", ""),
                "evaluated_at": evaluated_at,
                "eval_summary": eval_summary,
            }
        )

    items.sort(key=lambda x: parse_version(x["kg_version"]), reverse=True)
    return items


def next_kg_version(bump: str = "minor") -> str:
    """Compute the next semantic KG version from existing snapshots."""
    existing = [parse_version(item["kg_version"]) for item in list_kg_versions()]
    if not existing:
        return normalize_version_tag(settings.kg_version)
    major, minor, patch = max(existing)
    if bump == "major":
        return f"v{major + 1}.0"
    if bump == "patch":
        return f"v{major}.{minor}.{patch + 1}"
    return f"v{major}.{minor + 1}"
