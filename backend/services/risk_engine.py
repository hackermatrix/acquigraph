from __future__ import annotations

import random
from typing import Optional

from neo4j import Session
from neo4j.exceptions import Neo4jError

from models.graph import NodeType, RiskLevel
from models.risk import RiskScore, RiskSummary

# ---------------------------------------------------------------------------
# Scoring tables
# ---------------------------------------------------------------------------

# Exposure score by node type — how reachable/visible the asset is externally
_EXPOSURE: dict[str, float] = {
    NodeType.domain: 9.0,       # directly internet-facing
    NodeType.ip_range: 8.5,     # network-level exposure
    NodeType.cloud: 7.5,        # cloud misconfigs are common attack vectors
    NodeType.vendor: 6.0,       # third-party supply chain risk
    NodeType.subsidiary: 4.0,   # inherits risk from its assets
    NodeType.company: 3.0,      # parent — exposure via children
}

# Vulnerability score by declared risk level
_VULNERABILITY: dict[str, float] = {
    RiskLevel.critical: 10.0,
    RiskLevel.high: 7.5,
    RiskLevel.medium: 5.0,
    RiskLevel.low: 2.0,
}

# Risk level thresholds for the risk_score float → enum mapping
def _score_to_level(score: float) -> RiskLevel:
    if score >= 8.0:
        return RiskLevel.critical
    if score >= 6.0:
        return RiskLevel.high
    if score >= 3.5:
        return RiskLevel.medium
    return RiskLevel.low


