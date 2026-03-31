"""Integration tests for the FastAPI REST endpoints."""
from __future__ import annotations

import pytest


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

class TestHealth:
    def test_returns_200(self, client):
        r = client.get("/api/health")
        assert r.status_code == 200

    def test_neo4j_connected(self, client):
        r = client.get("/api/health")
        body = r.json()
        assert body["status"] == "ok"
        assert body["neo4j"] == "connected"


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------

class TestGetFullGraph:
    def test_returns_200(self, client, seed_test_graph):
        r = client.get("/api/graph")
        assert r.status_code == 200

    def test_returns_nodes_and_edges_keys(self, client, seed_test_graph):
        r = client.get("/api/graph")
        body = r.json()
        assert "nodes" in body
        assert "edges" in body

    def test_contains_seeded_nodes(self, client, seed_test_graph):
        r = client.get("/api/graph")
        uids = {n["uid"] for n in r.json()["nodes"]}
        for node in seed_test_graph["nodes"].values():
            assert node.uid in uids

    def test_contains_seeded_edges(self, client, seed_test_graph):
        r = client.get("/api/graph")
        uids = {e["uid"] for e in r.json()["edges"]}
        for edge in seed_test_graph["edges"].values():
            assert edge.uid in uids


# ---------------------------------------------------------------------------
# Nodes — CRUD
# ---------------------------------------------------------------------------

class TestCreateNode:
    def test_returns_201(self, client, svc):
        r = client.post("/api/nodes", json={
            "label": "API Test Node", "type": "vendor",
            "risk": "low", "metadata": {"_test": True},
        })
        assert r.status_code == 201
        uid = r.json()["uid"]
        svc.delete_node(uid)  # cleanup

    def test_response_has_uid(self, client, svc):
        r = client.post("/api/nodes", json={
            "label": "UID Test", "type": "domain", "risk": "medium",
            "metadata": {"_test": True},
        })
        body = r.json()
        assert "uid" in body
        assert len(body["uid"]) > 0
        svc.delete_node(body["uid"])

    def test_response_fields_match_input(self, client, svc):
        payload = {"label": "FieldCheck", "type": "cloud", "risk": "high",
                   "details": "test detail", "metadata": {"_test": True}}
        r = client.post("/api/nodes", json=payload)
        body = r.json()
        assert body["label"]   == "FieldCheck"
        assert body["type"]    == "cloud"
        assert body["risk"]    == "high"
        assert body["details"] == "test detail"
        svc.delete_node(body["uid"])

    def test_rejects_missing_label(self, client):
        r = client.post("/api/nodes", json={"type": "company", "risk": "low"})
        assert r.status_code == 422

    def test_rejects_invalid_type(self, client):
        r = client.post("/api/nodes", json={
            "label": "X", "type": "invalid_type", "risk": "low",
        })
        assert r.status_code == 422

    def test_rejects_invalid_risk(self, client):
        r = client.post("/api/nodes", json={
            "label": "X", "type": "company", "risk": "extreme",
        })
        assert r.status_code == 422


class TestGetNode:
    def test_returns_node_with_connections(self, client, seed_test_graph):
        uid = seed_test_graph["nodes"]["apex"].uid
        r = client.get(f"/api/nodes/{uid}")
        assert r.status_code == 200
        body = r.json()
        assert body["node"]["uid"] == uid
        assert "neighbors" in body
        assert "edges" in body

    def test_neighbors_include_cloudnova(self, client, seed_test_graph):
        apex_uid = seed_test_graph["nodes"]["apex"].uid
        cn_uid   = seed_test_graph["nodes"]["cloudnova"].uid
        r = client.get(f"/api/nodes/{apex_uid}")
        neighbor_uids = {n["uid"] for n in r.json()["neighbors"]}
        assert cn_uid in neighbor_uids

    def test_404_unknown_uid(self, client):
        r = client.get("/api/nodes/does-not-exist-xyz")
        assert r.status_code == 404


class TestUpdateNode:
    def test_updates_label(self, client, svc, seed_test_graph):
        uid = seed_test_graph["nodes"]["cloudnova"].uid
        r = client.put(f"/api/nodes/{uid}", json={
            "label": "CloudNova Updated", "type": "subsidiary",
            "risk": "medium", "metadata": {"_test": True},
        })
        assert r.status_code == 200
        assert r.json()["label"] == "CloudNova Updated"

    def test_404_unknown_uid(self, client):
        r = client.put("/api/nodes/no-such-uid", json={
            "label": "X", "type": "company", "risk": "low",
        })
        assert r.status_code == 404


