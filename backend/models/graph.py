from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class NodeType(str, Enum):
    company = "company"
    subsidiary = "subsidiary"
    domain = "domain"
    ip_range = "ip_range"
    cloud = "cloud"
    vendor = "vendor"


class RiskLevel(str, Enum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"


class EdgeType(str, Enum):
    acquired = "acquired"
    owns = "owns"
    resolves_to = "resolves_to"
    depends_on = "depends_on"
    provides_service = "provides_service"


class NodeCreate(BaseModel):
    label: str = Field(..., min_length=1, max_length=255)
    type: NodeType
    risk: RiskLevel
    details: Optional[str] = None
    metadata: Optional[dict] = None
    project_id: Optional[str] = None


class NodeResponse(BaseModel):
    uid: str
    label: str
    type: NodeType
    risk: RiskLevel
    risk_score: float = Field(..., ge=0.0, le=10.0)
    x: Optional[float] = None
    y: Optional[float] = None
    details: Optional[str] = None
    metadata: Optional[dict] = None
    created_at: Optional[datetime] = None
    project_id: Optional[str] = None

    @field_validator("risk_score", mode="before")
    @classmethod
    def clamp_risk_score(cls, v: float) -> float:
        return round(max(0.0, min(10.0, float(v))), 2)


class EdgeCreate(BaseModel):
    source_uid: str = Field(..., min_length=1)
    target_uid: str = Field(..., min_length=1)
    type: EdgeType
    properties: Optional[dict] = None


class EdgeResponse(BaseModel):
    uid: str
    source_uid: str
    target_uid: str
    type: EdgeType
    properties: Optional[dict] = None


class GraphResponse(BaseModel):
    nodes: list[NodeResponse]
    edges: list[EdgeResponse]


class ClusterInfo(BaseModel):
    id: str
    label: str
    jurisdiction: str
    count: int
    risk_summary: dict[str, int]
    child_uids: list[str]


class ClusteredGraphResponse(BaseModel):
    clusters: list[ClusterInfo]
    unclustered_nodes: list[NodeResponse]
    edges: list[EdgeResponse]
    is_clustered: bool


def new_uid() -> str:
    """Generate a new UUID4 string. Use wherever a uid is needed."""
    return str(uuid4())
