from __future__ import annotations

import json
import threading
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from shared.config import settings

_LOCK = threading.Lock()


def default_audit_log_path() -> Path:
    return settings.data_dir / "audit_logs.jsonl"


def record_audit_event(
    event_type: str,
    kg_version: str,
    summary: str,
    details: dict[str, Any] | None = None,
    status: str = "success",
    latency_ms: float | None = None,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Append an immutable structured audit event to the JSONL audit log."""
    path = log_path or default_audit_log_path()
    entry = {
        "event_id": uuid.uuid4().hex[:12],
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "kg_version": kg_version,
        "status": status,
        "latency_ms": round(float(latency_ms), 1) if latency_ms is not None else None,
        "summary": summary,
        "details": details or {},
    }
    line = json.dumps(entry, ensure_ascii=False) + "\n"
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(line)
    return entry


def read_audit_logs(
    limit: int = 100,
    event_type: str | None = None,
    refused_only: bool = False,
    search: str | None = None,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Read audit log entries newest-first with counts and optional filtering."""
    path = log_path or default_audit_log_path()
    if not path.exists():
        return {
            "total": 0,
            "total_all": 0,
            "counts_by_type": {
                "qa_query": 0,
                "refused": 0,
                "kg_version_switch": 0,
                "ingestion_run": 0,
                "evaluation_run": 0,
            },
            "entries": [],
        }

    with _LOCK:
        raw_lines = path.read_text(encoding="utf-8").splitlines()

    entries: list[dict[str, Any]] = []
    for ln in raw_lines:
        if not ln.strip():
            continue
        try:
            entries.append(json.loads(ln))
        except Exception:
            continue

    entries.reverse()
    total_all = len(entries)
    type_counts = Counter(e.get("event_type", "unknown") for e in entries)
    refused_count = sum(1 for e in entries if e.get("status") == "refused")

    filtered = entries
    if event_type:
        filtered = [e for e in filtered if e.get("event_type") == event_type]
    if refused_only:
        filtered = [e for e in filtered if e.get("status") == "refused"]
    if search:
        q = search.strip().lower()
        filtered = [
            e for e in filtered
            if q in (e.get("summary") or "").lower()
            or q in json.dumps(e.get("details") or {}).lower()
            or q in (e.get("kg_version") or "").lower()
        ]

    return {
        "total": len(filtered),
        "total_all": total_all,
        "counts_by_type": {
            "qa_query": type_counts.get("qa_query", 0),
            "refused": refused_count,
            "kg_version_switch": type_counts.get("kg_version_switch", 0),
            "ingestion_run": type_counts.get("ingestion_run", 0),
            "evaluation_run": type_counts.get("evaluation_run", 0),
        },
        "entries": filtered[: max(1, limit)],
    }