class TestDeleteNode:
    def test_deletes_node(self, client, svc):
        node = svc.create_node(
            __import__("tests.conftest", fromlist=["_make_node"])
            ._make_node("DeleteMe [TEST]", __import__("models.graph", fromlist=["NodeType"]).NodeType.vendor,
                        __import__("models.graph", fromlist=["RiskLevel"]).RiskLevel.low)
        )
        r = client.delete(f"/api/nodes/{node.uid}")
        assert r.status_code == 200
        assert r.json()["deleted"] is True
        assert svc.get_node(node.uid) is None

    def test_node_gone_after_delete(self, client, seed_test_graph):
        """Delete a node then verify GET returns 404."""
        # Create an isolated node so we don't disturb the seeded graph
        from tests.conftest import _make_node
        from models.graph import NodeType, RiskLevel
        from services.neo4j_service import Neo4jService

        # Use the svc from seed_test_graph's session via client route
        r_create = client.post("/api/nodes", json={
            "label": "Ephemeral [TEST]", "type": "vendor", "risk": "low",
            "metadata": {"_test": True},
        })
        uid = r_create.json()["uid"]
        client.delete(f"/api/nodes/{uid}")
        r_get = client.get(f"/api/nodes/{uid}")
        assert r_get.status_code == 404

    def test_404_unknown_uid(self, client):
        r = client.delete("/api/nodes/no-such-uid-xyz")
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Edges — CRUD
# ---------------------------------------------------------------------------

class TestCreateEdge:
    def test_creates_edge(self, client, seed_test_graph):
        """Create a DEPENDS_ON edge between two seeded nodes."""
        apex_uid   = seed_test_graph["nodes"]["apex"].uid
        domain_uid = seed_test_graph["nodes"]["domain"].uid

        r = client.post("/api/edges", json={
            "source_uid": apex_uid,
            "target_uid": domain_uid,
            "type": "depends_on",
        })
        assert r.status_code == 201
        body = r.json()
        assert body["source_uid"] == apex_uid
        assert body["target_uid"] == domain_uid
        assert body["type"]       == "depends_on"

        # Cleanup the extra edge
        client.delete(f"/api/edges/{body['uid']}")

    def test_rejects_nonexistent_nodes(self, client):
        r = client.post("/api/edges", json={
            "source_uid": "ghost-uid-1",
            "target_uid": "ghost-uid-2",
            "type": "owns",
        })
        assert r.status_code in (404, 422)

    def test_rejects_invalid_edge_type(self, client, seed_test_graph):
        r = client.post("/api/edges", json={
            "source_uid": seed_test_graph["nodes"]["apex"].uid,
            "target_uid": seed_test_graph["nodes"]["domain"].uid,
            "type": "buys",
        })
        assert r.status_code == 422


class TestDeleteEdge:
    def test_deletes_edge(self, client, seed_test_graph):
        """Create then delete an edge via the API."""
        apex_uid   = seed_test_graph["nodes"]["apex"].uid
        domain_uid = seed_test_graph["nodes"]["domain"].uid

        r_create = client.post("/api/edges", json={
            "source_uid": apex_uid, "target_uid": domain_uid, "type": "owns",
        })
        edge_uid = r_create.json()["uid"]
        r_del = client.delete(f"/api/edges/{edge_uid}")
        assert r_del.status_code == 200
        assert r_del.json()["deleted"] is True

    def test_404_unknown_edge(self, client):
        r = client.delete("/api/edges/no-such-edge-uid")
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Risk endpoints
# ---------------------------------------------------------------------------

class TestRiskSummary:
    def test_returns_200(self, client, seed_test_graph):
        r = client.get("/api/risk/summary")
        assert r.status_code == 200

    def test_response_structure(self, client, seed_test_graph):
        body = client.get("/api/risk/summary").json()
        for key in ("total_nodes", "critical_count", "high_count",
                    "medium_count", "low_count", "top_risks"):
            assert key in body, f"Missing key: {key}"

    def test_counts_are_non_negative(self, client, seed_test_graph):
        body = client.get("/api/risk/summary").json()
        for key in ("total_nodes", "critical_count", "high_count",
                    "medium_count", "low_count"):
            assert body[key] >= 0

    def test_counts_sum_to_total(self, client, seed_test_graph):
        body = client.get("/api/risk/summary").json()
        assert (body["critical_count"] + body["high_count"] +
                body["medium_count"]  + body["low_count"]) == body["total_nodes"]


class TestNodeRiskEndpoint:
    def test_returns_risk_score(self, client, seed_test_graph):
        uid = seed_test_graph["nodes"]["apex"].uid
        r   = client.get(f"/api/risk/node/{uid}")
        assert r.status_code == 200
        body = r.json()
        assert "risk_score" in body
        assert 0.0 <= body["risk_score"] <= 10.0

    def test_404_unknown_node(self, client):
        r = client.get("/api/risk/node/no-such-uid")
        assert r.status_code == 404


class TestPropagate:
    def test_returns_summary(self, client, seed_test_graph):
        r = client.post("/api/risk/propagate")
        assert r.status_code == 200
        body = r.json()
        assert "total_nodes" in body
        assert "top_risks"   in body


class TestAttackPaths:
    def test_returns_paths_for_company(self, client, seed_test_graph):
        uid = seed_test_graph["nodes"]["apex"].uid
        r   = client.get(f"/api/risk/attack-paths/{uid}")
        assert r.status_code == 200
        body = r.json()
        assert "path_count" in body
        assert "paths"      in body

    def test_404_unknown_node(self, client):
        r = client.get("/api/risk/attack-paths/ghost-uid")
        assert r.status_code == 404
