"""
Integration tests for the Projects API routes.

Strategy:
  - Tests run against the real Neo4j instance.
  - A `test_project` fixture creates a project before each test and
    deletes it (with all associated nodes) after.
  - Isolation tests spin up two projects, verify no data bleeds between
    them, and clean up in a finally block.
"""
from __future__ import annotations

import pytest

from database import db


_TEST_PROJECT_NAME = "Test Project [PYTEST]"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def test_project(client):
    """Create a project, yield its response dict, delete it after the test."""
    r = client.post("/api/projects", json={"name": _TEST_PROJECT_NAME})
    assert r.status_code == 201
    project = r.json()
    yield project
    client.delete(f"/api/projects/{project['uid']}")


# ---------------------------------------------------------------------------
# POST /api/projects
# ---------------------------------------------------------------------------


class TestCreateProject:
    def test_returns_201(self, client):
        r = client.post("/api/projects", json={"name": _TEST_PROJECT_NAME})
        assert r.status_code == 201
        client.delete(f"/api/projects/{r.json()['uid']}")

    def test_response_has_uid(self, client):
        r = client.post("/api/projects", json={"name": _TEST_PROJECT_NAME})
        assert "uid" in r.json()
        client.delete(f"/api/projects/{r.json()['uid']}")

    def test_name_is_preserved(self, client):
        r = client.post("/api/projects", json={"name": _TEST_PROJECT_NAME})
        assert r.json()["name"] == _TEST_PROJECT_NAME
        client.delete(f"/api/projects/{r.json()['uid']}")

    def test_node_count_starts_at_zero(self, client):
        r = client.post("/api/projects", json={"name": _TEST_PROJECT_NAME})
        assert r.json()["node_count"] == 0
        client.delete(f"/api/projects/{r.json()['uid']}")

    def test_optional_cik_accepted(self, client):
        r = client.post(
            "/api/projects",
            json={"name": _TEST_PROJECT_NAME, "cik": "0000320193"},
        )
        assert r.status_code == 201
        assert r.json()["cik"] == "0000320193"
        client.delete(f"/api/projects/{r.json()['uid']}")

    def test_optional_ticker_accepted(self, client):
        r = client.post(
            "/api/projects",
            json={"name": _TEST_PROJECT_NAME, "ticker": "AAPL"},
        )
        assert r.status_code == 201
        assert r.json()["ticker"] == "AAPL"
        client.delete(f"/api/projects/{r.json()['uid']}")

    def test_missing_name_returns_422(self, client):
        r = client.post("/api/projects", json={})
        assert r.status_code == 422

    def test_empty_name_returns_422(self, client):
        r = client.post("/api/projects", json={"name": ""})
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# GET /api/projects
# ---------------------------------------------------------------------------


class TestListProjects:
    def test_returns_200(self, client, test_project):
        r = client.get("/api/projects")
        assert r.status_code == 200

    def test_returns_list(self, client, test_project):
        r = client.get("/api/projects")
        assert isinstance(r.json(), list)

    def test_contains_created_project(self, client, test_project):
        r = client.get("/api/projects")
        uids = [p["uid"] for p in r.json()]
        assert test_project["uid"] in uids

    def test_project_has_node_count(self, client, test_project):
        r = client.get("/api/projects")
        match = next(p for p in r.json() if p["uid"] == test_project["uid"])
        assert "node_count" in match

    def test_project_response_has_uid_and_name(self, client, test_project):
        r = client.get("/api/projects")
        match = next(p for p in r.json() if p["uid"] == test_project["uid"])
        assert match["uid"] == test_project["uid"]
        assert match["name"] == _TEST_PROJECT_NAME


# ---------------------------------------------------------------------------
# GET /api/projects/{uid}
# ---------------------------------------------------------------------------


class TestGetProject:
    def test_returns_200(self, client, test_project):
        r = client.get(f"/api/projects/{test_project['uid']}")
        assert r.status_code == 200

    def test_returns_correct_name(self, client, test_project):
        r = client.get(f"/api/projects/{test_project['uid']}")
        assert r.json()["name"] == _TEST_PROJECT_NAME

    def test_response_has_counts(self, client, test_project):
        r = client.get(f"/api/projects/{test_project['uid']}")
        body = r.json()
        assert "node_count" in body
        assert "edge_count" in body

    def test_nonexistent_uid_returns_404(self, client):
        r = client.get("/api/projects/nonexistent-uid-xyz")
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# DELETE /api/projects/{uid}
# ---------------------------------------------------------------------------


