from __future__ import annotations

import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from shared.config import settings
from shared.neo4j_client import Neo4jClient
from shared.schemas import AskRequest, AskResponse
from qa_pipeline.service import answer_question

_neo4j_client: Neo4jClient | None = None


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
    version="1.0.0",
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
    return {"status": "ok", "neo4j_connected": neo_ok, "kg_version": settings.kg_version}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    if _neo4j_client is None:
        raise HTTPException(status_code=503, detail="Neo4j client not initialized")
    return answer_question(req.question, top_k=req.top_k, client=_neo4j_client)


@app.get("/graph/stats")
def graph_stats():
    if _neo4j_client is None:
        raise HTTPException(status_code=503, detail="Neo4j client not initialized")
    return _neo4j_client.get_counts_by_type()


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


@app.get("/kg/manifest")
def kg_manifest():
    m_path = settings.snapshots_dir / f"kg_{settings.kg_version}" / "build_manifest.json"
    if not m_path.exists():
        raise HTTPException(status_code=404, detail=f"Manifest not found for {settings.kg_version}")
    return json.loads(m_path.read_text(encoding="utf-8"))


@app.get("/eval/report")
def eval_report():
    r_path = settings.reports_dir / f"eval_report_{settings.kg_version}.json"
    if not r_path.exists():
        return {"available": False, "kg_version": settings.kg_version}
    data = json.loads(r_path.read_text(encoding="utf-8"))
    return {
        "available": True,
        "kg_version": data.get("kg_version", settings.kg_version),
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

    m_path = settings.snapshots_dir / f"kg_{settings.kg_version}" / "build_manifest.json"
    manifest = json.loads(m_path.read_text(encoding="utf-8")) if m_path.exists() else None

    r_path = settings.reports_dir / f"eval_report_{settings.kg_version}.json"
    eval_data = json.loads(r_path.read_text(encoding="utf-8")) if r_path.exists() else None

    return {
        "kg_version": settings.kg_version,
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
