from __future__ import annotations

from typing import Generator

from fastapi import APIRouter, Depends, HTTPException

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
def risk_summary(engine: RiskEngine = Depends(get_engine)):
    """Return aggregate risk counts and the top-5 highest-risk nodes."""
    return engine.get_risk_summary()


@router.get("/node/{uid}", response_model=RiskScore)
def node_risk(uid: str, engine: RiskEngine = Depends(get_engine)):
    """Calculate and return the risk score for a specific node."""
    result = engine.calculate_node_risk(uid)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Node '{uid}' not found.")
    return result


@router.post("/propagate", response_model=RiskSummary)
def propagate_risk(engine: RiskEngine = Depends(get_engine)):
    """
    Trigger a full risk recalculation across the entire graph.

    Walks from leaf nodes upward through OWNS/ACQUIRED chains,
    blending child scores into parent scores. Returns the updated summary.
    """
    engine.propagate_risk()
    return engine.get_risk_summary()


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
