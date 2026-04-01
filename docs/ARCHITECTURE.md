# AcquiGraph — Architecture

## Overview

AcquiGraph is a three-tier web application: a React frontend, a FastAPI backend, and a Neo4j graph database. All data — companies, subsidiaries, assets, and the relationships between them — lives natively in the graph database. The backend exposes a REST API; the frontend consumes it entirely through a single `api.js` client module.

```
┌──────────────────────────────────────────────────────────────┐
│  Browser                                                      │
│                                                               │
│  ProjectsPage  ←→  App (router)  ←→  WorkspacePage           │
│      │                                     │                  │
│  NewProjectModal                      useGraph(projectUid)    │
│  ImportProgress                       D3 force graph          │
└───────────────────────────┬──────────────────────────────────┘
                            │ REST / JSON  (Vite proxy → :8000)
┌───────────────────────────▼──────────────────────────────────┐
│  FastAPI  (uvicorn, port 8000)                                │
│                                                               │
│  routes/projects.py   routes/edgar.py   routes/nodes.py …    │
│             │                │                │               │
│        Neo4jService     EdgarService     RiskEngine           │
│         (all Cypher)   (httpx async)  (propagation)          │
└───────────────────────────┬──────────────────────────────────┘
                            │ Bolt  (port 7687)
┌───────────────────────────▼──────────────────────────────────┐
│  Neo4j 5 Community  (Docker, port 7474 browser / 7687 bolt)  │
│                                                               │
│  (:Company)-[:ACQUIRED]->(:Subsidiary)-[:OWNS]->(:Domain)…   │
│  (n)-[:BELONGS_TO]->(:Project)                               │
└──────────────────────────────────────────────────────────────┘
```

---

## Project Data Model

Every graph node belongs to exactly one project via a `[:BELONGS_TO]` relationship to a `:Project` node.  This is the primary isolation boundary — no node is shared across projects.

```
(:Project {uid, name, cik, ticker, industry, sic_code, created_at, updated_at})
    ↑ [:BELONGS_TO]
(n)  — any node label: :Company, :Subsidiary, :Domain, :IPRange, :CloudAsset, :Vendor

(:Company)-[:ACQUIRED]->(:Subsidiary)
(:Subsidiary)-[:OWNS]->(:Domain | :IPRange | :CloudAsset)
(:Company | :Subsidiary)-[:DEPENDS_ON]->(:Vendor)
(:Vendor)-[:PROVIDES_SERVICE]->(:Company | :Subsidiary)
(:Domain)-[:RESOLVES_TO]->(:IPRange)
```

### Project lifecycle

| Action | Effect in Neo4j |
|--------|----------------|
| `POST /api/projects` | Creates `:Project` node |
| `POST /api/edgar/import/{uid}` | Creates `:Company` + `:Subsidiary` nodes, all linked to the project |
| `POST /api/nodes` (with `project_id`) | Creates node + `[:BELONGS_TO]` edge to project |
| `DELETE /api/projects/{uid}` | `MATCH (n)-[:BELONGS_TO]->(p:Project {uid}) DETACH DELETE n, p` |

---

## EDGAR Import Pipeline

```
User enters company name / ticker
          │
          ▼
GET /api/edgar/search?q=…
  EdgarService.search_companies()
  → EFTS full-text search (efts.sec.gov)
  → returns [{name, cik, ticker, industry}]
          │
          ▼  (user selects a result)
POST /api/edgar/import/{project_uid}  body: {cik}
          │
   a. Verify project exists (404 if not)
          │
   b. EdgarService.get_company_submissions(cik)
      → data.sec.gov/submissions/CIK{cik}.json
          │
   c. Neo4jService.update_project_metadata(…)
      → sets project.name / .cik / .ticker / .industry
          │
   d. _upsert_company_node(company_data, project_uid)
      → find_company_by_cik  →  reuse if exists
      → else create_node(:Company) + [:BELONGS_TO]
          │
   e. EdgarService.find_latest_10k(cik)
      → returns most recent 10-K dict  (or None)
          │
   f. EdgarService.find_exhibit_21_url(cik, accession)
      → fetches filing index, finds Exhibit 21 attachment
          │
   g. EdgarService.fetch_exhibit_21_html(url)
      → GET with User-Agent header, rate-limited
          │
   h. parse_exhibit_21(html)
      → BeautifulSoup table parsing
      → clean_company_name() for each entry
      → returns [{name, jurisdiction, is_active}]
          │
   i. For each subsidiary:
      → create_node(:Subsidiary) + [:BELONGS_TO]
      → create_edge([:ACQUIRED], company → subsidiary)
          │
   j. RiskEngine.propagate_risk(project_uid)
      → Cypher traversal updates risk scores upward
          │
          ▼
   ImportResponse {company, subsidiaries_found,
                   subsidiaries_imported, filing_date, errors}
```

**Partial-success behaviour:** individual subsidiary failures are collected in `errors` but never abort the import. If Exhibit 21 is missing, the Company node is still created with `subsidiaries_imported=0`.

---

## Frontend Component Hierarchy

```
App
├── ProjectsPage              (currentPage === 'projects')
│   ├── ProjectCard ×N
│   └── NewProjectModal
│       ├── step='search'     — debounced EDGAR search + dropdown
│       ├── step='confirm'    — company summary card
│       └── step='importing'
│           └── ImportProgress  — animated 6-step pipeline
│
└── WorkspacePage             (currentPage === 'workspace')
    ├── useGraph(project.uid) — all graph state
    ├── [Sidebar]
    │   ├── RiskDashboard
    │   ├── SearchBar
    │   ├── FilterBar
    │   ├── EdgeLegend
    │   ├── EdgarSearch       — re-import / add more subsidiaries
    │   └── ActionButtons     — Add Node, Add Edge, Recalculate Risk …
    ├── Graph (D3)            — force-directed canvas
    ├── NodePanel             — slide-in detail panel
    ├── AddNodeModal
    └── AddEdgeModal
```

### State ownership

| State | Owned by | Passed to |
|-------|----------|-----------|
| `projects[]` | `App` | `ProjectsPage` |
| `currentPage`, `currentProject` | `App` | both pages via props |
| `nodes`, `edges`, `riskSummary` | `useGraph` | `WorkspacePage` → children |
| `selectedNode` | `useGraph` | `NodePanel`, `Graph` |
| `search`, `activeTypes`, `activeRisk` | `useGraph` | filter components |
| modal visibility (`showAddNode` …) | `WorkspacePage` | modals |

---

## Coding Conventions

- **All Cypher queries** live in `services/neo4j_service.py` — routes never contain raw Cypher.
- **All EDGAR HTTP calls** go through `EdgarService` — routes call service methods only.
- **Project scoping** is enforced at the Cypher level: every node query filters by `(n)-[:BELONGS_TO]->(p:Project {uid: $project_uid})`.
- Backend request/response shapes use **Pydantic v2** models throughout.
- Frontend API calls are centralised in `utils/api.js`; components never call `axios` directly.
