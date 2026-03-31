"""Tests for Pydantic models — validation, rejection of bad input, score clamping."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from models.graph import (
    EdgeCreate, EdgeResponse, EdgeType,
    GraphResponse,
    NodeCreate, NodeResponse, NodeType, RiskLevel,
    new_uid,
)
from models.risk import RiskScore, RiskSummary


# ---------------------------------------------------------------------------
# NodeCreate
# ---------------------------------------------------------------------------

class TestNodeCreate:
    def test_valid_minimal(self):
        n = NodeCreate(label="Apex Corp", type=NodeType.company, risk=RiskLevel.low)
        assert n.label == "Apex Corp"
        assert n.type  == NodeType.company
        assert n.risk  == RiskLevel.low
        assert n.details  is None
        assert n.metadata is None

    def test_valid_with_all_fields(self):
        n = NodeCreate(
            label="CloudNova",
            type=NodeType.subsidiary,
            risk=RiskLevel.high,
            details="A cloud startup",
            metadata={"founded": 2019},
        )
        assert n.metadata == {"founded": 2019}

    def test_rejects_empty_label(self):
        with pytest.raises(ValidationError):
            NodeCreate(label="", type=NodeType.company, risk=RiskLevel.low)

    def test_rejects_missing_label(self):
        with pytest.raises(ValidationError):
            NodeCreate(type=NodeType.company, risk=RiskLevel.low)

    def test_rejects_invalid_type(self):
        with pytest.raises(ValidationError):
            NodeCreate(label="X", type="not_a_type", risk=RiskLevel.low)

    def test_rejects_invalid_risk(self):
        with pytest.raises(ValidationError):
            NodeCreate(label="X", type=NodeType.company, risk="extreme")

    @pytest.mark.parametrize("node_type", list(NodeType))
    def test_all_node_types_accepted(self, node_type):
        n = NodeCreate(label="T", type=node_type, risk=RiskLevel.low)
        assert n.type == node_type

    @pytest.mark.parametrize("risk", list(RiskLevel))
    def test_all_risk_levels_accepted(self, risk):
        n = NodeCreate(label="T", type=NodeType.company, risk=risk)
        assert n.risk == risk


# ---------------------------------------------------------------------------
# NodeResponse
# ---------------------------------------------------------------------------

class TestNodeResponse:
    BASE = dict(
        uid="abc-123", label="Test", type=NodeType.domain,
        risk=RiskLevel.medium, risk_score=5.0,
    )

    def test_valid(self):
        n = NodeResponse(**self.BASE)
        assert n.uid == "abc-123"
        assert n.risk_score == 5.0

    def test_score_clamped_high(self):
        n = NodeResponse(**{**self.BASE, "risk_score": 11.5})
        assert n.risk_score == 10.0

    def test_score_clamped_low(self):
        n = NodeResponse(**{**self.BASE, "risk_score": -3.0})
        assert n.risk_score == 0.0

    def test_score_rounded(self):
        n = NodeResponse(**{**self.BASE, "risk_score": 7.123456})
        assert n.risk_score == 7.12

    def test_rejects_missing_uid(self):
        with pytest.raises(ValidationError):
            NodeResponse(**{k: v for k, v in self.BASE.items() if k != "uid"})

    def test_optional_fields_default_none(self):
        n = NodeResponse(**self.BASE)
        assert n.x is None
        assert n.y is None
        assert n.details is None
        assert n.metadata is None
        assert n.created_at is None


# ---------------------------------------------------------------------------
# EdgeCreate
# ---------------------------------------------------------------------------

class TestEdgeCreate:
    def test_valid(self):
        e = EdgeCreate(
            source_uid="uid-1", target_uid="uid-2",
            type=EdgeType.acquired,
        )
        assert e.type == EdgeType.acquired
        assert e.properties is None

    def test_valid_with_properties(self):
        e = EdgeCreate(
            source_uid="uid-1", target_uid="uid-2",
            type=EdgeType.acquired,
            properties={"date": "2023-06-15", "deal_value": 45_000_000},
        )
        assert e.properties["deal_value"] == 45_000_000

    def test_rejects_empty_source(self):
        with pytest.raises(ValidationError):
            EdgeCreate(source_uid="", target_uid="uid-2", type=EdgeType.owns)

    def test_rejects_invalid_edge_type(self):
        with pytest.raises(ValidationError):
            EdgeCreate(source_uid="a", target_uid="b", type="buys")

    @pytest.mark.parametrize("edge_type", list(EdgeType))
    def test_all_edge_types_accepted(self, edge_type):
        e = EdgeCreate(source_uid="a", target_uid="b", type=edge_type)
        assert e.type == edge_type


# ---------------------------------------------------------------------------
# GraphResponse
# ---------------------------------------------------------------------------

class TestGraphResponse:
    def test_empty_graph(self):
        g = GraphResponse(nodes=[], edges=[])
        assert g.nodes == []
        assert g.edges == []

    def test_valid_graph(self):
        node = NodeResponse(
            uid="n1", label="N", type=NodeType.company,
            risk=RiskLevel.low, risk_score=1.0,
        )
        edge = EdgeResponse(
            uid="e1", source_uid="n1", target_uid="n2",
            type=EdgeType.owns,
        )
        g = GraphResponse(nodes=[node], edges=[edge])
        assert len(g.nodes) == 1
        assert len(g.edges) == 1


# ---------------------------------------------------------------------------
# RiskScore
# ---------------------------------------------------------------------------

class TestRiskScore:
    def test_valid(self):
        r = RiskScore(uid="x", label="Y", risk_level=RiskLevel.high, risk_score=7.5)
        assert r.risk_score == 7.5

    def test_score_clamped(self):
        r = RiskScore(uid="x", label="Y", risk_level=RiskLevel.high, risk_score=12.0)
        assert r.risk_score == 10.0

    def test_factors_default_empty(self):
        r = RiskScore(uid="x", label="Y", risk_level=RiskLevel.low, risk_score=2.0)
        assert r.factors == {}

    def test_clamps_negative_score_to_zero(self):
        # mode='before' validator clamps before the ge=0.0 constraint runs
        r = RiskScore(uid="x", label="Y", risk_level=RiskLevel.low, risk_score=-1.0)
        assert r.risk_score == 0.0


# ---------------------------------------------------------------------------
# RiskSummary
# ---------------------------------------------------------------------------

class TestRiskSummary:
    def test_valid(self):
        s = RiskSummary(
            total_nodes=10, critical_count=2, high_count=3,
            medium_count=4, low_count=1, top_risks=[],
        )
        assert s.total_nodes == 10

    def test_rejects_negative_counts(self):
        with pytest.raises(ValidationError):
            RiskSummary(
                total_nodes=-1, critical_count=0, high_count=0,
                medium_count=0, low_count=0,
            )


# ---------------------------------------------------------------------------
# new_uid helper
# ---------------------------------------------------------------------------

def test_new_uid_is_unique():
    uids = {new_uid() for _ in range(100)}
    assert len(uids) == 100


def test_new_uid_is_string():
    assert isinstance(new_uid(), str)
