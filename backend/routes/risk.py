from __future__ import annotations

from typing import Generator, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from database import db
from models.risk import RiskScore, RiskSummary
from services.neo4j_service import Neo4jService
from services.risk_engine import RiskEngine

router = APIRouter(prefix="/api/risk", tags=["risk"])


def get_engine() -> Generator[RiskEngine, None, None]:
    """FastAPI dependency — yields a RiskEngine bound to a fresh session."""
    with db.get_session() as session:
        yield RiskEngine(session)


def get_service() -> Generator[Neo4jService, None, None]:
    with db.get_session() as session:
        yield Neo4jService(session)


@router.get("/summary", response_model=RiskSummary)
def risk_summary(
    project_uid: Optional[str] = Query(None),
    project_id:  Optional[str] = Query(None),  # backward-compat alias
    engine: RiskEngine = Depends(get_engine),
):
    """Return aggregate risk counts and the top-5 highest-risk nodes."""
    return engine.get_risk_summary(project_uid=project_uid or project_id)


@router.get("/node/{uid}", response_model=RiskScore)
def node_risk(uid: str, engine: RiskEngine = Depends(get_engine)):
    """Calculate and return the risk score for a specific node."""
    result = engine.calculate_node_risk(uid)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Node '{uid}' not found.")
    return result


@router.post("/propagate", response_model=RiskSummary)
def propagate_risk(
    project_uid: Optional[str] = Query(None),
    project_id:  Optional[str] = Query(None),  # backward-compat alias
    engine: RiskEngine = Depends(get_engine),
):
    """
    Trigger a full risk recalculation, optionally scoped to one project.

    Walks from leaf nodes upward through OWNS/ACQUIRED chains,
    blending child scores into parent scores. Returns the updated summary.
    """
    scope = project_uid or project_id
    engine.propagate_risk(project_uid=scope)
    return engine.get_risk_summary(project_uid=scope)


@router.get("/attack-paths/{uid}")
def attack_paths(uid: str, svc: Neo4jService = Depends(get_service), engine: RiskEngine = Depends(get_engine)):
    """
    Return all attack paths from a company/subsidiary node down to
    critical or high-risk assets. Each path is an ordered list of nodes
    representing the acquisition → asset chain an attacker would traverse.
    """
    node = svc.get_node(uid)
    if node is None:
        raise HTTPException(status_code=404, detail=f"Node '{uid}' not found.")

    paths = engine.get_attack_paths(uid)
    return {
        "uid": uid,
        "label": node.label,
        "path_count": len(paths),
        "paths": paths,
    }
