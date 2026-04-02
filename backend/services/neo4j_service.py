from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Optional

from neo4j import Session
from neo4j.exceptions import ConstraintError, Neo4jError

from models.graph import (
    ClusterInfo,
    ClusteredGraphResponse,
    EdgeCreate,
    EdgeResponse,
    EdgeType,
    GraphResponse,
    NodeCreate,
    NodeResponse,
    NodeType,
    RiskLevel,
    new_uid,
)
from models.project import ProjectCreate, ProjectListItem, ProjectResponse

# Map NodeType enum values to Neo4j label strings
_NODE_LABEL: dict[str, str] = {
    NodeType.company: "Company",
    NodeType.subsidiary: "Subsidiary",
    NodeType.domain: "Domain",
    NodeType.ip_range: "IPRange",
    NodeType.cloud: "CloudAsset",
    NodeType.vendor: "Vendor",
}

# Map EdgeType enum values to Neo4j relationship type strings
_REL_TYPE: dict[str, str] = {
    EdgeType.acquired: "ACQUIRED",
    EdgeType.owns: "OWNS",
    EdgeType.resolves_to: "RESOLVES_TO",
    EdgeType.depends_on: "DEPENDS_ON",
    EdgeType.provides_service: "PROVIDES_SERVICE",
}


def _node_label(node_type: NodeType) -> str:
    return _NODE_LABEL[node_type]


def _rel_type(edge_type: EdgeType) -> str:
    return _REL_TYPE[edge_type]


def _parse_node(record_node) -> NodeResponse:
    """Convert a neo4j Node object to a NodeResponse."""
    props = dict(record_node)
    metadata = props.get("metadata")
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except (json.JSONDecodeError, TypeError):
            metadata = None

    created_at = props.get("created_at")
    if hasattr(created_at, "to_native"):
        created_at = created_at.to_native()

    return NodeResponse(
        uid=props["uid"],
        label=props["label"],
        type=NodeType(props["type"]),
        risk=RiskLevel(props["risk"]),
        risk_score=float(props.get("risk_score", 0.0)),
        x=props.get("x"),
        y=props.get("y"),
        details=props.get("details"),
        metadata=metadata,
        created_at=created_at,
        project_id=props.get("project_id"),
    )


def _parse_edge(record_rel, source_uid: str, target_uid: str) -> EdgeResponse:
    """Convert a neo4j Relationship object to an EdgeResponse."""
    props = dict(record_rel)
    uid = props.pop("uid", str(record_rel.element_id))
    rel_type_str = record_rel.type

    # Reverse-map Neo4j rel type → EdgeType enum
    reverse_rel = {v: k for k, v in _REL_TYPE.items()}
    edge_type = EdgeType(reverse_rel[rel_type_str])

    return EdgeResponse(
        uid=uid,
        source_uid=source_uid,
        target_uid=target_uid,
        type=edge_type,
        properties=props if props else None,
    )


def _parse_project(record_node, node_count: int = 0, edge_count: int = 0) -> ProjectResponse:
    """Convert a neo4j :Project node to a ProjectResponse."""
    props = dict(record_node)

    def _to_native(v):
        return v.to_native() if hasattr(v, "to_native") else v

    return ProjectResponse(
        uid=props["uid"],
        name=props.get("name", ""),
        cik=props.get("cik") or None,
        ticker=props.get("ticker") or None,
        industry=props.get("industry") or None,
        sic_code=props.get("sic_code") or None,
        created_at=_to_native(props.get("created_at")),
        updated_at=_to_native(props.get("updated_at")),
        node_count=node_count,
        edge_count=edge_count,
    )


