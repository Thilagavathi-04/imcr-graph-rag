from __future__ import annotations

import json
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from shared.audit_log import default_audit_log_path, read_audit_logs, record_audit_event
from shared.config import settings
from shared.neo4j_client import Neo4jClient
from shared.schemas import AskRequest, AskResponse
from shared.snapshot_loader import load_snapshot_to_neo4j
from shared.versioning import get_active_kg_version, list_kg_versions, normalize_version_tag
from qa_pipeline.service import answer_question

_neo4j_client: Neo4jClient | None = None


class SwitchVersionRequest(BaseModel):
    kg_version: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _neo4j_client
    _neo4j_client = Neo4jClient()
    try:
        _neo4j_client.verify_connectivity()
    except Exception:
        pass
    yield
    if _neo4j_client is not None:
        _neo4j_client.close()


app = FastAPI(
    title="ICMR Clinical Knowledge Graph Q&A API",
    version="1.3.0",
    description="GraphRAG Q&A serving pipeline over official ICMR Standard Treatment Workflows.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    neo_ok = False
    if _neo4j_client is not None:
        try:
            neo_ok = _neo4j_client.verify_connectivity()
        except Exception:
            neo_ok = False
    return {"status": "ok", "neo4j_connected": neo_ok, "kg_version": get_active_kg_version()}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    if _neo4j_client is None:
        raise HTTPException(status_code=503, detail="Neo4j client not initialized")
    t0 = time.perf_counter()
    resp = answer_question(req.question, top_k=req.top_k, client=_neo4j_client)
    latency_ms = (time.perf_counter() - t0) * 1000.0
    summary = (
        f"Refused out-of-scope query: {req.question[:90]}"
        if resp.refused
        else f"{req.question[:80]} -> {resp.primary_guideline or 'ICMR STW'} ({len(resp.citations)} citations)"
    )
    record_audit_event(
        event_type="qa_query",
        kg_version=resp.kg_version,
        summary=summary,
        status="refused" if resp.refused else "success",
        latency_ms=latency_ms,
        details={
            "question": req.question,
            "refused": resp.refused,
            "refusal_reason": resp.refusal_reason,
            "primary_guideline": resp.primary_guideline,
            "citation_count": len(resp.citations),
            "grounding_score": resp.grounding_score,
        },
    )
    return resp


@app.get("/graph/stats")
def graph_stats():
    if _neo4j_client is None:
        raise HTTPException(status_code=503, detail="Neo4j client not initialized")
    stats = _neo4j_client.get_counts_by_type()
    stats["kg_version"] = get_active_kg_version()
    return stats


@app.get("/guidelines")
def list_guidelines(limit: int = 100):
    if _neo4j_client is None:
        raise HTTPException(status_code=503, detail="Neo4j client not initialized")
    with _neo4j_client.session() as sess:
        rows = sess.run(
            """
            MATCH (g:Guideline)
            RETURN g.guideline_name AS guideline_name,
                   g.source_document AS source_document,
                   g.source_page AS source_page,
                   g.source_url AS source_url
            ORDER BY g.guideline_name
            LIMIT $limit
            """,
            limit=limit,
        ).data()
    return {"count": len(rows), "guidelines": rows}


@app.get("/kg/versions")
def kg_versions():
    return {
        "active_version": get_active_kg_version(),
        "versions": list_kg_versions(),
    }


@app.post("/kg/switch")
def kg_switch(req: SwitchVersionRequest):
    try:
        target = normalize_version_tag(req.kg_version)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    manifest_path = settings.snapshots_dir / f"kg_{target}" / "build_manifest.json"
    if not manifest_path.exists():
        raise HTTPException(status_code=404, detail=f"Snapshot not found for version {target}")

    prev_ver = get_active_kg_version()
    try:
        result = load_snapshot_to_neo4j(kg_version=target, clear_existing=True)
    except Exception as exc:
        record_audit_event(
            event_type="kg_version_switch",
            kg_version=target,
            summary=f"Failed switching active KG from {prev_ver} to {target}",
            status="error",
            details={"from_version": prev_ver, "to_version": target, "error": str(exc)},
        )
        raise HTTPException(status_code=500, detail=f"Failed to switch Neo4j to {target}: {exc}")

    record_audit_event(
        event_type="kg_version_switch",
        kg_version=result["kg_version"],
        summary=f"Switched active KG from {prev_ver} to {result['kg_version']} ({result['total_nodes']:,} nodes)",
        status="success",
        latency_ms=float(result["elapsed_seconds"]) * 1000.0,
        details={
            "from_version": prev_ver,
            "to_version": result["kg_version"],
            "total_nodes": result["total_nodes"],
            "total_relationships": result["total_relationships"],
        },
    )

    return {
        "switched_to": result["kg_version"],
        "elapsed_seconds": result["elapsed_seconds"],
        "total_nodes": result["total_nodes"],
        "total_relationships": result["total_relationships"],
    }


@app.get("/audit/logs")
def get_audit_logs(
    limit: int = 100,
    event_type: str | None = None,
    refused_only: bool = False,
    search: str | None = None,
):
    return read_audit_logs(
        limit=limit,
        event_type=event_type,
        refused_only=refused_only,
        search=search,
    )


@app.get("/audit/logs/export")
def export_audit_logs():
    log_path = default_audit_log_path()
    content = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    return PlainTextResponse(
        content=content,
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="icmr_audit_logs.jsonl"'},
    )


@app.get("/kg/manifest")
def kg_manifest(version: str | None = None):
    ver = normalize_version_tag(version) if version else get_active_kg_version()
    m_path = settings.snapshots_dir / f"kg_{ver}" / "build_manifest.json"
    if not m_path.exists():
        raise HTTPException(status_code=404, detail=f"Manifest not found for {ver}")
    return json.loads(m_path.read_text(encoding="utf-8"))


@app.get("/eval/report")
def eval_report(version: str | None = None):
    ver = normalize_version_tag(version) if version else get_active_kg_version()
    r_path = settings.reports_dir / f"eval_report_{ver}.json"
    if not r_path.exists():
        return {"available": False, "kg_version": ver}
    data = json.loads(r_path.read_text(encoding="utf-8"))
    return {
        "available": True,
        "kg_version": data.get("kg_version", ver),
        "evaluated_at": data.get("evaluated_at"),
        "summary": data.get("summary", {}),
        "results": data.get("results", []),
    }


@app.get("/pipelines/status")
def pipelines_status():
    neo_ok = False
    if _neo4j_client is not None:
        try:
            neo_ok = _neo4j_client.verify_connectivity()
        except Exception:
            neo_ok = False

    ver = get_active_kg_version()
    m_path = settings.snapshots_dir / f"kg_{ver}" / "build_manifest.json"
    manifest = json.loads(m_path.read_text(encoding="utf-8")) if m_path.exists() else None

    r_path = settings.reports_dir / f"eval_report_{ver}.json"
    eval_data = json.loads(r_path.read_text(encoding="utf-8")) if r_path.exists() else None

    return {
        "kg_version": ver,
        "ingestion": {
            "status": "validated" if manifest and manifest.get("validation_passed") else "not_run",
            "created_at": manifest.get("created_at") if manifest else None,
            "documents": len(manifest.get("source_documents", [])) if manifest else 0,
            "nodes": manifest.get("total_nodes", 0) if manifest else 0,
            "relationships": manifest.get("total_relationships", 0) if manifest else 0,
        },
        "serving": {
            "status": "online" if neo_ok else "degraded",
            "neo4j_connected": neo_ok,
            "llm_provider": settings.llm_provider,
        },
        "evaluation": {
            "status": "completed" if eval_data else "not_run",
            "evaluated_at": eval_data.get("evaluated_at") if eval_data else None,
            "total_questions": eval_data.get("summary", {}).get("total_questions", 0) if eval_data else 0,
        },
    }
