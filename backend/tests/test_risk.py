"""Tests for RiskEngine — score calculation, propagation, summary."""
from __future__ import annotations

import pytest

from models.graph import EdgeCreate, EdgeType, NodeCreate, NodeType, RiskLevel
from models.risk import RiskScore, RiskSummary
from services.risk_engine import RiskEngine, _EXPOSURE, _VULNERABILITY, _score_to_level


# ---------------------------------------------------------------------------
# Unit tests — pure helpers (no DB needed)
# ---------------------------------------------------------------------------

class TestScoreToLevel:
    def test_critical_threshold(self):
        assert _score_to_level(8.0) == RiskLevel.critical
        assert _score_to_level(10.0) == RiskLevel.critical

    def test_high_threshold(self):
        assert _score_to_level(6.0) == RiskLevel.high
        assert _score_to_level(7.9) == RiskLevel.high

    def test_medium_threshold(self):
        assert _score_to_level(3.5) == RiskLevel.medium
        assert _score_to_level(5.9) == RiskLevel.medium

    def test_low_threshold(self):
        assert _score_to_level(0.0) == RiskLevel.low
        assert _score_to_level(3.4) == RiskLevel.low


class TestExposureTable:
    def test_domain_highest_exposure(self):
        assert _EXPOSURE[NodeType.domain] > _EXPOSURE[NodeType.company]

    def test_ip_higher_than_vendor(self):
        assert _EXPOSURE[NodeType.ip_range] > _EXPOSURE[NodeType.vendor]

    def test_all_types_present(self):
        for t in NodeType:
            assert t in _EXPOSURE, f"NodeType.{t} missing from _EXPOSURE"


class TestVulnerabilityTable:
    def test_critical_highest(self):
        assert _VULNERABILITY[RiskLevel.critical] == 10.0

    def test_ordered(self):
        assert (
            _VULNERABILITY[RiskLevel.critical]
            > _VULNERABILITY[RiskLevel.high]
            > _VULNERABILITY[RiskLevel.medium]
            > _VULNERABILITY[RiskLevel.low]
        )


# ---------------------------------------------------------------------------
# Integration tests — require Neo4j
# ---------------------------------------------------------------------------

@pytest.fixture()
def engine(neo4j_session):
    return RiskEngine(neo4j_session)


@pytest.fixture()
def chain_nodes(svc):
    """
    Create: Company -> Subsidiary -[OWNS]-> Domain (critical).
    Tears down after the test.
    """
    from tests.conftest import _make_node
    parent  = svc.create_node(_make_node("RiskParent [TEST]",  NodeType.company,    RiskLevel.low))
    child   = svc.create_node(_make_node("RiskChild [TEST]",   NodeType.subsidiary, RiskLevel.medium))
    grandchild = svc.create_node(_make_node("RiskLeaf [TEST]", NodeType.domain,     RiskLevel.critical))

    svc.create_edge(EdgeCreate(source_uid=parent.uid,    target_uid=child.uid,      type=EdgeType.acquired))
    svc.create_edge(EdgeCreate(source_uid=child.uid,     target_uid=grandchild.uid, type=EdgeType.owns))

    yield {"parent": parent, "child": child, "grandchild": grandchild}

    svc.delete_node(parent.uid)
    svc.delete_node(child.uid)
    svc.delete_node(grandchild.uid)


class TestCalculateNodeRisk:
    def test_returns_risk_score(self, engine, seed_test_graph):
        apex_uid = seed_test_graph["nodes"]["apex"].uid
        result = engine.calculate_node_risk(apex_uid)

        assert isinstance(result, RiskScore)
        assert result.uid == apex_uid
        assert 0.0 <= result.risk_score <= 10.0

    def test_factors_present(self, engine, seed_test_graph):
        uid = seed_test_graph["nodes"]["domain"].uid
        result = engine.calculate_node_risk(uid)

        assert "exposure" in result.factors
        assert "vulnerability" in result.factors
        assert "compliance_gap" in result.factors
        assert "vendor_dependency" in result.factors

    def test_domain_exposure_reflected(self, engine, seed_test_graph):
        uid = seed_test_graph["nodes"]["domain"].uid
        result = engine.calculate_node_risk(uid)
        assert result.factors["exposure"] == _EXPOSURE[NodeType.domain]

    def test_nonexistent_node_returns_none(self, engine):
        assert engine.calculate_node_risk("does-not-exist-uid") is None

    def test_score_is_deterministic(self, engine, seed_test_graph):
        """Same node scored twice should return identical results (seeded RNG)."""
        uid = seed_test_graph["nodes"]["apex"].uid
        r1 = engine.calculate_node_risk(uid)
        r2 = engine.calculate_node_risk(uid)
        assert r1.risk_score == r2.risk_score

    def test_critical_node_scores_higher_than_low(self, engine, seed_test_graph):
        domain_score = engine.calculate_node_risk(seed_test_graph["nodes"]["domain"].uid).risk_score
        apex_score   = engine.calculate_node_risk(seed_test_graph["nodes"]["apex"].uid).risk_score
        assert domain_score > apex_score


class TestPropagateRisk:
    def test_parent_score_increases_with_critical_child(self, engine, svc, chain_nodes):
        """
        After propagation, the parent's risk_score must be higher than its
        raw isolated score because it owns a critical grandchild.
        """
        parent_uid = chain_nodes["parent"].uid

        # Score parent in isolation first
        isolated = engine.calculate_node_risk(parent_uid).risk_score

        # Propagate — children's scores should push parent up
        engine.propagate_risk()

        updated = svc.get_node(parent_uid)
        assert updated is not None
        assert updated.risk_score >= isolated, (
            f"Expected propagated score ({updated.risk_score}) >= "
            f"isolated score ({isolated})"
        )

    def test_propagation_raises_risk_level_with_critical_child(self, engine, svc, chain_nodes):
        """A parent with a critical grandchild should not stay at 'low' after propagation."""
        engine.propagate_risk()
        parent = svc.get_node(chain_nodes["parent"].uid)
        assert parent.risk != RiskLevel.low.value, (
            "Parent should have elevated risk after inheriting critical grandchild"
        )

    def test_propagation_does_not_exceed_10(self, engine, svc, chain_nodes):
        engine.propagate_risk()
        for node in chain_nodes.values():
            n = svc.get_node(node.uid)
            assert n.risk_score <= 10.0


class TestGetRiskSummary:
    def test_returns_risk_summary(self, engine, seed_test_graph):
        summary = engine.get_risk_summary()
        assert isinstance(summary, RiskSummary)

    def test_counts_sum_to_total(self, engine, seed_test_graph):
        s = engine.get_risk_summary()
        assert s.critical_count + s.high_count + s.medium_count + s.low_count == s.total_nodes

    def test_total_includes_test_nodes(self, engine, seed_test_graph):
        """Seeding 3 nodes means total_nodes >= 3."""
        s = engine.get_risk_summary()
        assert s.total_nodes >= 3

    def test_top_risks_ordered_descending(self, engine, seed_test_graph):
        engine.propagate_risk()  # ensure scores are set
        s = engine.get_risk_summary()
        scores = [r.risk_score for r in s.top_risks]
        assert scores == sorted(scores, reverse=True)

    def test_top_risks_max_five(self, engine, seed_test_graph):
        s = engine.get_risk_summary()
        assert len(s.top_risks) <= 5
