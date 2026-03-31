from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

from neo4j import Session
from neo4j.exceptions import ConstraintError, Neo4jError

from models.graph import (
    EdgeCreate,
    EdgeResponse,
    EdgeType,
    GraphResponse,
    NodeCreate,
    NodeResponse,
    NodeType,
    ProjectCreate,
    ProjectResponse,
    RiskLevel,
    new_uid,
)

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
        return _parse_node(record["n"])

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
        project_id: Optional[str] = None,
    ) -> list[NodeResponse]:
        """Return all nodes, optionally filtered by type, risk level, and/or project."""
        filters: list[str] = []
        params: dict = {}

        if node_type is not None:
            filters.append("n.type = $type")
            params["type"] = node_type.value
        if risk is not None:
            filters.append("n.risk = $risk")
            params["risk"] = risk.value
        if project_id is not None:
            filters.append("n.project_id = $project_id")
            params["project_id"] = project_id

        where = ("WHERE " + " AND ".join(filters)) if filters else ""
        result = self._session.run(f"MATCH (n) {where} RETURN n", **params)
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

    def list_edges(self) -> list[EdgeResponse]:
        """Return all relationships in the graph."""
        result = self._session.run(
            "MATCH (a)-[r]->(b) RETURN r, a.uid AS src, b.uid AS tgt"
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

    def get_full_graph(self, project_id: Optional[str] = None) -> GraphResponse:
        """Return every node and relationship, optionally scoped to a project."""
        if project_id:
            result = self._session.run(
                "MATCH (n) WHERE n.project_id = $pid "
                "OPTIONAL MATCH (n)-[r]->(m) WHERE m.project_id = $pid "
                "RETURN n, r, m",
                pid=project_id,
            )
        else:
            result = self._session.run(
                "MATCH (n) OPTIONAL MATCH (n)-[r]->(m) "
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

    def set_project_id(self, node_uid: str, project_id: str) -> None:
        """Stamp project_id onto a node (used to mark a node as a project root)."""
        self._session.run(
            "MATCH (n {uid: $uid}) SET n.project_id = $project_id",
            uid=node_uid,
            project_id=project_id,
        )

    def list_projects(self) -> list[ProjectResponse]:
        """
        Return all project roots — nodes where project_id == uid — with counts.

        A project root is typically a :Company node created by EDGAR import or
        by the POST /api/projects endpoint.
        """
        result = self._session.run(
            "MATCH (root) WHERE root.project_id = root.uid "
            "OPTIONAL MATCH (child) WHERE child.project_id = root.uid AND child.uid <> root.uid "
            "RETURN root, count(child) AS node_count "
            "ORDER BY root.created_at DESC"
        )
        projects: list[ProjectResponse] = []
        for record in result:
            props = dict(record["root"])
            created_at = props.get("created_at")
            if hasattr(created_at, "to_native"):
                created_at = created_at.to_native()
            metadata = props.get("metadata") or "{}"
            if isinstance(metadata, str):
                try:
                    import json as _json
                    meta = _json.loads(metadata)
                except Exception:
                    meta = {}
            else:
                meta = metadata or {}
            projects.append(ProjectResponse(
                uid=props["uid"],
                name=props.get("label", ""),
                company_name=props.get("label", ""),
                cik=meta.get("cik", ""),
                created_at=created_at,
                node_count=record["node_count"],
            ))
        return projects

    def get_project(self, uid: str) -> Optional[ProjectResponse]:
        """Return a single project by its uid."""
        for p in self.list_projects():
            if p.uid == uid:
                return p
        return None

    def delete_project(self, uid: str) -> bool:
        """Delete all nodes belonging to a project (DETACH DELETE)."""
        result = self._session.run(
            "MATCH (n) WHERE n.project_id = $uid "
            "DETACH DELETE n "
            "RETURN count(n) AS deleted",
            uid=uid,
        )
        record = result.single()
        return record is not None and record["deleted"] > 0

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
