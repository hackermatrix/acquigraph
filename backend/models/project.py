from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    cik: Optional[str] = None
    ticker: Optional[str] = None
    industry: Optional[str] = None
    sic_code: Optional[str] = None


class ProjectResponse(BaseModel):
    uid: str
    name: str
    cik: Optional[str] = None
    ticker: Optional[str] = None
    industry: Optional[str] = None
    sic_code: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    node_count: int = 0
    edge_count: int = 0


class ProjectListItem(BaseModel):
    uid: str
    name: str
    ticker: Optional[str] = None
    node_count: int = 0
    updated_at: Optional[datetime] = None
