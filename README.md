# AcquiGraph  M&A Attack Surface Graph Visualizer

> **Map the hidden risk behind every acquisition.**  
> An interactive, graph-based tool that visualizes how mergers & acquisitions expand an organization's attack surface  from corporate structure down to inherited domains, infrastructure, vendors, and compliance gaps.

![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![React](https://img.shields.io/badge/frontend-React-61DAFB)
![Neo4j](https://img.shields.io/badge/database-Neo4j-008CC1)
![Docker](https://img.shields.io/badge/docker-ready-2496ED)
![Status](https://img.shields.io/badge/status-active--development-yellow)

---

## Why This Exists

When a company acquires another, it inherits **everything**  domains, subdomains, cloud infrastructure, third-party vendor relationships, unpatched systems, and compliance debt. Most organizations have terrible visibility into this inherited attack surface.

Enterprise tools like Recorded Future, Microsoft Defender EASM, and Wiz solve parts of this  but they cost $50k–$500k/year and aren't focused on the **M&A risk chain**.

**AcquiGraph** is a free, open-source alternative that lets security teams, GRC analysts, and pentesters:

- Visually map parent → acquisition → asset relationships as an interactive graph
- Discover inherited assets (domains, IPs, cloud infra) via OSINT integrations
- Score risk at every node and propagate it upward through acquisition chains
- Identify attack paths from parent companies to critical vulnerabilities
- Track compliance gaps inherited through acquisitions
- Export findings for reports and audits

---

## Who Is This For?

| Role | Use Case |
|------|----------|
| **Pentesters** | Recon & attack surface mapping during M&A scoping |
| **Blue Team / SOC** | Visibility into inherited infrastructure and monitoring gaps |
| **GRC Analysts** | M&A due diligence, compliance tracking, vendor risk |
| **CISOs / Leadership** | Visual risk reporting for board-level M&A decisions |

---

## Architecture

```
+-----------------------------------------------+
|          Frontend (React + D3.js)             |
|    Force-directed graph · Risk dashboards     |
|    Filters · Search · Cluster controls        |
+-----------------------------------------------+
|              Backend (FastAPI)                |
|      REST API · Risk engine · EDGAR client    |
+-----------------------------------------------+
|           Neo4j Graph Database                |
|    Cypher queries · Risk traversals           |
|    Constraint enforcement · Indexing          |
+-----------------------------------------------+
```

### Why Neo4j?

Organizational assets and their relationships are inherently a graph problem. Neo4j was chosen because:

- **Cypher queries** make multi-hop traversals trivial  "show me all assets 2 hops from this acquisition" is a single query
- **Risk propagation** through parent-child chains is a natural graph traversal, not a recursive Python loop
- **Industry precedent**  tools like BloodHound and Lyft's Cartography use graph databases for the same reason
- **Neo4j Browser** (localhost:7474) provides a built-in way to explore and validate the data visually

---

## Quick Start

### Prerequisites
- Docker & Docker Compose
- Node.js 18+ (for frontend dev)
- Python 3.10+ (for backend dev)

### One-Command Launch (Docker)
```bash
# Clone the repo
git clone https://github.com/yourusername/acquigraph.git
cd acquigraph

# Copy environment config
cp .env.example .env

# Start everything (Neo4j + Backend + Frontend)
docker-compose up -d

# Seed the database with sample M&A data
cd backend && python seed.py

# Open AcquiGraph
open http://localhost:5173
```

You'll land on the **Projects** page. Click **New project** to search for a company by name or ticker  AcquiGraph will pull its subsidiary list from SEC EDGAR automatically. Or click **Or create manually** to build a graph from scratch.

### Development Setup (Manual)
```bash
# 1. Start Neo4j
docker-compose up neo4j -d
# Wait ~30s for Neo4j to initialize, then verify at http://localhost:7474

# 2. Backend
cd backend
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python seed.py                  # Load sample data
uvicorn main:app --reload

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` and start mapping.

---

## Neo4j Schema

### Node Labels
| Label | Description | Icon |
|-------|-------------|------|
| `:Company` | Parent organization | company |
| `:Subsidiary` | Acquired company | subsidiary |
| `:Domain` | Web domains | domain |
| `:IPRange` | Network ranges | ip |
| `:CloudAsset` | AWS/Azure/GCP resources | cloud |
| `:Vendor` | Third-party providers | vendor |

### Relationship Types
| Type | Description | Example |
|------|-------------|---------|
| `ACQUIRED` | Company acquired subsidiary | Apex Corp → CloudNova |
| `OWNS` | Entity owns an asset | CloudNova → cloudnova.io |
| `RESOLVES_TO` | Domain resolves to IP | cloudnova.io → 10.0.0.0/16 |
| `DEPENDS_ON` | Entity depends on a vendor | CloudNova → LogStream SaaS |
| `PROVIDES_SERVICE` | Vendor provides service | DataPipe Co. → SecureVault |

### Explore the Data Directly
Neo4j Browser is available at `http://localhost:7474` (login: `neo4j` / `acquigraph123`). Try:
```cypher
// View the full acquisition graph
MATCH (n)-[r]->(m) RETURN n, r, m

// Find all assets inherited through CloudNova acquisition
MATCH (:Company)-[:ACQUIRED]->(s:Subsidiary {label: 'CloudNova'})-[:OWNS*1..3]->(asset)
RETURN s, asset

// Find attack paths to critical assets
MATCH path = (c:Company)-[:ACQUIRED]->(:Subsidiary)-[:OWNS*1..3]->(a)
WHERE a.risk = 'critical'
RETURN path
```

---

## Features

### Phase 1  Core (Complete)
- [x] Interactive force-directed graph visualization (D3.js)
- [x] Neo4j graph database with Cypher-powered queries
- [x] Node types: Company, Subsidiary, Domain, IP Range, Cloud Asset, Vendor
- [x] Relationship types: ACQUIRED, OWNS, RESOLVES_TO, DEPENDS_ON, PROVIDES_SERVICE
- [x] Risk scoring per node (Critical / High / Medium / Low)
- [x] Upward risk propagation through acquisition chains via Cypher traversal
- [x] Attack path detection  trace routes from parent to critical assets
- [x] Node detail panel with connections and risk score
- [x] Search and filter by node type or risk level
- [x] Export graph as JSON
- [x] Docker Compose for one-command setup
- [x] Neo4j Browser for direct data exploration

### Phase 2  OSINT & Scale (Complete)
- [x] Pull subsidiary lists from SEC EDGAR Exhibit 21 filings (no API key needed)
- [x] Multi-project workspace  isolate each company in its own graph
- [x] Autocomplete company search with industry and ticker data from EDGAR
- [x] Automatic risk recalculation after each EDGAR import
- [x] Graph clustering  auto-group large subsidiary sets by jurisdiction, risk level, or node type
- [x] Focus mode  isolate any node and its 2-hop neighborhood
- [ ] Auto-discover subdomains via Certificate Transparency logs (crt.sh)
- [ ] WHOIS lookups for domain ownership verification
- [ ] ASN mapping -- resolve IP ranges to owning organizations via BGP/ARIN data
- [ ] Shodan/Censys integration for exposed services
- [ ] DNS enumeration for acquired domains

### Phase 3  GRC Layer (Planned)
- [ ] Map assets to compliance frameworks (NIST CSF, ISO 27001, SOC 2)
- [ ] Compliance gap detection per acquisition
- [ ] Vendor risk scoring with questionnaire integration
- [ ] PDF risk assessment report generation
- [ ] Audit trail and evidence collection

---

## SEC EDGAR Integration

AcquiGraph can automatically populate a project's graph by pulling subsidiary data from public SEC filings  no API key required.

### How It Works

1. Search for a company by name or ticker on the **New Project** screen
2. AcquiGraph queries the [SEC EDGAR full-text search](https://efts.sec.gov/) to find the company's CIK
3. The most recent **10-K filing** is located and its **Exhibit 21** attachment is fetched
4. Exhibit 21 lists every subsidiary  AcquiGraph parses the HTML table and creates `:Subsidiary` nodes linked to the parent `:Company` via `[:ACQUIRED]` edges
5. Risk scores are recalculated for the new graph

### What You Get

- Parent `:Company` node with ticker, SIC code, and industry
- One `:Subsidiary` node per Exhibit 21 entry with jurisdiction metadata
- `[:ACQUIRED]` edges connecting parent to subsidiaries
- Risk propagation run automatically

> **Data source:** [SEC EDGAR](https://www.sec.gov/edgar/) is a free public database maintained by the U.S. Securities and Exchange Commission. No API key or registration is needed.

---

## Data Sources

| Source | What it provides | Status | Auth required |
|--------|-----------------|--------|---------------|
| [SEC EDGAR](https://www.sec.gov/edgar/) | Subsidiary lists (Exhibit 21), company filings, SIC codes | Integrated | No |
| [crt.sh](https://crt.sh/) | Certificate Transparency logs for subdomain discovery | Planned | No |
| [ARIN](https://www.arin.net/) / [RIPE](https://www.ripe.net/) / [APNIC](https://www.apnic.com/) | ASN-to-organization mapping, IP range ownership | Planned | No |
| [BGPView](https://bgpview.io/) | ASN prefixes and peering relationships | Planned | No |
| [Shodan](https://shodan.io/) | Exposed services, open ports, banners | Planned | API key |
| [Censys](https://censys.io/) | TLS certificates, exposed infrastructure | Planned | API key |
| WHOIS | Domain registration, registrant data | Planned | No |

All no-auth sources are free and do not require account registration. API key sources will be optional -- the tool remains fully functional without them.

---

## Risk Scoring Model

AcquiGraph calculates risk at every graph node using a weighted model:

```
Node Risk Score = (Asset Exposure × 0.3) + (Vulnerability Score × 0.3)
                + (Compliance Gap × 0.2) + (Vendor Dependency × 0.2)
```

Risk propagates **upward** through the graph via Cypher traversals  a critical vulnerability in an acquired company's forgotten subdomain raises the risk score of the parent company.

### Attack Paths
AcquiGraph identifies **attack paths**  chains of connected nodes from a parent company down to critical or high-risk assets. These paths answer the question: *"If I acquired this company, what's the worst thing an attacker could reach?"*

```cypher
MATCH path = (c:Company)-[:ACQUIRED]->(:Subsidiary)-[:OWNS*1..3]->(asset)
WHERE asset.risk IN ['critical', 'high']
RETURN path ORDER BY asset.risk_score DESC
```

---

## Project Structure

```
acquigraph/
├── README.md
├── LICENSE
├── .gitignore
├── .env.example
├── docker-compose.yml
├── backend/
│   ├── Dockerfile
│   ├── main.py                # FastAPI entry point
│   ├── config.py              # Neo4j connection config
│   ├── database.py            # Neo4j driver management
│   ├── seed.py                # Sample data loader
│   ├── requirements.txt
│   ├── models/
│   │   ├── graph.py           # Node, Edge, Graph Pydantic models
│   │   ├── project.py         # Project Pydantic models
│   │   └── risk.py            # Risk score models
│   ├── routes/
│   │   ├── nodes.py           # Node CRUD endpoints
│   │   ├── edges.py           # Edge CRUD endpoints
│   │   ├── graph.py           # Full graph + export
│   │   ├── projects.py        # Project CRUD + scoped graph/risk/clustering
│   │   ├── risk.py            # Risk scoring endpoints
│   │   └── edgar.py           # SEC EDGAR search + import pipeline
│   ├── services/
│   │   ├── neo4j_service.py   # All Cypher queries
│   │   ├── risk_engine.py     # Risk calculation + propagation
│   │   ├── edgar_service.py   # SEC EDGAR API client (httpx)
│   │   └── edgar_parser.py    # Exhibit 21 HTML parser
│   └── tests/
│       ├── conftest.py
│       ├── test_models.py
│       ├── test_risk.py
│       ├── test_api.py
│       ├── test_projects_api.py
│       ├── test_edgar_api.py
│       └── test_edgar_parser.py
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   ├── vite.config.js
│   ├── tailwind.config.js
│   └── src/
│       ├── App.jsx              # Top-level router (projects vs workspace)
│       ├── pages/
│       │   ├── ProjectsPage.jsx   # Landing  project list + create
│       │   └── WorkspacePage.jsx  # Graph editor for one project
│       ├── components/
│       │   ├── Graph.jsx            # D3 force-directed graph
│       │   ├── NodePanel.jsx        # Node detail sidebar
│       │   ├── ClusterControls.jsx  # Cluster expand/collapse controls
│       │   ├── AddNodeModal.jsx     # Add node form
│       │   ├── AddEdgeModal.jsx     # Add edge form
│       │   ├── NewProjectModal.jsx  # EDGAR search + project creation
│       │   ├── ImportProgress.jsx   # Import pipeline progress display
│       │   ├── SearchBar.jsx        # Node search
│       │   ├── FilterBar.jsx        # Node type filter
│       │   ├── RiskDashboard.jsx    # Risk summary cards
│       │   └── EdgeLegend.jsx       # Edge type legend
│       ├── hooks/
│       │   └── useGraph.js          # Graph state scoped to a project
│       └── utils/
│           ├── api.js               # Backend API client
│           └── constants.js         # Colors and config
├── data/
│   └── sample_graph.json
└── docs/
    ├── ARCHITECTURE.md
    └── CONTRIBUTING.md
```

---

## API Reference

API documentation is available at `http://localhost:8000/docs` once the backend is running (Swagger UI, auto-generated from the source).

---

## Screenshots

### Projects Landing Page
![Projects landing page](docs/screenshots/projects-landing.png)

### Full Graph View
![Full graph view](docs/screenshots/graph-full.png)

### Clustered View
![Clustered graph view](docs/screenshots/graph-clustered.png)



### Risk Dashboard
![Risk dashboard](docs/screenshots/risk-dashboard.png)

---

## Built With

- **[FastAPI](https://fastapi.tiangolo.com/)**  High-performance Python API framework
- **[Neo4j](https://neo4j.com/)**  Native graph database with Cypher query language
- **[React](https://react.dev/)**  Frontend UI framework
- **[D3.js](https://d3js.org/)**  Force-directed graph visualization
- **[Tailwind CSS](https://tailwindcss.com/)**  Utility-first CSS framework
- **[Docker](https://www.docker.com/)**  Containerized deployment

---

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](docs/CONTRIBUTING.md) for guidelines.

1. Fork the repo
2. Create a feature branch (`git checkout -b feature/osint-whois`)
3. Commit your changes (`git commit -m 'feat: add WHOIS lookup integration'`)
4. Push to the branch (`git push origin feature/osint-whois`)
5. Open a Pull Request

---

## License

MIT  see [LICENSE](LICENSE) for details.

---

## Related Work

This project fills a gap between expensive enterprise tools and CLI-based recon scripts:

| Tool | Type | Focus | Graph DB | Cost |
|------|------|-------|----------|------|
| Recorded Future ASI | Enterprise | Full ASM + threat intel | Proprietary | $$$$ |
| Microsoft Defender EASM | Enterprise | External exposure | Internal | $$$ |
| Wiz Security Graph | Enterprise | Cloud security graph | Proprietary | $$$$ |
| Lyft Cartography | Open Source | Cloud asset graphing | Neo4j | Free |
| BloodHound | Open Source | AD attack paths | Neo4j | Free |
| Praetorian Pius | Open Source | External recon | None | Free |
| **AcquiGraph** | **Open Source** | **M&A attack surface graph** | **Neo4j** | **Free** |

---

## Disclaimer

This tool is intended for **authorized security assessments, GRC workflows, and educational purposes only**. Always obtain proper authorization before performing reconnaissance on any organization. The authors are not responsible for misuse.
