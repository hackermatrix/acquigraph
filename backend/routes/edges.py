from __future__ import annotations

from typing import Generator, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from database import db
from models.graph import EdgeCreate, EdgeResponse
from services.neo4j_service import Neo4jService

router = APIRouter(prefix="/api/edges", tags=["edges"])


def get_service() -> Generator[Neo4jService, None, None]:
    with db.get_session() as session:
        yield Neo4jService(session)


@router.post("", response_model=EdgeResponse, status_code=201)
def create_edge(data: EdgeCreate, svc: Neo4jService = Depends(get_service)):
    """Create a typed relationship between two existing nodes."""
    try:
        return svc.create_edge(data)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("", response_model=list[EdgeResponse])
def list_edges(
    project_uid: Optional[str] = Query(None),
    svc: Neo4jService = Depends(get_service),
):
    """Return all relationships in the graph, optionally scoped to a project."""
    return svc.list_edges(project_uid=project_uid)


@router.delete("/{uid}")
def delete_edge(uid: str, svc: Neo4jService = Depends(get_service)):
    """Delete a relationship by its uid property."""
    deleted = svc.delete_edge(uid)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Edge '{uid}' not found.")
    return {"deleted": True, "uid": uid}
