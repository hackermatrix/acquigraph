from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from models.graph import RiskLevel


class RiskScore(BaseModel):
    uid: str
    label: str
    risk_level: RiskLevel
    risk_score: float = Field(..., ge=0.0, le=10.0)
    factors: dict = Field(default_factory=dict)

    @field_validator("risk_score", mode="before")
    @classmethod
    def clamp_risk_score(cls, v: float) -> float:
        return round(max(0.0, min(10.0, float(v))), 2)


class RiskSummary(BaseModel):
    total_nodes: int = Field(..., ge=0)
    critical_count: int = Field(..., ge=0)
    high_count: int = Field(..., ge=0)
    medium_count: int = Field(..., ge=0)
    low_count: int = Field(..., ge=0)
    top_risks: list[RiskScore] = Field(default_factory=list)
