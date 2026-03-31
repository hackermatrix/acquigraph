"""
Pytest fixtures for AcquiGraph backend tests.

Strategy:
  - Tests run against the real Neo4j instance (same as dev).
  - All test nodes carry a metadata marker {"_test": true} so they
    can be bulk-deleted without touching seed data.
  - Each test that needs data calls the `seed_test_graph` fixture,
    which creates a minimal Apex → CloudNova → cloudnova.io graph and
    tears it down (DETACH DELETE) after the test.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from database import db
from main import app
from models.graph import EdgeCreate, EdgeType, NodeCreate, NodeType, RiskLevel
from services.neo4j_service import Neo4jService


# ---------------------------------------------------------------------------
# Session fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session", autouse=True)
def connect_db():
    """Open the driver once for the entire test session."""
    db.connect()
    yield
    db.close()


@pytest.fixture()
def neo4j_session():
    """Yield a fresh Neo4j session for each test."""
    with db.get_session() as session:
        yield session


@pytest.fixture()
def svc(neo4j_session):
    """Yield a Neo4jService bound to a test session."""
    return Neo4jService(neo4j_session)


# ---------------------------------------------------------------------------
# FastAPI TestClient
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def client():
    """
    Session-scoped TestClient.  The lifespan is NOT re-run here because
    connect_db already opened the driver; we just want HTTP-level testing.
    """
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


# ---------------------------------------------------------------------------
# Seed / teardown helpers
# ---------------------------------------------------------------------------

_TEST_MARKER = {"_test": True}


def _make_node(label, node_type, risk, details=""):
    return NodeCreate(
        label=label,
        type=node_type,
        risk=risk,
        details=details,
        metadata=_TEST_MARKER,
    )


@pytest.fixture()
def seed_test_graph(svc):
    """
    Create a small test graph:
        Apex (Company, low)
            -[ACQUIRED]-> CloudNova (Subsidiary, high)
                -[OWNS]->  cloudnova.io (Domain, critical)

    Yields a dict of {key: NodeResponse} for use in tests.
    Performs DETACH DELETE on all test nodes after the test.
    """
    apex       = svc.create_node(_make_node("Apex Corp [TEST]",    NodeType.company,    RiskLevel.low))
    cloudnova  = svc.create_node(_make_node("CloudNova [TEST]",    NodeType.subsidiary, RiskLevel.high))
    domain     = svc.create_node(_make_node("cloudnova.io [TEST]", NodeType.domain,     RiskLevel.critical))

    edge_acq = svc.create_edge(EdgeCreate(
        source_uid=apex.uid, target_uid=cloudnova.uid,
        type=EdgeType.acquired, properties={"date": "2023-06-15"},
    ))
    edge_owns = svc.create_edge(EdgeCreate(
        source_uid=cloudnova.uid, target_uid=domain.uid,
        type=EdgeType.owns,
    ))

    nodes = {"apex": apex, "cloudnova": cloudnova, "domain": domain}
    edges = {"acquired": edge_acq, "owns": edge_owns}

    yield {"nodes": nodes, "edges": edges}

    # Teardown — remove every node created by this fixture
    for node in nodes.values():
        svc.delete_node(node.uid)
