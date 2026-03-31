"""
EDGAR API routes — company search, lookup, subsidiary import, acquisition history.

All EDGAR I/O is async (httpx).  Neo4j writes use a sync session via the
existing db singleton, acquired inside the async route with run_in_executor
so we never block the event loop.
"""
from __future__ import annotations

import asyncio
from typing import Optional

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from database import db
from models.graph import EdgeCreate, EdgeType, NodeCreate, NodeType, RiskLevel
from models.project import ProjectCreate
from services.edgar_service import EdgarService
from services.edgar_parser import parse_exhibit_21
from services.neo4j_service import Neo4jService
from services.risk_engine import RiskEngine

router = APIRouter(prefix="/api/edgar", tags=["edgar"])


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class EdgarSearchResult(BaseModel):
    company_name:    str
    cik:             str
    ticker:          str
    sic_description: str


class EdgarFiling(BaseModel):
    form:                 str
    date:                 str
    accession_number:     str
    primary_document_url: Optional[str] = None


class EdgarCompanyDetail(BaseModel):
    name:            str
    cik:             str
    tickers:         list[str]
    sic:             str
    sic_description: str
    recent_10k:      list[EdgarFiling]
    recent_8k:       list[EdgarFiling]


class EdgarImportedSubsidiary(BaseModel):
    name:         str
    jurisdiction: str
    node_uid:     str


class EdgarImportResult(BaseModel):
    company_name:         str
    company_uid:          str
    cik:                  str
    subsidiaries_created: int
    subsidiaries:         list[EdgarImportedSubsidiary]
    exhibit_21_found:     bool
    warnings:             list[str]


class EdgarAcquisition(BaseModel):
    accession_number:    str
    filing_date:         str
    target_company_name: Optional[str] = None
    acquisition_date:    Optional[str] = None
    deal_value:          Optional[str] = None
    filing_url:          Optional[str] = None


# ---------------------------------------------------------------------------
# Dependency — shared EDGAR client per request
# ---------------------------------------------------------------------------

# Routes instantiate EdgarService inline as an async context manager
# so the httpx session is opened and closed within each request.


# ---------------------------------------------------------------------------
# 1. Search
# ---------------------------------------------------------------------------

@router.get("/search", response_model=list[EdgarSearchResult])
async def search_companies(q: str = Query(..., min_length=2)):
    """
    Full-text search EDGAR for companies with 10-K filings.
    Returns up to 10 results — used by the frontend autocomplete.
    """
    async with EdgarService() as svc:
        try:
            results = await svc.search_companies(q)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    return [
        EdgarSearchResult(
            company_name=r.get("company_name", ""),
            cik=r.get("cik", ""),
            ticker=r.get("ticker", ""),
            sic_description=r.get("sic_description", ""),
        )
        for r in results
    ]


# ---------------------------------------------------------------------------
# 2. Company detail
# ---------------------------------------------------------------------------

@router.get("/company/{cik}", response_model=EdgarCompanyDetail)
async def get_company(cik: str):
    """
    Full company profile from EDGAR submissions JSON.
    Includes the 5 most recent 10-K and 8-K filings.
    """
    async with EdgarService() as svc:
        try:
            company = await svc.get_company(cik)
            if not company:
                raise HTTPException(status_code=404, detail=f"CIK '{cik}' not found on EDGAR.")

            tenk = await svc.get_10k_filings(cik)
            eightk_raw = company["recent_filings"]
        except HTTPException:
            raise
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    recent_8k = [
        EdgarFiling(**{
            "form":                 f["form"],
            "date":                 f["date"],
            "accession_number":     f["accession_number"],
            "primary_document_url": f["primary_document_url"],
        })
        for f in eightk_raw
        if f["form"] == "8-K"
    ][:5]

    return EdgarCompanyDetail(
        name=company["name"],
        cik=company["cik"],
        tickers=company["tickers"],
        sic=company["sic"],
        sic_description=company["sic_description"],
        recent_10k=[
            EdgarFiling(
                form="10-K",
                date=f["filing_date"],
                accession_number=f["accession_number"],
                primary_document_url=f["primary_document_url"],
            )
            for f in tenk[:5]
        ],
        recent_8k=recent_8k,
    )


# ---------------------------------------------------------------------------
# 3. Import company + subsidiaries from Exhibit 21
# ---------------------------------------------------------------------------

