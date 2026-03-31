from __future__ import annotations

from typing import Generator, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from database import db
from models.graph import NodeCreate, NodeResponse, NodeType, RiskLevel
from services.neo4j_service import Neo4jService

router = APIRouter(prefix="/api/nodes", tags=["nodes"])


def get_service() -> Generator[Neo4jService, None, None]:
    with db.get_session() as session:
        yield Neo4jService(session)


@router.post("", response_model=NodeResponse, status_code=201)
def create_node(data: NodeCreate, svc: Neo4jService = Depends(get_service)):
    """Create a new node with the correct Neo4j label and a generated UID."""
    return svc.create_node(data)


@router.get("", response_model=list[NodeResponse])
def list_nodes(
    type:        Optional[NodeType]  = Query(None),
    risk:        Optional[RiskLevel] = Query(None),
    project_uid: Optional[str]       = Query(None),
    svc:         Neo4jService        = Depends(get_service),
):
    """List all nodes, optionally filtered by type, risk level, and/or project."""
    return svc.list_nodes(node_type=type, risk=risk, project_uid=project_uid)


@router.get("/{uid}")
def get_node(uid: str, svc: Neo4jService = Depends(get_service)):
    """Return a node with its direct connections."""
    result = svc.get_node_with_connections(uid)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Node '{uid}' not found.")
    return result


@router.put("/{uid}", response_model=NodeResponse)
def update_node(uid: str, data: NodeCreate, svc: Neo4jService = Depends(get_service)):
    """Update mutable properties on an existing node."""
    result = svc.update_node(uid, data)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Node '{uid}' not found.")
    return result


@router.delete("/{uid}")
def delete_node(uid: str, svc: Neo4jService = Depends(get_service)):
    """Delete a node and all its relationships (DETACH DELETE)."""
    deleted = svc.delete_node(uid)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Node '{uid}' not found.")
    return {"deleted": True, "uid": uid}
