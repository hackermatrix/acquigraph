"""
Project management routes.

A "project" is a named graph workspace scoped to a root company.
Nodes are assigned a project_id equal to the root company node's uid.
EDGAR imports create projects automatically; this router handles
manual creation, listing, and deletion.
"""
from __future__ import annotations

from typing import Generator

from fastapi import APIRouter, Depends, HTTPException

from database import db
from models.project import ProjectCreate, ProjectResponse
from services.neo4j_service import Neo4jService

router = APIRouter(prefix="/api/projects", tags=["projects"])


def get_service() -> Generator[Neo4jService, None, None]:
    with db.get_session() as session:
        yield Neo4jService(session)


@router.get("", response_model=list[ProjectResponse])
def list_projects(svc: Neo4jService = Depends(get_service)):
    """Return all projects ordered by creation date (newest first)."""
    return svc.list_projects()


@router.post("", response_model=ProjectResponse, status_code=201)
def create_project(data: ProjectCreate, svc: Neo4jService = Depends(get_service)):
    """
    Manually create a :Project node.

    For EDGAR-sourced projects use POST /api/edgar/import/{cik} instead —
    that pipeline creates the project and all subsidiary nodes automatically.
    """
    return svc.create_project(data)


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