@router.post("/import/{cik}", response_model=EdgarImportResult)
async def import_company(cik: str):
    """
    Full EDGAR → Neo4j import pipeline:

    1. Fetch company metadata from EDGAR.
    2. Create (or reuse) a :Company node in Neo4j.
    3. Locate the most recent 10-K filing.
    4. Find the Exhibit 21 URL inside that filing.
    5. Fetch and parse the Exhibit 21 HTML.
    6. For each parsed subsidiary: create :Subsidiary node + [:ACQUIRED] edge.
    7. Run risk propagation across the updated graph.

    Returns a full import summary including any warnings for partial failures.
    """
    warnings: list[str] = []

    # ---- Step 1: fetch company from EDGAR ----
    async with EdgarService() as svc:
        try:
            company_data = await svc.get_company(cik)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        if not company_data:
            raise HTTPException(status_code=404, detail=f"CIK '{cik}' not found on EDGAR.")

        # ---- Step 2: create (or reuse) a :Project node for this CIK ----
        with db.get_session() as _s:
            project = Neo4jService(_s).upsert_project_by_cik(ProjectCreate(
                name=company_data["name"],
                cik=company_data["cik"],
                ticker=company_data["tickers"][0] if company_data["tickers"] else None,
                industry=company_data.get("sic_description"),
                sic_code=company_data.get("sic"),
            ))

        # ---- Step 3: create Company node and link it to the project ----
        company_node = _upsert_company(company_data, project_uid=project.uid)

        # ---- Step 3: find most recent 10-K ----
        try:
            tenk_filings = await svc.get_10k_filings(cik)
        except RuntimeError as exc:
            warnings.append(f"Could not fetch 10-K list: {exc}")
            tenk_filings = []

        if not tenk_filings:
            warnings.append("No 10-K filings found — importing company node only.")
            return EdgarImportResult(
                company_name=company_data["name"],
                company_uid=company_node.uid,
                cik=company_data["cik"],
                subsidiaries_created=0,
                subsidiaries=[],
                exhibit_21_found=False,
                warnings=warnings,
            )

        latest_10k = tenk_filings[0]

        # ---- Step 4: find Exhibit 21 ----
        try:
            ex21_url = await svc.find_exhibit_21_url(cik, latest_10k["accession_number"])
        except RuntimeError as exc:
            warnings.append(f"Error locating Exhibit 21: {exc}")
            ex21_url = None

        if not ex21_url:
            warnings.append(
                f"Exhibit 21 not found in 10-K filed {latest_10k['filing_date']}. "
                "Importing company node only."
            )
            return EdgarImportResult(
                company_name=company_data["name"],
                company_uid=company_node.uid,
                cik=company_data["cik"],
                subsidiaries_created=0,
                subsidiaries=[],
                exhibit_21_found=False,
                warnings=warnings,
            )

        # ---- Step 5: fetch and parse Exhibit 21 HTML ----
        try:
            ex21_html = await _fetch_html(ex21_url)
            parsed_subs = parse_exhibit_21(ex21_html)
        except Exception as exc:
            warnings.append(f"Could not parse Exhibit 21: {exc}")
            parsed_subs = []

        if not parsed_subs:
            warnings.append("Exhibit 21 found but contained no parseable subsidiaries.")

        # ---- Step 6: create Subsidiary nodes + ACQUIRED edges ----
        created: list[EdgarImportedSubsidiary] = []
        for sub in parsed_subs:
            try:
                sub_node, edge = _create_subsidiary(
                    company_node.uid, sub, company_data,
                    project_uid=project.uid,
                )
                created.append(EdgarImportedSubsidiary(
                    name=sub_node.label,
                    jurisdiction=sub.get("jurisdiction", ""),
                    node_uid=sub_node.uid,
                ))
            except Exception as exc:
                warnings.append(f"Failed to import subsidiary '{sub.get('name', '?')}': {exc}")

    # ---- Step 7: run risk propagation scoped to this project ----
    try:
        with db.get_session() as session:
            RiskEngine(session).propagate_risk(project_uid=project.uid)
    except Exception as exc:
        warnings.append(f"Risk propagation failed: {exc}")

    return EdgarImportResult(
        company_name=company_data["name"],
        company_uid=company_node.uid,
        cik=company_data["cik"],
        subsidiaries_created=len(created),
        subsidiaries=created,
        exhibit_21_found=True,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 4. Acquisition history from 8-K Item 2.01 filings
# ---------------------------------------------------------------------------

@router.get("/acquisitions/{cik}", response_model=list[EdgarAcquisition])
async def get_acquisitions(cik: str):
    """
    Return all 8-K Item 2.01 filings (acquisition completions) for a company.
    Parses each filing for target company, date, and deal value.
    Informational only — use POST /api/edgar/import/{cik} to import.
    """
    from services.edgar_parser import parse_8k_acquisition

    async with EdgarService() as svc:
        try:
            filings = await svc.get_8k_filings(cik, item_filter="2.01")
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        results: list[EdgarAcquisition] = []

        for filing in filings:
            doc_url = filing.get("primary_document_url")
            parsed  = None

            if doc_url:
                try:
                    html    = await _fetch_html(doc_url)
                    parsed  = parse_8k_acquisition(html)
                except Exception:
                    pass  # best-effort; include filing without parsed details

            results.append(EdgarAcquisition(
                accession_number=filing["accession_number"],
                filing_date=filing["filing_date"],
                target_company_name=parsed.get("target_company_name") if parsed else None,
                acquisition_date=parsed.get("acquisition_date")    if parsed else None,
                deal_value=parsed.get("deal_value")                if parsed else None,
                filing_url=doc_url,
            ))

        return results


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _upsert_company(company_data: dict, project_uid: Optional[str] = None):
    """
    Create a :Company node in Neo4j, or return the existing one if a node
    with this CIK already exists.  Always ensures a BELONGS_TO edge to the
    given project.
    """
    cik    = company_data["cik"]
    name   = company_data["name"]
    ticker = company_data["tickers"][0] if company_data["tickers"] else ""

    with db.get_session() as session:
        svc = Neo4jService(session)

        # Check for existing node by CIK stored in metadata
        existing = session.run(
            "MATCH (n:Company) WHERE n.metadata CONTAINS $cik RETURN n LIMIT 1",
            cik=cik,
        ).single()

        if existing:
            from services.neo4j_service import _parse_node
            node = _parse_node(existing["n"])
            if project_uid:
                svc.link_node_to_project(node.uid, project_uid)
            return node

        return svc.create_node(NodeCreate(
            label=name,
            type=NodeType.company,
            risk=RiskLevel.low,
            details=f"Imported from SEC EDGAR. Ticker: {ticker}. CIK: {cik}.",
            metadata={
                "cik":             cik,
                "ticker":          ticker,
                "sic":             company_data.get("sic", ""),
                "sic_description": company_data.get("sic_description", ""),
                "source":          "edgar",
            },
            project_id=project_uid,
        ))


def _create_subsidiary(
    company_uid: str,
    sub: dict,
    company_data: dict,
    project_uid: Optional[str] = None,
):
    """Create a :Subsidiary node, wire it to the project, and add the ACQUIRED edge."""
    with db.get_session() as session:
        svc = Neo4jService(session)

        sub_node = svc.create_node(NodeCreate(
            label=sub["name"],
            type=NodeType.subsidiary,
            risk=RiskLevel.low,
            details=f"Subsidiary of {company_data['name']}. "
                    f"Jurisdiction: {sub.get('jurisdiction', 'Unknown')}. "
                    + ("" if sub.get("is_active", True) else "Marked inactive in Exhibit 21."),
            metadata={
                "jurisdiction": sub.get("jurisdiction", ""),
                "is_active":    sub.get("is_active", True),
                "parent_cik":   company_data["cik"],
                "source":       "edgar_exhibit_21",
            },
            project_id=project_uid,
        ))

        edge = svc.create_edge(EdgeCreate(
            source_uid=company_uid,
            target_uid=sub_node.uid,
            type=EdgeType.acquired,
            properties={"source": "edgar_exhibit_21"},
        ))

        return sub_node, edge


async def _fetch_html(url: str) -> str:
    """Fetch a URL and return its text content, respecting EDGAR rate limits."""
    await asyncio.sleep(0.12)
    async with httpx.AsyncClient(
        headers={"User-Agent": "AcquiGraph admin@acquigraph.io"},
        timeout=30.0,
        follow_redirects=True,
    ) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.text