class TestDeleteProject:
    def test_returns_200(self, client):
        r = client.post("/api/projects", json={"name": _TEST_PROJECT_NAME})
        uid = r.json()["uid"]
        r_del = client.delete(f"/api/projects/{uid}")
        assert r_del.status_code == 200

    def test_project_absent_after_delete(self, client):
        r = client.post("/api/projects", json={"name": _TEST_PROJECT_NAME})
        uid = r.json()["uid"]
        client.delete(f"/api/projects/{uid}")
        assert client.get(f"/api/projects/{uid}").status_code == 404

    def test_associated_nodes_deleted(self, client):
        """Nodes belonging to a project must be removed when the project is deleted."""
        r = client.post("/api/projects", json={"name": _TEST_PROJECT_NAME})
        uid = r.json()["uid"]

        client.post(
            "/api/nodes",
            json={
                "label":      "Cascade Test Node [PYTEST]",
                "type":       "Company",
                "risk":       "low",
                "project_id": uid,
            },
        )
        client.delete(f"/api/projects/{uid}")

        with db.get_session() as session:
            result = session.run(
                "MATCH (n)-[:BELONGS_TO]->(p:Project {uid: $uid}) RETURN count(n) AS cnt",
                uid=uid,
            ).single()
        assert result["cnt"] == 0

    def test_nonexistent_uid_returns_404(self, client):
        r = client.delete("/api/projects/nonexistent-uid-xyz")
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# GET /api/projects/{uid}/graph
# ---------------------------------------------------------------------------


class TestProjectGraph:
    def test_returns_200(self, client, test_project):
        r = client.get(f"/api/projects/{test_project['uid']}/graph")
        assert r.status_code == 200

    def test_response_has_nodes_and_edges(self, client, test_project):
        r = client.get(f"/api/projects/{test_project['uid']}/graph")
        body = r.json()
        assert "nodes" in body
        assert "edges" in body

    def test_empty_project_has_no_nodes(self, client, test_project):
        r = client.get(f"/api/projects/{test_project['uid']}/graph")
        assert r.json()["nodes"] == []

    def test_node_added_to_project_appears_in_graph(self, client, test_project):
        uid = test_project["uid"]
        client.post(
            "/api/nodes",
            json={
                "label":      "Graph Node [PYTEST]",
                "type":       "Company",
                "risk":       "low",
                "project_id": uid,
            },
        )
        r = client.get(f"/api/projects/{uid}/graph")
        labels = [n["label"] for n in r.json()["nodes"]]
        assert "Graph Node [PYTEST]" in labels

    def test_graph_is_scoped_to_project(self, client):
        """Nodes from project A must not appear in project B's graph."""
        r_a = client.post("/api/projects", json={"name": "Project A [PYTEST]"})
        r_b = client.post("/api/projects", json={"name": "Project B [PYTEST]"})
        uid_a = r_a.json()["uid"]
        uid_b = r_b.json()["uid"]
        try:
            client.post(
                "/api/nodes",
                json={
                    "label":      "Only In A [PYTEST]",
                    "type":       "Company",
                    "risk":       "low",
                    "project_id": uid_a,
                },
            )
            graph_b = client.get(f"/api/projects/{uid_b}/graph").json()
            assert all(n["label"] != "Only In A [PYTEST]" for n in graph_b["nodes"])
        finally:
            client.delete(f"/api/projects/{uid_a}")
            client.delete(f"/api/projects/{uid_b}")

    def test_nonexistent_project_returns_404(self, client):
        r = client.get("/api/projects/nonexistent-uid-xyz/graph")
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# GET /api/projects/{uid}/risk/summary
# ---------------------------------------------------------------------------


class TestProjectRiskSummary:
    def test_returns_200(self, client, test_project):
        r = client.get(f"/api/projects/{test_project['uid']}/risk/summary")
        assert r.status_code == 200

    def test_response_has_risk_count_fields(self, client, test_project):
        r = client.get(f"/api/projects/{test_project['uid']}/risk/summary")
        body = r.json()
        assert "total_nodes"    in body
        assert "critical_count" in body
        assert "high_count"     in body
        assert "medium_count"   in body
        assert "low_count"      in body

    def test_empty_project_has_zero_counts(self, client, test_project):
        r = client.get(f"/api/projects/{test_project['uid']}/risk/summary")
        body = r.json()
        assert body["total_nodes"] == 0

    def test_nonexistent_project_returns_404(self, client):
        r = client.get("/api/projects/nonexistent-uid-xyz/risk/summary")
        assert r.status_code == 404
