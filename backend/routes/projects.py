"""
Project management routes.

A "project" is a named graph workspace scoped to a root company.
Nodes belong to a project via (n)-[:BELONGS_TO]->(p:Project).
EDGAR imports create projects automatically; this router handles
manual creation, listing, detail retrieval, scoped graph/risk views,
and deletion.
"""
from __future__ import annotations

from typing import Generator

from fastapi import APIRouter, Depends, HTTPException

from database import db
from models.graph import ClusteredGraphResponse, GraphResponse
from models.project import ProjectCreate, ProjectListItem, ProjectResponse
from models.risk import RiskSummary
from services.neo4j_service import Neo4jService
from services.risk_engine import RiskEngine

router = APIRouter(prefix="/api/projects", tags=["projects"])


def get_service() -> Generator[Neo4jService, None, None]:
    with db.get_session() as session:
        yield Neo4jService(session)


def get_engine() -> Generator[RiskEngine, None, None]:
    with db.get_session() as session:
        yield RiskEngine(session)


# ---------------------------------------------------------------------------
# Collection endpoints
# ---------------------------------------------------------------------------

@router.get("", response_model=list[ProjectResponse])
def list_projects(svc: Neo4jService = Depends(get_service)):
    """Return all projects with node/edge counts, ordered by creation date (newest first)."""
    return svc.list_projects()


@router.post("", response_model=ProjectResponse, status_code=201)
def create_project(data: ProjectCreate, svc: Neo4jService = Depends(get_service)):
    """
    Manually create a :Project node.

    For EDGAR-sourced projects use POST /api/edgar/import/{cik} instead —
    that pipeline creates the project and all subsidiary nodes automatically.
    """
    return svc.create_project(data)


# ---------------------------------------------------------------------------
# Single-project endpoints
# ---------------------------------------------------------------------------

@router.get("/{uid}", response_model=ProjectResponse)
def get_project(uid: str, svc: Neo4jService = Depends(get_service)):
    """Return project details including current node and edge counts."""
    project = svc.get_project(uid)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{uid}' not found.")
    return project


@router.delete("/{uid}", status_code=200)
def delete_project(uid: str, svc: Neo4jService = Depends(get_service)):
    """
    Delete a project and every node that BELONGS_TO it (DETACH DELETE).
    Irreversible — all member nodes and their relationships are removed.
    """
    project = svc.get_project(uid)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{uid}' not found.")
    svc.delete_project(uid)
    return {"deleted": True, "uid": uid, "name": project.name}


@router.get("/{uid}/graph", response_model=GraphResponse)
def get_project_graph(uid: str, svc: Neo4jService = Depends(get_service)):
    """
    Return the full graph scoped to a single project via BELONGS_TO.

    Equivalent to GET /api/graph?project_id={uid} but with an explicit
    404 when the project does not exist.
    """
    project = svc.get_project(uid)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{uid}' not found.")
    return svc.get_full_graph(project_uid=uid)


@router.get("/{uid}/graph/clustered", response_model=ClusteredGraphResponse)
def get_clustered_project_graph(
    uid: str,
    cluster_threshold: int = 30,
    group_by: str = "jurisdiction",
    svc: Neo4jService = Depends(get_service),
):
    """
    Return the project graph with nodes grouped into clusters when the total
    node count meets or exceeds *cluster_threshold* (default 30).

    **group_by** controls the clustering strategy:
    - ``jurisdiction`` (default) — :Subsidiary nodes grouped by jurisdiction.
    - ``risk``         — :Subsidiary nodes grouped by risk level.
    - ``type``         — all non-:Company nodes grouped by node type.

    When clustering is applied (``is_clustered=True``):
    - ``clusters`` — one entry per group plus an "Other" bucket for small
      groups.  Each cluster carries a ``risk_summary`` and ``child_uids``.
    - ``unclustered_nodes`` — always-visible nodes (critical/high-risk,
      :Company nodes, and nodes below the min-group threshold).
    - ``edges`` — rewritten so clustered targets point at the cluster id.

    When below the threshold (``is_clustered=False``) the response is
    equivalent to GET /api/projects/{uid}/graph and ``clusters`` is empty.
    """
    project = svc.get_project(uid)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{uid}' not found.")
    return svc.get_clustered_graph(
        project_uid=uid,
        cluster_threshold=cluster_threshold,
        group_by=group_by,
    )


@router.get("/{uid}/risk/summary", response_model=RiskSummary)
def get_project_risk_summary(
    uid: str,
    svc: Neo4jService = Depends(get_service),
    engine: RiskEngine = Depends(get_engine),
):
    """Return aggregate risk counts and top risks scoped to a single project."""
    project = svc.get_project(uid)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{uid}' not found.")
    return engine.get_risk_summary(project_uid=uid)