class Neo4jService:
    """All Cypher queries for AcquiGraph. No raw Cypher outside this class."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # Node operations
    # ------------------------------------------------------------------

    def create_node(self, data: NodeCreate) -> NodeResponse:
        """CREATE a node with the correct Neo4j label and a generated UID."""
        label = _node_label(data.type)
        uid = new_uid()
        created_at = datetime.now(timezone.utc).isoformat()
        metadata = json.dumps(data.metadata) if data.metadata else None

        # Dynamic label requires string formatting, but the value comes from
        # a controlled enum — never from user input — so this is safe.
        query = (
            f"CREATE (n:{label} {{"
            "uid: $uid, label: $label, type: $type, risk: $risk, "
            "risk_score: $risk_score, details: $details, metadata: $metadata, "
            "created_at: $created_at, project_id: $project_id, x: null, y: null"
            "}) RETURN n"
        )
        result = self._session.run(
            query,
            uid=uid,
            label=data.label,
            type=data.type.value,
            risk=data.risk.value,
            risk_score=0.0,
            details=data.details,
            metadata=metadata,
            created_at=created_at,
            project_id=data.project_id,
        )
        record = result.single()
        if record is None:
            raise Neo4jError("Node creation returned no record.")

        node = _parse_node(record["n"])

        # Wire up BELONGS_TO relationship when a project uid is provided
        if data.project_id:
            self._session.run(
                "MATCH (n {uid: $node_uid}), (p:Project {uid: $proj_uid}) "
                "MERGE (n)-[:BELONGS_TO]->(p)",
                node_uid=node.uid,
                proj_uid=data.project_id,
            )

        return node

    def get_node(self, uid: str) -> Optional[NodeResponse]:
        """MATCH a single node by uid. Returns None if not found."""
        result = self._session.run(
            "MATCH (n {uid: $uid}) RETURN n",
            uid=uid,
        )
        record = result.single()
        if record is None:
            return None
        return _parse_node(record["n"])

    def get_node_with_connections(self, uid: str) -> Optional[dict]:
        """Return node + all directly connected nodes and edges."""
        result = self._session.run(
            "MATCH (n {uid: $uid}) "
            "OPTIONAL MATCH (n)-[r]-(m) "
            "RETURN n, collect(DISTINCT r) AS rels, collect(DISTINCT m) AS neighbors",
            uid=uid,
        )
        record = result.single()
        if record is None or record["n"] is None:
            return None

        center = _parse_node(record["n"])
        neighbors: list[NodeResponse] = []
        edges: list[EdgeResponse] = []

        seen_node_uids: set[str] = {center.uid}
        seen_edge_ids: set[str] = set()

        for neighbor in record["neighbors"]:
            if neighbor is None:
                continue
            n = _parse_node(neighbor)
            if n.uid not in seen_node_uids:
                neighbors.append(n)
                seen_node_uids.add(n.uid)

        for rel in record["rels"]:
            if rel is None:
                continue
            edge_id = str(rel.element_id)
            if edge_id in seen_edge_ids:
                continue
            seen_edge_ids.add(edge_id)
            start_uid = dict(rel.nodes[0]).get("uid", "") if rel.nodes else uid
            end_uid = dict(rel.nodes[1]).get("uid", "") if rel.nodes else uid
            try:
                edges.append(_parse_edge(rel, start_uid, end_uid))
            except KeyError:
                continue

        return {
            "node": center,
            "neighbors": neighbors,
            "edges": edges,
        }

    def update_node(self, uid: str, data: NodeCreate) -> Optional[NodeResponse]:
        """SET all mutable properties on an existing node."""
        metadata = json.dumps(data.metadata) if data.metadata else None
        result = self._session.run(
            "MATCH (n {uid: $uid}) "
            "SET n.label = $label, n.type = $type, n.risk = $risk, "
            "    n.details = $details, n.metadata = $metadata "
            "RETURN n",
            uid=uid,
            label=data.label,
            type=data.type.value,
            risk=data.risk.value,
            details=data.details,
            metadata=metadata,
        )
        record = result.single()
        if record is None:
            return None
        return _parse_node(record["n"])

    def delete_node(self, uid: str) -> bool:
        """DETACH DELETE a node and all its relationships."""
        result = self._session.run(
            "MATCH (n {uid: $uid}) DETACH DELETE n RETURN count(n) AS deleted",
            uid=uid,
        )
        record = result.single()
        return record is not None and record["deleted"] > 0

    def list_nodes(
        self,
        node_type: Optional[NodeType] = None,
        risk: Optional[RiskLevel] = None,
        project_uid: Optional[str] = None,
    ) -> list[NodeResponse]:
        """Return all nodes, optionally filtered by type, risk level, and/or project."""
        params: dict = {}
        filters: list[str] = []

        if node_type is not None:
            filters.append("n.type = $type")
            params["type"] = node_type.value
        if risk is not None:
            filters.append("n.risk = $risk")
            params["risk"] = risk.value

        if project_uid is not None:
            # Scope to project via BELONGS_TO
            params["project_uid"] = project_uid
            where = ("AND " + " AND ".join(filters)) if filters else ""
            cypher = (
                f"MATCH (n)-[:BELONGS_TO]->(p:Project {{uid: $project_uid}}) "
                f"{where} RETURN n"
            )
        else:
            where = ("WHERE " + " AND ".join(filters)) if filters else ""
            cypher = f"MATCH (n) WHERE NOT n:Project {('AND ' + ' AND '.join(filters)) if filters else ''} RETURN n"

        result = self._session.run(cypher, **params)
        return [_parse_node(r["n"]) for r in result]

    # ------------------------------------------------------------------
    # Edge operations
    # ------------------------------------------------------------------

    def create_edge(self, data: EdgeCreate) -> EdgeResponse:
        """MATCH both endpoint nodes and CREATE the typed relationship."""
        rel_type = _rel_type(data.type)
        uid = new_uid()
        props = data.properties or {}
        props["uid"] = uid

        # rel type comes from a controlled enum — safe to format
        query = (
            "MATCH (a {uid: $source_uid}), (b {uid: $target_uid}) "
            f"CREATE (a)-[r:{rel_type} $props]->(b) "
            "RETURN r, a.uid AS src, b.uid AS tgt"
        )
        result = self._session.run(
            query,
            source_uid=data.source_uid,
            target_uid=data.target_uid,
            props=props,
        )
        record = result.single()
        if record is None:
            raise Neo4jError(
                f"Edge creation failed — verify that nodes {data.source_uid!r} "
                f"and {data.target_uid!r} both exist."
            )
        return _parse_edge(record["r"], record["src"], record["tgt"])

    def delete_edge(self, uid: str) -> bool:
        """DELETE a relationship by its uid property."""
        result = self._session.run(
            "MATCH ()-[r {uid: $uid}]->() DELETE r RETURN count(r) AS deleted",
            uid=uid,
        )
        record = result.single()
        return record is not None and record["deleted"] > 0

    def list_edges(self, project_uid: Optional[str] = None) -> list[EdgeResponse]:
        """Return all relationships in the graph, optionally scoped to a project."""
        if project_uid:
            result = self._session.run(
                "MATCH (a)-[:BELONGS_TO]->(p:Project {uid: $project_uid}) "
                "MATCH (b)-[:BELONGS_TO]->(p) "
                "MATCH (a)-[r]->(b) "
                "RETURN r, a.uid AS src, b.uid AS tgt",
                project_uid=project_uid,
            )
        else:
            result = self._session.run(
                "MATCH (a)-[r]->(b) "
                "WHERE NOT a:Project AND NOT b:Project "
                "RETURN r, a.uid AS src, b.uid AS tgt"
            )
        edges: list[EdgeResponse] = []
        for record in result:
            try:
                edges.append(_parse_edge(record["r"], record["src"], record["tgt"]))
            except KeyError:
                continue
        return edges

    # ------------------------------------------------------------------
    # Graph operations
    # ------------------------------------------------------------------

    def get_full_graph(self, project_uid: Optional[str] = None) -> GraphResponse:
        """Return every node and relationship, optionally scoped to a project."""
        if project_uid:
            result = self._session.run(
                "MATCH (n)-[:BELONGS_TO]->(p:Project {uid: $project_uid}) "
                "OPTIONAL MATCH (n)-[r]->(m)-[:BELONGS_TO]->(p) "
                "RETURN n, r, m",
                project_uid=project_uid,
            )
        else:
            result = self._session.run(
                "MATCH (n) WHERE NOT n:Project "
                "OPTIONAL MATCH (n)-[r]->(m) WHERE NOT m:Project "
                "RETURN n, r, m"
            )

        nodes_map: dict[str, NodeResponse] = {}
        edges_map: dict[str, EdgeResponse] = {}

        for record in result:
            node = _parse_node(record["n"])
            nodes_map[node.uid] = node

            if record["m"] is not None:
                neighbor = _parse_node(record["m"])
                nodes_map[neighbor.uid] = neighbor

            if record["r"] is not None:
                rel = record["r"]
                edge_id = str(rel.element_id)
                if edge_id not in edges_map:
                    src = dict(rel.nodes[0]).get("uid", "") if rel.nodes else ""
                    tgt = dict(rel.nodes[1]).get("uid", "") if rel.nodes else ""
                    try:
                        edges_map[edge_id] = _parse_edge(rel, src, tgt)
                    except KeyError:
                        continue

        return GraphResponse(
            nodes=list(nodes_map.values()),
            edges=list(edges_map.values()),
        )

    def clear_graph(self) -> None:
        """Delete every node and relationship — use with caution."""
        self._session.run("MATCH (n) DETACH DELETE n")

    # ------------------------------------------------------------------
    # Project operations
    # ------------------------------------------------------------------

    def create_project(self, data: ProjectCreate) -> ProjectResponse:
        """
        Create a dedicated :Project node.

        A :Project is not a graph asset node — it's a workspace container.
        Regular nodes gain membership via (n)-[:BELONGS_TO]->(p:Project).
        """
        uid = new_uid()
        now = datetime.now(timezone.utc).isoformat()
        result = self._session.run(
            "CREATE (p:Project {"
            "uid: $uid, name: $name, cik: $cik, ticker: $ticker, "
            "industry: $industry, sic_code: $sic_code, "
            "created_at: $now, updated_at: $now"
            "}) RETURN p",
            uid=uid,
            name=data.name,
            cik=data.cik or "",
            ticker=data.ticker or "",
            industry=data.industry or "",
            sic_code=data.sic_code or "",
            now=now,
        )
        record = result.single()
        if record is None:
            raise Neo4jError("Project creation returned no record.")
        return _parse_project(record["p"])

    def get_project(self, uid: str) -> Optional[ProjectResponse]:
        """Return a project with its current node/edge counts."""
        result = self._session.run(
            "MATCH (p:Project {uid: $uid}) "
            "OPTIONAL MATCH (n)-[:BELONGS_TO]->(p) "
            "WITH p, collect(n) AS members "
            "OPTIONAL MATCH (a)-[r]->(b) "
            "WHERE a IN members AND b IN members "
            "RETURN p, size(members) AS node_count, count(DISTINCT r) AS edge_count",
            uid=uid,
        )
        record = result.single()
        if record is None or record["p"] is None:
            return None
        return _parse_project(record["p"], record["node_count"], record["edge_count"])

    def list_projects(self) -> list[ProjectResponse]:
        """Return all projects with node and edge counts, newest first."""
        result = self._session.run(
            "MATCH (p:Project) "
            "OPTIONAL MATCH (n)-[:BELONGS_TO]->(p) "
            "WITH p, collect(n) AS members "
            "OPTIONAL MATCH (a)-[r]->(b) "
            "WHERE a IN members AND b IN members "
            "RETURN p, size(members) AS node_count, count(DISTINCT r) AS edge_count "
            "ORDER BY p.created_at DESC"
        )
        return [
            _parse_project(r["p"], r["node_count"], r["edge_count"])
            for r in result
        ]

    def upsert_project_by_cik(self, data: ProjectCreate) -> ProjectResponse:
        """
        Return an existing :Project matching the CIK, or create a new one.
        Used by the EDGAR import pipeline to avoid duplicate project nodes.
        """
        if data.cik:
            result = self._session.run(
                "MATCH (p:Project {cik: $cik}) RETURN p LIMIT 1",
                cik=data.cik,
            )
            record = result.single()
            if record:
                existing = _parse_project(record["p"])
                proj = self.get_project(existing.uid)
                return proj or existing

        return self.create_project(data)

    def delete_project(self, uid: str) -> bool:
        """
        DETACH DELETE every node that BELONGS_TO the project, then delete
        the :Project node itself.  Returns True if the project existed.
        """
        # First delete member nodes (DETACH removes their relationships too)
        self._session.run(
            "MATCH (n)-[:BELONGS_TO]->(p:Project {uid: $uid}) DETACH DELETE n",
            uid=uid,
        )
        # Then delete the project node
        result = self._session.run(
            "MATCH (p:Project {uid: $uid}) "
            "DELETE p "
            "RETURN count(p) AS deleted",
            uid=uid,
        )
        record = result.single()
        return record is not None and record["deleted"] > 0

    def update_project_metadata(
        self,
        uid: str,
        name: Optional[str] = None,
        cik: Optional[str] = None,
        ticker: Optional[str] = None,
        industry: Optional[str] = None,
        sic_code: Optional[str] = None,
    ) -> Optional[ProjectResponse]:
        """
        Patch mutable fields on an existing :Project node.

        Only non-None keyword arguments are written; omitted fields are left
        unchanged.  Always updates the ``updated_at`` timestamp.
        """
        now = datetime.now(timezone.utc).isoformat()
        sets: list[str] = ["p.updated_at = $now"]
        params: dict = {"uid": uid, "now": now}

        if name is not None:
            sets.append("p.name = $name")
            params["name"] = name
        if cik is not None:
            sets.append("p.cik = $cik")
            params["cik"] = cik
        if ticker is not None:
            sets.append("p.ticker = $ticker")
            params["ticker"] = ticker
        if industry is not None:
            sets.append("p.industry = $industry")
            params["industry"] = industry
        if sic_code is not None:
            sets.append("p.sic_code = $sic_code")
            params["sic_code"] = sic_code

        result = self._session.run(
            f"MATCH (p:Project {{uid: $uid}}) SET {', '.join(sets)} RETURN p",
            **params,
        )
        record = result.single()
        if record is None:
            return None
        return _parse_project(record["p"])

    def find_company_by_cik(
        self, cik: str, project_uid: str
    ) -> Optional[NodeResponse]:
        """
        Return the first :Company node in *project_uid* whose metadata JSON
        contains the given CIK string, or None if no such node exists.

        Used by the EDGAR import pipeline to avoid creating duplicate company
        nodes when the same CIK is imported more than once into a project.
        """
        result = self._session.run(
            "MATCH (n:Company)-[:BELONGS_TO]->(p:Project {uid: $proj_uid}) "
            "WHERE n.metadata CONTAINS $cik "
            "RETURN n LIMIT 1",
            proj_uid=project_uid,
            cik=cik,
        )
        record = result.single()
        if record is None:
            return None
        return _parse_node(record["n"])

    def link_node_to_project(self, node_uid: str, project_uid: str) -> None:
        """Create a BELONGS_TO edge from an existing node to a :Project."""
        self._session.run(
            "MATCH (n {uid: $node_uid}), (p:Project {uid: $proj_uid}) "
            "MERGE (n)-[:BELONGS_TO]->(p)",
            node_uid=node_uid,
            proj_uid=project_uid,
        )

    def get_clustered_graph(
        self,
        project_uid: str,
        cluster_threshold: int = 30,
        group_by: str = "jurisdiction",
    ) -> ClusteredGraphResponse:
        """
        Return a clustered graph view for large projects.

        When the total node count is below *cluster_threshold* the result is
        identical to the full graph (is_clustered=False).  Above the threshold
        nodes are grouped according to *group_by*:

        - ``jurisdiction`` (default) — :Subsidiary nodes grouped by
          metadata.jurisdiction; ≥ 3 per group → cluster, < 3 → "Other".
        - ``risk``         — :Subsidiary nodes grouped by risk level bucket.
        - ``type``         — all non-:Company nodes grouped by node type.

        In all strategies, critical/high-risk nodes are kept individually
        visible (not clustered).  Edges are rewritten so targets that have
        been clustered point at the cluster id instead, with deduplication.
        """
        from collections import defaultdict

        nodes = self.list_nodes(project_uid=project_uid)
        edges = self.list_edges(project_uid=project_uid)

        if len(nodes) < cluster_threshold:
            return ClusteredGraphResponse(
                clusters=[],
                unclustered_nodes=nodes,
                edges=edges,
                is_clustered=False,
            )

        # ------------------------------------------------------------------
        # Split nodes into clusterable / always-visible
        # ------------------------------------------------------------------
        clusterable: list[NodeResponse] = []
        unclustered_nodes: list[NodeResponse] = []

        if group_by == "type":
            # Extend clustering to all non-Company node types
            for node in nodes:
                if (
                    node.type != NodeType.company
                    and node.risk not in (RiskLevel.critical, RiskLevel.high)
                ):
                    clusterable.append(node)
                else:
                    unclustered_nodes.append(node)
        else:
            # jurisdiction / risk: only cluster non-critical/high subsidiaries
            for node in nodes:
                if (
                    node.type == NodeType.subsidiary
                    and node.risk not in (RiskLevel.critical, RiskLevel.high)
                ):
                    clusterable.append(node)
                else:
                    unclustered_nodes.append(node)

        # ------------------------------------------------------------------
        # Build group key per node
        # ------------------------------------------------------------------
        _TYPE_LABELS: dict[str, str] = {
            "subsidiary":  "Subsidiaries",
            "domain":      "Domains",
            "ip_range":    "IP Ranges",
            "cloud_asset": "Cloud Assets",
            "vendor":      "Vendors",
        }
        _RISK_LABELS: dict[str, str] = {
            "critical": "Critical Risk",
            "high":     "High Risk",
            "medium":   "Medium Risk",
            "low":      "Low Risk",
        }

        def _group_key(node: NodeResponse) -> str:
            if group_by == "jurisdiction":
                return (
                    (node.metadata or {}).get("jurisdiction") or "Unknown"
                ).strip() or "Unknown"
            if group_by == "risk":
                return node.risk.value
            return node.type.value  # "type" strategy

        def _cluster_label(key: str) -> str:
            if group_by == "jurisdiction":
                return f"{key} Subsidiaries"
            if group_by == "risk":
                return _RISK_LABELS.get(key, f"{key.capitalize()} Risk") + " Nodes"
            return _TYPE_LABELS.get(key, key.replace("_", " ").title())

        def _cluster_id(key: str) -> str:
            safe = re.sub(r"[^A-Za-z0-9]+", "_", key).strip("_")
            return f"cluster_{group_by}_{safe}"

        # Minimum group size to form a dedicated cluster (jurisdiction needs 3;
        # risk/type are already meaningful at 2)
        min_size = 3 if group_by == "jurisdiction" else 2

        by_group: dict[str, list[NodeResponse]] = defaultdict(list)
        for node in clusterable:
            by_group[_group_key(node)].append(node)

        # ------------------------------------------------------------------
        # Build ClusterInfo objects
        # ------------------------------------------------------------------
        clusters: list[ClusterInfo] = []
        clustered_uid_to_cluster: dict[str, str] = {}
        other_nodes: list[NodeResponse] = []

        for key, group_nodes in by_group.items():
            if len(group_nodes) >= min_size:
                cluster_id = _cluster_id(key)
                risk_summary: dict[str, int] = {
                    "critical": 0, "high": 0, "medium": 0, "low": 0
                }
                child_uids: list[str] = []
                for n in group_nodes:
                    risk_summary[n.risk.value] += 1
                    child_uids.append(n.uid)
                    clustered_uid_to_cluster[n.uid] = cluster_id
                clusters.append(
                    ClusterInfo(
                        id=cluster_id,
                        label=_cluster_label(key),
                        jurisdiction=key,   # repurposed: stores the group key
                        count=len(group_nodes),
                        risk_summary=risk_summary,
                        child_uids=child_uids,
                    )
                )
            else:
                other_nodes.extend(group_nodes)

        if other_nodes:
            risk_summary = {"critical": 0, "high": 0, "medium": 0, "low": 0}
            child_uids = []
            for n in other_nodes:
                risk_summary[n.risk.value] += 1
                child_uids.append(n.uid)
                clustered_uid_to_cluster[n.uid] = "cluster_other"
            clusters.append(
                ClusterInfo(
                    id="cluster_other",
                    label="Other Nodes",
                    jurisdiction="Other",
                    count=len(other_nodes),
                    risk_summary=risk_summary,
                    child_uids=child_uids,
                )
            )

        # ------------------------------------------------------------------
        # Rewrite edges
        # ------------------------------------------------------------------
        output_edges: list[EdgeResponse] = []
        seen_cluster_edges: set[tuple[str, str, str]] = set()

        for edge in edges:
            src_cluster = clustered_uid_to_cluster.get(edge.source_uid)
            tgt_cluster = clustered_uid_to_cluster.get(edge.target_uid)

            if src_cluster is None and tgt_cluster is None:
                output_edges.append(edge)
            elif src_cluster is None and tgt_cluster is not None:
                dedup_key = (edge.source_uid, tgt_cluster, edge.type.value)
                if dedup_key not in seen_cluster_edges:
                    seen_cluster_edges.add(dedup_key)
                    output_edges.append(
                        EdgeResponse(
                            uid=new_uid(),
                            source_uid=edge.source_uid,
                            target_uid=tgt_cluster,
                            type=edge.type,
                            properties={"clustered": True},
                        )
                    )
            # clustered → anything: omit (intra-cluster or reverse edges)

        return ClusteredGraphResponse(
            clusters=clusters,
            unclustered_nodes=unclustered_nodes,
            edges=output_edges,
            is_clustered=True,
        )

    def get_neighbors(self, uid: str, depth: int = 1) -> GraphResponse:
        """Return the subgraph reachable within `depth` hops from uid."""
        depth = max(1, min(depth, 5))  # guard against runaway traversals
        result = self._session.run(
            f"MATCH (start {{uid: $uid}}) "
            f"OPTIONAL MATCH path = (start)-[*1..{depth}]-(neighbor) "
            "UNWIND nodes(path) AS n "
            "WITH collect(DISTINCT n) AS all_nodes "
            "UNWIND all_nodes AS n "
            "OPTIONAL MATCH (n)-[r]->(m) WHERE m IN all_nodes "
            "RETURN n, collect(DISTINCT r) AS rels, collect(DISTINCT m) AS targets",
            uid=uid,
        )

        nodes_map: dict[str, NodeResponse] = {}
        edges_map: dict[str, EdgeResponse] = {}

        for record in result:
            if record["n"] is None:
                continue
            node = _parse_node(record["n"])
            nodes_map[node.uid] = node

            for rel, target in zip(record["rels"], record["targets"]):
                if rel is None or target is None:
                    continue
                edge_id = str(rel.element_id)
                if edge_id not in edges_map:
                    tgt = _parse_node(target)
                    nodes_map[tgt.uid] = tgt
                    src_uid = dict(rel.nodes[0]).get("uid", "") if rel.nodes else ""
                    tgt_uid = dict(rel.nodes[1]).get("uid", "") if rel.nodes else ""
                    try:
                        edges_map[edge_id] = _parse_edge(rel, src_uid, tgt_uid)
                    except KeyError:
                        continue

        return GraphResponse(
            nodes=list(nodes_map.values()),
            edges=list(edges_map.values()),
        )
