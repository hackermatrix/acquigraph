from __future__ import annotations

import json
from typing import Generator, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse

from database import Neo4jManager, db
from models.graph import EdgeCreate, GraphResponse, NodeCreate
from services.neo4j_service import Neo4jService

router = APIRouter(prefix="/api/graph", tags=["graph"])


def get_service() -> Generator[Neo4jService, None, None]:
    """FastAPI dependency — yields a Neo4jService bound to a fresh session."""
    with db.get_session() as session:
        yield Neo4jService(session)


@router.get("", response_model=GraphResponse)
def get_full_graph(
    project_uid: Optional[str] = Query(None),
    project_id:  Optional[str] = Query(None),  # backward-compat alias
    svc: Neo4jService = Depends(get_service),
):
    """Return every node and relationship, optionally scoped to a project."""
    return svc.get_full_graph(project_uid=project_uid or project_id)


@router.post("/import", response_model=GraphResponse)
def import_graph(payload: GraphResponse, svc: Neo4jService = Depends(get_service)):
    """
    Clear the database and re-import from the supplied GraphResponse payload.

    Nodes are created first; edges are matched by the UIDs present in the
    payload, so source_uid / target_uid must reference nodes in the same import.
    """
    svc.clear_graph()

    uid_remap: dict[str, str] = {}

    for node in payload.nodes:
        created = svc.create_node(
            NodeCreate(
                label=node.label,
                type=node.type,
                risk=node.risk,
                details=node.details,
                metadata=node.metadata,
            )
        )
        uid_remap[node.uid] = created.uid

    failed_edges: list[str] = []
    for edge in payload.edges:
        src = uid_remap.get(edge.source_uid)
        tgt = uid_remap.get(edge.target_uid)
        if src is None or tgt is None:
            failed_edges.append(edge.uid)
            continue
        try:
            svc.create_edge(
                EdgeCreate(
                    source_uid=src,
                    target_uid=tgt,
                    type=edge.type,
                    properties=edge.properties,
                )
            )
        except Exception:
            failed_edges.append(edge.uid)

    if failed_edges:
        # Non-fatal — return graph with a warning header
        graph = svc.get_full_graph()
        response = JSONResponse(
            content=graph.model_dump(mode="json"),
            status_code=207,
            headers={"X-Failed-Edges": ",".join(failed_edges)},
        )
        return response

    return svc.get_full_graph()


@router.get("/export")
def export_graph(svc: Neo4jService = Depends(get_service)):
    """Export the full graph as a downloadable JSON file."""
    graph = svc.get_full_graph()
    content = json.dumps(graph.model_dump(mode="json"), indent=2, default=str)
    return JSONResponse(
        content=json.loads(content),
        headers={
            "Content-Disposition": 'attachment; filename="acquigraph_export.json"'
        },
    )
