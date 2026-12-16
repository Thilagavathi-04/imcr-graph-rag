from __future__ import annotations

from enum import Enum
from typing import Any
from pydantic import BaseModel, Field, field_validator


class EntityLabel(str, Enum):
    GUIDELINE = "Guideline"
    CONDITION = "Condition"
    SYMPTOM = "Symptom"
    INVESTIGATION = "Investigation"
    DRUG = "Drug"
    DOSE = "Dose"
    PROCEDURE = "Procedure"
    RED_FLAG = "RedFlag"
    REFERRAL_CRITERION = "ReferralCriterion"
    CARE_LEVEL = "CareLevel"
    CLINICAL_RULE = "ClinicalRule"


class RelationshipType(str, Enum):
    COVERS_CONDITION = "COVERS_CONDITION"
    HAS_SYMPTOM = "HAS_SYMPTOM"
    REQUIRES_INVESTIGATION = "REQUIRES_INVESTIGATION"
    TREATED_WITH = "TREATED_WITH"
    HAS_DOSE = "HAS_DOSE"
    REQUIRES_PROCEDURE = "REQUIRES_PROCEDURE"
    HAS_RED_FLAG = "HAS_RED_FLAG"
    HAS_REFERRAL_CRITERION = "HAS_REFERRAL_CRITERION"
    MANAGED_AT_CARE_LEVEL = "MANAGED_AT_CARE_LEVEL"
    REFERRED_TO_CARE_LEVEL = "REFERRED_TO_CARE_LEVEL"
    HAS_RECOMMENDATION = "HAS_RECOMMENDATION"
    LEADS_TO = "LEADS_TO"


class SourceDocumentMeta(BaseModel):
    doc_id: str
    title: str
    source_url: str
    local_path: str
    sha256: str
    file_size_bytes: int
    page_count: int = 0
    downloaded_at: str


class ExtractedPage(BaseModel):
    doc_id: str
    title: str
    source_url: str
    page_number: int = Field(ge=1)
    text: str
    tables: list[list[list[str]]] = Field(default_factory=list)
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    flowchart_edges: list[dict[str, str]] = Field(default_factory=list)
    extraction_method: str
    ocr_used: bool = False


class GraphNode(BaseModel):
    node_id: str
    label: EntityLabel
    name: str
    canonical_name: str
    description: str = ""
    aliases: list[str] = Field(default_factory=list)
    guideline_name: str
    source_document: str
    source_page: int = Field(ge=1)
    source_url: str
    additional_sources: list[dict[str, Any]] = Field(default_factory=list)
    extraction_method: str = "hybrid_structured"
    kg_version: str = "v1.0"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name", "canonical_name", "guideline_name", "source_document", "source_url")
    @classmethod
    def must_not_be_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Field must not be empty")
        return v.strip()


class GraphRelationship(BaseModel):
    rel_id: str
    source_id: str
    target_id: str
    rel_type: RelationshipType
    guideline_name: str
    source_document: str
    source_page: int = Field(ge=1)
    source_url: str
    evidence_text: str = ""
    kg_version: str = "v1.0"


class BuildManifest(BaseModel):
    kg_version: str
    created_at: str
    source_documents: list[SourceDocumentMeta]
    total_nodes: int
    total_relationships: int
    node_counts_by_label: dict[str, int]
    relationship_counts_by_type: dict[str, int]
    snapshot_checksum: str
    validation_passed: bool
    validation_errors: list[str] = Field(default_factory=list)


# --- Serving / Q&A API Schemas ---

class Citation(BaseModel):
    guideline_name: str
    source_document: str
    page: int
    source_url: str
    snippet: str = ""


class GraphEdgeView(BaseModel):
    source: str
    source_label: str
    relationship: str
    target: str
    target_label: str
    guideline_name: str
    page: int


class AnswerItem(BaseModel):
    text: str
    citation_ids: list[int] = Field(default_factory=list)  # 1-based indices into citations


class AnswerSection(BaseModel):
    title: str
    items: list[AnswerItem] = Field(default_factory=list)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    top_k: int = Field(default=8, ge=1, le=25)


class AskResponse(BaseModel):
    question: str
    answer: str
    summary: str = ""
    primary_guideline: str = ""
    primary_source_document: str = ""
    sections: list[AnswerSection] = Field(default_factory=list)
    refused: bool
    refusal_reason: str = ""
    identified_entities: list[str] = Field(default_factory=list)
    matched_guidelines: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    graph_paths: list[GraphEdgeView] = Field(default_factory=list)
    grounding_score: float = 0.0
    kg_version: str = "v1.0"