class RiskEngine:
    """
    Risk calculation and propagation for AcquiGraph.

    All graph traversals use Cypher — Python is only used for the arithmetic
    that Cypher cannot express cleanly (weighted formula, seeded randomness).
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # 1. Per-node risk calculation
    # ------------------------------------------------------------------

    def calculate_node_risk(self, uid: str) -> Optional[RiskScore]:
        """
        Calculate and persist risk_score for a single node.

        Formula:
            score = (exposure * 0.3) + (vulnerability * 0.3)
                  + (compliance_gap * 0.2) + (vendor_dependency * 0.2)
        """
        result = self._session.run(
            "MATCH (n {uid: $uid}) "
            "OPTIONAL MATCH (n)-[:DEPENDS_ON]->(v) "
            "RETURN n.uid AS uid, n.label AS label, "
            "       n.type AS type, n.risk AS risk, "
            "       count(v) AS vendor_count",
            uid=uid,
        )
        record = result.single()
        if record is None:
            return None

        node_type = record["type"]
        risk_level = record["risk"]
        vendor_count = record["vendor_count"] or 0

        exposure = _EXPOSURE.get(node_type, 5.0)
        vulnerability = _VULNERABILITY.get(risk_level, 5.0)

        # Compliance gap: seeded by uid so it's deterministic per node
        # (Phase 3 will replace with real compliance framework data)
        rng = random.Random(record["uid"])
        compliance_gap = round(rng.uniform(1.0, 9.0), 2)

        # Vendor dependency: each DEPENDS_ON adds 1.5 to a max of 10
        vendor_dependency = min(vendor_count * 1.5, 10.0)

        raw_score = (
            exposure * 0.3
            + vulnerability * 0.3
            + compliance_gap * 0.2
            + vendor_dependency * 0.2
        )
        score = round(min(raw_score, 10.0), 2)
        level = _score_to_level(score)

        # Persist the computed score back to the node
        self._session.run(
            "MATCH (n {uid: $uid}) SET n.risk_score = $score, n.risk = $risk",
            uid=uid,
            score=score,
            risk=level.value,
        )

        factors = {
            "exposure": exposure,
            "vulnerability": vulnerability,
            "compliance_gap": compliance_gap,
            "vendor_dependency": vendor_dependency,
        }

        return RiskScore(
            uid=record["uid"],
            label=record["label"],
            risk_level=level,
            risk_score=score,
            factors=factors,
        )

    # ------------------------------------------------------------------
    # 2. Upward risk propagation
    # ------------------------------------------------------------------

    def propagate_risk(self, project_uid: Optional[str] = None) -> None:
        """
        Walk the graph bottom-up and recalculate every node's risk_score.

        Strategy:
          1. Compute raw scores for all leaf nodes (no outgoing OWNS edges).
          2. Cypher aggregates child scores per parent.
          3. parent_score = max(own_score, avg_children * 1.2), capped at 10.
          4. If any child is critical, parent is forced to at least 'high'.
          5. Repeat until no parent nodes remain (handles multi-level chains).

        When project_uid is given, only nodes BELONGS_TO that project are scored.
        """
        # Step 1 — score every node individually first
        if project_uid:
            all_uids = self._session.run(
                "MATCH (n)-[:BELONGS_TO]->(p:Project {uid: $uid}) RETURN n.uid AS uid",
                uid=project_uid,
            )
        else:
            all_uids = self._session.run(
                "MATCH (n) WHERE NOT n:Project AND n.uid IS NOT NULL RETURN n.uid AS uid"
            )
        for record in all_uids:
            try:
                self.calculate_node_risk(record["uid"])
            except (Neo4jError, TypeError):
                continue

        # Step 2 — propagate upward through OWNS chains (up to 5 levels deep)
        # For each node that owns children, blend its score with children's.
        self._session.run("""
            MATCH (parent)-[:OWNS|ACQUIRED*1..5]->(child)
            WITH parent,
                 avg(child.risk_score)  AS avg_child,
                 max(child.risk_score)  AS max_child,
                 collect(child.risk)    AS child_risks
            WITH parent, avg_child, max_child, child_risks,
                 CASE
                   WHEN parent.risk_score IS NULL THEN 0.0
                   ELSE parent.risk_score
                 END AS own_score
            WITH parent,
                 CASE
                   WHEN avg_child * 1.2 > own_score THEN avg_child * 1.2
                   ELSE own_score
                 END AS blended,
                 max_child,
                 child_risks
            WITH parent,
                 CASE WHEN blended > 10.0 THEN 10.0 ELSE blended END AS final_score,
                 child_risks
            SET parent.risk_score = round(final_score * 100) / 100.0,
                parent.risk = CASE
                  WHEN 'critical' IN child_risks AND final_score < 6.0
                    THEN 'high'
                  WHEN final_score >= 8.0 THEN 'critical'
                  WHEN final_score >= 6.0 THEN 'high'
                  WHEN final_score >= 3.5 THEN 'medium'
                  ELSE 'low'
                END
        """)

    # ------------------------------------------------------------------
    # 3. Risk summary
    # ------------------------------------------------------------------

    def get_risk_summary(self, project_uid: Optional[str] = None) -> RiskSummary:
        """Return aggregate risk counts and the top-5 highest-risk nodes."""
        if project_uid:
            match_clause = (
                "MATCH (n)-[:BELONGS_TO]->(p:Project {uid: $uid}) "
                "WHERE n.uid IS NOT NULL"
            )
            params: dict = {"uid": project_uid}
        else:
            match_clause = "MATCH (n) WHERE n.uid IS NOT NULL AND NOT n:Project"
            params = {}

        counts_result = self._session.run(
            f"{match_clause} "
            "RETURN "
            "count(n)                                        AS total, "
            "count(CASE WHEN n.risk = 'critical' THEN 1 END) AS critical, "
            "count(CASE WHEN n.risk = 'high'     THEN 1 END) AS high, "
            "count(CASE WHEN n.risk = 'medium'   THEN 1 END) AS medium, "
            "count(CASE WHEN n.risk = 'low'      THEN 1 END) AS low",
            **params,
        )
        counts = counts_result.single()

        top_result = self._session.run(
            f"{match_clause} AND n.risk_score IS NOT NULL "
            "RETURN n.uid AS uid, n.label AS label, "
            "       n.risk AS risk, n.risk_score AS score "
            "ORDER BY n.risk_score DESC "
            "LIMIT 5",
            **params,
        )

        top_risks: list[RiskScore] = []
        for r in top_result:
            top_risks.append(
                RiskScore(
                    uid=r["uid"],
                    label=r["label"],
                    risk_level=RiskLevel(r["risk"]),
                    risk_score=float(r["score"]),
                    factors={},
                )
            )

        return RiskSummary(
            total_nodes=counts["total"],
            critical_count=counts["critical"],
            high_count=counts["high"],
            medium_count=counts["medium"],
            low_count=counts["low"],
            top_risks=top_risks,
        )

    # ------------------------------------------------------------------
    # 4. Attack paths
    # ------------------------------------------------------------------

    def get_attack_paths(self, uid: str) -> list[list[dict]]:
        """
        Find all paths from a Company/Subsidiary node down to critical or
        high-risk assets.  Returns each path as an ordered list of node dicts
        — the full acquisition → asset chain an attacker would traverse.
        """
        result = self._session.run(
            """
            MATCH path = (start {uid: $uid})-[:ACQUIRED|OWNS|DEPENDS_ON*1..6]->(asset)
            WHERE asset.risk IN ['critical', 'high']
            WITH path, asset
            ORDER BY asset.risk_score DESC
            LIMIT 20
            RETURN [n IN nodes(path) | {
                uid:        n.uid,
                label:      n.label,
                type:       n.type,
                risk:       n.risk,
                risk_score: n.risk_score
            }] AS path_nodes
            """,
            uid=uid,
        )

        paths: list[list[dict]] = []
        for record in result:
            path_nodes = record["path_nodes"]
            if path_nodes:
                paths.append(path_nodes)

        return paths
