"""
Seed script — loads the Apex Corp M&A sample scenario into Neo4j.

Usage:
    python -m backend.seed          (from project root)
    python seed.py                  (from backend/)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow `python seed.py` from backend/ and `python -m backend.seed` from root
sys.path.insert(0, str(Path(__file__).parent))

from database import db
from models.graph import EdgeCreate, EdgeType, NodeCreate, NodeType, RiskLevel
from models.project import ProjectCreate
from services.neo4j_service import Neo4jService
from services.risk_engine import RiskEngine

# ---------------------------------------------------------------------------
# Constraints and indexes (from CLAUDE.md)
# ---------------------------------------------------------------------------

_SCHEMA_STATEMENTS = [
    "CREATE CONSTRAINT node_uid    IF NOT EXISTS FOR (n:Company)    REQUIRE n.uid IS UNIQUE",
    "CREATE CONSTRAINT sub_uid     IF NOT EXISTS FOR (n:Subsidiary)  REQUIRE n.uid IS UNIQUE",
    "CREATE CONSTRAINT domain_uid  IF NOT EXISTS FOR (n:Domain)      REQUIRE n.uid IS UNIQUE",
    "CREATE CONSTRAINT ip_uid      IF NOT EXISTS FOR (n:IPRange)     REQUIRE n.uid IS UNIQUE",
    "CREATE CONSTRAINT cloud_uid   IF NOT EXISTS FOR (n:CloudAsset)  REQUIRE n.uid IS UNIQUE",
    "CREATE CONSTRAINT vendor_uid  IF NOT EXISTS FOR (n:Vendor)      REQUIRE n.uid IS UNIQUE",
    "CREATE CONSTRAINT project_uid IF NOT EXISTS FOR (p:Project)     REQUIRE p.uid IS UNIQUE",
    "CREATE INDEX node_risk IF NOT EXISTS FOR (n:Company) ON (n.risk)",
]

# ---------------------------------------------------------------------------
# Sample data definitions
# ---------------------------------------------------------------------------

_NODES: list[dict] = [
    # ---- Companies ----
    {
        "key": "apex",
        "data": NodeCreate(
            label="Apex Corp",
            type=NodeType.company,
            risk=RiskLevel.low,
            details="Parent company. Fortune 500 enterprise with active M&A strategy.",
            metadata={"industry": "Technology", "employees": 12000, "founded": 2005},
        ),
    },
    # ---- Subsidiaries ----
    {
        "key": "cloudnova",
        "data": NodeCreate(
            label="CloudNova",
            type=NodeType.subsidiary,
            risk=RiskLevel.high,
            details="Acquired 2023. Cloud-native startup. Incomplete security onboarding.",
            metadata={"acquisition_year": 2023, "deal_value_usd": 45_000_000, "employees": 320},
        ),
    },
    {
        "key": "securevault",
        "data": NodeCreate(
            label="SecureVault Inc",
            type=NodeType.subsidiary,
            risk=RiskLevel.medium,
            details="Acquired 2024. Enterprise secrets management. Mostly compliant.",
            metadata={"acquisition_year": 2024, "deal_value_usd": 120_000_000, "employees": 850},
        ),
    },
    # ---- Domains ----
    {
        "key": "cloudnova_io",
        "data": NodeCreate(
            label="cloudnova.io",
            type=NodeType.domain,
            risk=RiskLevel.critical,
            details="Expired SSL certificate. 4 exposed subdomains including legacy admin panel.",
            metadata={"ssl_expiry": "2023-11-01", "exposed_subdomains": 4, "dnssec": False},
        ),
    },
    {
        "key": "securevault_com",
        "data": NodeCreate(
            label="securevault.com",
            type=NodeType.domain,
            risk=RiskLevel.low,
            details="Clean. DNSSEC enabled. TLS 1.3 only. Monitored.",
            metadata={"ssl_expiry": "2026-08-15", "dnssec": True, "tls_version": "1.3"},
        ),
    },
    {
        "key": "vault_legacy",
        "data": NodeCreate(
            label="vault-legacy.net",
            type=NodeType.domain,
            risk=RiskLevel.critical,
            details="Deprecated REST API still live on /api/v1. No auth on several endpoints.",
            metadata={"ssl_expiry": "2024-03-20", "deprecated_since": "2022-06", "open_endpoints": 7},
        ),
    },
    # ---- IP Ranges ----
    {
        "key": "cloudnova_ip",
        "data": NodeCreate(
            label="10.0.0.0/16",
            type=NodeType.ip_range,
            risk=RiskLevel.high,
            details="14 open ports detected. No WAF. Telnet (23) and FTP (21) exposed.",
            metadata={"open_ports": [21, 22, 23, 80, 443, 3306, 5432, 6379, 8080, 8443, 8888, 9200, 27017, 27018], "waf": False},
        ),
    },
    {
        "key": "securevault_ip",
        "data": NodeCreate(
            label="172.16.0.0/12",
            type=NodeType.ip_range,
            risk=RiskLevel.high,
            details="Range overlaps with Apex Corp internal network — routing conflict risk.",
            metadata={"overlap_with": "apex_internal", "conflicting_hosts": 3, "waf": True},
        ),
    },
    # ---- Cloud Assets ----
    {
        "key": "aws_us_east",
        "data": NodeCreate(
            label="AWS us-east-1",
            type=NodeType.cloud,
            risk=RiskLevel.medium,
            details="3 public S3 buckets. One contains CloudNova build artifacts with hardcoded keys.",
            metadata={"provider": "AWS", "region": "us-east-1", "public_buckets": 3, "hardcoded_secrets_risk": True},
        ),
    },
    {
        "key": "azure_eu_west",
        "data": NodeCreate(
            label="Azure EU-West",
            type=NodeType.cloud,
            risk=RiskLevel.low,
            details="GDPR aligned. Private endpoints only. Defender for Cloud enabled.",
            metadata={"provider": "Azure", "region": "eu-west-1", "gdpr_compliant": True, "defender_enabled": True},
        ),
    },
    # ---- Vendors ----
    {
        "key": "datapipe",
        "data": NodeCreate(
            label="DataPipe Co.",
            type=NodeType.vendor,
            risk=RiskLevel.medium,
            details="Handles PII for Apex. Last security assessment was 6 months ago. Assessment overdue.",
            metadata={"handles_pii": True, "last_assessment": "2025-09-01", "soc2": False},
        ),
    },
    {
        "key": "logstream",
        "data": NodeCreate(
            label="LogStream SaaS",
            type=NodeType.vendor,
            risk=RiskLevel.low,
            details="SIEM for CloudNova. SOC 2 Type II certified. Annual pen test on record.",
            metadata={"soc2_type": "II", "last_pentest": "2025-11-01", "data_retention_days": 365},
        ),
    },
]

_EDGES: list[dict] = [
    # ACQUIRED
    {"src": "apex",       "tgt": "cloudnova",     "type": EdgeType.acquired,       "props": {"date": "2023-06-15", "deal_value": 45_000_000}},
    {"src": "apex",       "tgt": "securevault",   "type": EdgeType.acquired,       "props": {"date": "2024-02-01", "deal_value": 120_000_000}},
    # OWNS — CloudNova assets
    {"src": "cloudnova",  "tgt": "cloudnova_io",  "type": EdgeType.owns,           "props": {}},
    {"src": "cloudnova",  "tgt": "cloudnova_ip",  "type": EdgeType.owns,           "props": {}},
    {"src": "cloudnova",  "tgt": "aws_us_east",   "type": EdgeType.owns,           "props": {}},
    # OWNS — SecureVault assets
    {"src": "securevault","tgt": "securevault_com","type": EdgeType.owns,           "props": {}},
    {"src": "securevault","tgt": "vault_legacy",  "type": EdgeType.owns,           "props": {}},
    {"src": "securevault","tgt": "securevault_ip", "type": EdgeType.owns,          "props": {}},
    {"src": "securevault","tgt": "azure_eu_west",  "type": EdgeType.owns,          "props": {}},
    # RESOLVES_TO
    {"src": "cloudnova_io","tgt": "cloudnova_ip", "type": EdgeType.resolves_to,    "props": {}},
    {"src": "vault_legacy","tgt": "securevault_ip","type": EdgeType.resolves_to,   "props": {}},
    # DEPENDS_ON
    {"src": "apex",       "tgt": "datapipe",      "type": EdgeType.depends_on,     "props": {"since": "2021-03-01"}},
    {"src": "cloudnova",  "tgt": "logstream",     "type": EdgeType.depends_on,     "props": {"since": "2022-07-15"}},
    # PROVIDES_SERVICE
    {"src": "datapipe",   "tgt": "apex",          "type": EdgeType.provides_service,"props": {"service": "PII data processing"}},
    {"src": "logstream",  "tgt": "cloudnova",     "type": EdgeType.provides_service,"props": {"service": "SIEM / log aggregation"}},
]


# ---------------------------------------------------------------------------
# Seed logic
# ---------------------------------------------------------------------------

def apply_schema(session) -> None:
    print("  Applying constraints and indexes...")
    for stmt in _SCHEMA_STATEMENTS:
        session.run(stmt)
    print(f"  {len(_SCHEMA_STATEMENTS)} schema statements applied.")


def seed(session) -> dict[str, str]:
    """
    Create the Demo Project, all sample nodes linked to it, and all edges.
    Returns a key → uid mapping.
    """
    svc = Neo4jService(session)
    uid_map: dict[str, str] = {}

    # ---- Create the Demo Project ----
    print("\n  Creating Demo Project...")
    project = svc.create_project(ProjectCreate(
        name="Apex Corp",
        industry="Technology",
        sic_code="7372",
    ))
    print(f"    [:Project] uid={project.uid}")

    # ---- Create nodes and link each to the project via BELONGS_TO ----
    print("\n  Creating nodes...")
    for entry in _NODES:
        node_data = entry["data"]
        # Inject project_id so create_node automatically wires BELONGS_TO
        node_data_with_project = NodeCreate(
            label=node_data.label,
            type=node_data.type,
            risk=node_data.risk,
            details=node_data.details,
            metadata=node_data.metadata,
            project_id=project.uid,
        )
        node = svc.create_node(node_data_with_project)
        uid_map[entry["key"]] = node.uid
        print(f"    [{node.type.value:12s}] {node.label}")

    print(f"\n  Creating edges...")
    for edge_def in _EDGES:
        svc.create_edge(
            EdgeCreate(
                source_uid=uid_map[edge_def["src"]],
                target_uid=uid_map[edge_def["tgt"]],
                type=edge_def["type"],
                properties=edge_def["props"] or None,
            )
        )
        print(f"    {edge_def['src']:16s} --[{edge_def['type'].value}]--> {edge_def['tgt']}")

    uid_map["__project__"] = project.uid
    return uid_map


def propagate(session, project_uid: str | None = None) -> None:
    print("\n  Running risk propagation...")
    engine = RiskEngine(session)
    engine.propagate_risk(project_uid=project_uid)
    summary = engine.get_risk_summary()
    print(f"  Risk summary after propagation:")
    print(f"    Total nodes : {summary.total_nodes}")
    print(f"    Critical    : {summary.critical_count}")
    print(f"    High        : {summary.high_count}")
    print(f"    Medium      : {summary.medium_count}")
    print(f"    Low         : {summary.low_count}")
    if summary.top_risks:
        print(f"  Top risks:")
        for r in summary.top_risks:
            print(f"    {r.risk_score:5.2f}  [{r.risk_level.value:8s}]  {r.label}")


def export_json(session, uid_map: dict[str, str]) -> None:
    """Write data/sample_graph.json for the import/export feature."""
    svc = Neo4jService(session)
    graph = svc.get_full_graph()

    payload = {
        "nodes": [n.model_dump(mode="json") for n in graph.nodes],
        "edges": [e.model_dump(mode="json") for e in graph.edges],
    }

    out_path = Path(__file__).parent.parent / "data" / "sample_graph.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, default=str))
    print(f"\n  Exported sample_graph.json ({len(graph.nodes)} nodes, {len(graph.edges)} edges)")


def main() -> None:
    print("=" * 55)
    print("  AcquiGraph — Neo4j seed script")
    print("=" * 55)

    print("\n[1/5] Connecting to Neo4j...")
    db.connect()
    if not db.verify_connectivity():
        print("  ERROR: Cannot reach Neo4j. Is the container running?")
        print("         docker-compose up -d neo4j")
        sys.exit(1)
    print("  Connected.")

    with db.get_session() as session:
        print("\n[2/5] Applying schema...")
        apply_schema(session)

        print("\n[3/5] Clearing existing data...")
        Neo4jService(session).clear_graph()
        print("  Graph cleared.")

        print("\n[4/5] Seeding sample data...")
        uid_map = seed(session)

        print("\n[5/5] Propagating risk scores...")
        propagate(session, project_uid=uid_map.get("__project__"))

        export_json(session, uid_map)

    db.close()
    print("\n" + "=" * 55)
    print("  Seed complete.")
    print("  Neo4j Browser: http://localhost:7474")
    print("  Credentials  : neo4j / acquigraph123")
    print("=" * 55)


if __name__ == "__main__":
    main()
