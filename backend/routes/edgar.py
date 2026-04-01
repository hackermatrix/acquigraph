"""
EDGAR API routes.

GET  /api/edgar/search?q={query}         — Company search (autocomplete, top 10)
POST /api/edgar/import/{project_uid}     — Full EDGAR import pipeline for an existing project
GET  /api/edgar/company/{cik}            — Company profile + recent filing history
GET  /api/edgar/acquisitions/{cik}       — 8-K Item 2.01 acquisition filings

All EDGAR I/O is async (httpx via EdgarService).
Neo4j writes use a sync session from the db singleton acquired inside
each route; the async context manager keeps the httpx session open for
the duration of the pipeline to honour the service-level rate limit.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from database import db
from models.graph import (
    EdgeCreate,
    EdgeType,
    NodeCreate,
    NodeResponse,
    NodeType,
    RiskLevel,
)
from services.edgar_parser import parse_8k_acquisition, parse_exhibit_21
from services.edgar_service import EdgarService
from services.neo4j_service import Neo4jService
from services.risk_engine import RiskEngine

router = APIRouter(prefix="/api/edgar", tags=["edgar"])


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------


class EdgarSearchResult(BaseModel):
    name:     str
    cik:      str
    ticker:   str
    industry: str


class ImportRequest(BaseModel):
    cik: str


class ImportResponse(BaseModel):
    company:               NodeResponse
    subsidiaries_found:    int
    subsidiaries_imported: int
    filing_date:           Optional[str] = None
    errors:                list[str]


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


class EdgarAcquisition(BaseModel):
    accession_number:    str
    filing_date:         str
    target_company_name: Optional[str] = None
    acquisition_date:    Optional[str] = None
    deal_value:          Optional[str] = None
    filing_url:          Optional[str] = None


# ---------------------------------------------------------------------------
# 1. Search
# ---------------------------------------------------------------------------


@router.get("/search", response_model=list[EdgarSearchResult])
async def search_companies(q: str = Query(..., min_length=2)):
    """
    Full-text EDGAR search for companies with 10-K filings.

    Queries the EFTS full-text index and deduplicates by CIK.
    Returns up to 10 results — designed for frontend autocomplete use.

    Response fields:
        name     — display name as reported to the SEC
        cik      — zero-padded 10-digit CIK
        ticker   — primary exchange ticker (empty string if none)
        industry — SIC description (e.g. "Electronic Computers")
    """
    async with EdgarService() as svc:
        try:
            results = await svc.search_companies(q)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    return [
        EdgarSearchResult(
            name=r.get("company_name", ""),
            cik=r.get("cik", ""),
            ticker=r.get("ticker", ""),
            industry=r.get("sic_description", ""),
        )
        for r in results
    ]


# ---------------------------------------------------------------------------
# 2. Import pipeline
# ---------------------------------------------------------------------------


@router.post("/import/{project_uid}", response_model=ImportResponse)
async def import_company(project_uid: str, body: ImportRequest):
    """
    Full EDGAR → Neo4j import pipeline scoped to an existing project.

    Pipeline steps
    --------------
    a. Verify the project exists in Neo4j (404 if not found).
    b. Fetch company submissions JSON from EDGAR.
    c. Update the project node with company details (name, ticker, industry).
    d. Create (or reuse) a :Company node linked to the project.
    e. Find the most recent 10-K filing.
    f. Locate the Exhibit 21 attachment URL inside that filing.
    g. Fetch the Exhibit 21 HTML.
    h. Parse subsidiary entries from the HTML.
    i. For each parsed subsidiary:
         - Create :Subsidiary node (label=name, metadata includes jurisdiction)
         - Create [:ACQUIRED] edge from Company → Subsidiary
         - Create [:BELONGS_TO] edge to Project  (via NodeCreate.project_id)
    j. Run risk propagation scoped to this project.
    k. Return a full import summary including any per-subsidiary errors.

    Partial-success behaviour
    -------------------------
    Individual subsidiary failures are collected in ``errors`` and do not
    abort the import — successfully parsed subsidiaries are always written.
    If Exhibit 21 is not found, the Company node is still created and
    ``subsidiaries_found=0`` is returned with an explanation in ``errors``.
    """
    cik = body.cik.strip()
    errors: list[str] = []

    # a. Verify the project exists
    with db.get_session() as session:
        project = Neo4jService(session).get_project(project_uid)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_uid}' not found.",
        )

    async with EdgarService() as svc:

        # b. Fetch company metadata from EDGAR
        try:
            company_data = await svc.get_company_submissions(cik)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        if not company_data:
            raise HTTPException(
                status_code=404,
                detail=f"CIK '{cik}' not found on EDGAR.",
            )

        # c. Update the project node with EDGAR company details
        with db.get_session() as session:
            Neo4jService(session).update_project_metadata(
                uid=project_uid,
                name=company_data["name"],
                cik=company_data["cik"],
                ticker=company_data["tickers"][0] if company_data["tickers"] else None,
                industry=company_data.get("sic_description"),
                sic_code=company_data.get("sic"),
            )

        # d. Create (or reuse) the :Company node
        company_node = _upsert_company_node(company_data, project_uid)

        # e. Find the most recent 10-K
        try:
            latest_10k = await svc.find_latest_10k(cik)
        except RuntimeError as exc:
            errors.append(f"Could not fetch 10-K filings: {exc}")
            latest_10k = None

        if latest_10k is None:
            errors.append(
                "No 10-K filings found on EDGAR — "
                "company node created without subsidiaries."
            )
            return ImportResponse(
                company=company_node,
                subsidiaries_found=0,
                subsidiaries_imported=0,
                filing_date=None,
                errors=errors,
            )

        filing_date = latest_10k["filing_date"]
        accession   = latest_10k["accession_number"]

        # f. Locate Exhibit 21 URL
        try:
            ex21_url = await svc.find_exhibit_21_url(cik, accession)
        except RuntimeError as exc:
            errors.append(f"Error locating Exhibit 21: {exc}")
            ex21_url = None

        if ex21_url is None:
            errors.append(
                f"Exhibit 21 not found in 10-K filed {filing_date}. "
                "Company node created without subsidiaries."
            )
            return ImportResponse(
                company=company_node,
                subsidiaries_found=0,
                subsidiaries_imported=0,
                filing_date=filing_date,
                errors=errors,
            )

        # g. Fetch Exhibit 21 HTML
        try:
            ex21_html = await svc.fetch_exhibit_21_html(ex21_url)
        except RuntimeError as exc:
            errors.append(f"Could not fetch Exhibit 21 HTML: {exc}")
            return ImportResponse(
                company=company_node,
                subsidiaries_found=0,
                subsidiaries_imported=0,
                filing_date=filing_date,
                errors=errors,
            )

        # h. Parse subsidiaries
        try:
            parsed_subs = parse_exhibit_21(ex21_html)
        except Exception as exc:
            errors.append(f"Exhibit 21 parse error: {exc}")
            parsed_subs = []

        subsidiaries_found = len(parsed_subs)

        # i. Write Subsidiary nodes + edges
        imported_count = 0
        for sub in parsed_subs:
            try:
                _create_subsidiary_node(
                    company_uid=company_node.uid,
                    sub=sub,
                    parent_name=company_data["name"],
                    project_uid=project_uid,
                )
                imported_count += 1
            except Exception as exc:
                errors.append(f"Failed to import '{sub.get('name', '?')}': {exc}")

    # j. Risk propagation (outside the EdgarService context — pure Neo4j work)
    try:
        with db.get_session() as session:
            RiskEngine(session).propagate_risk(project_uid=project_uid)
    except Exception as exc:
        errors.append(f"Risk propagation warning: {exc}")

    return ImportResponse(
        company=company_node,
        subsidiaries_found=subsidiaries_found,
        subsidiaries_imported=imported_count,
        filing_date=filing_date,
        errors=errors,
    )


# ---------------------------------------------------------------------------
# 3. Company detail
# ---------------------------------------------------------------------------


@router.get("/company/{cik}", response_model=EdgarCompanyDetail)
async def get_company(cik: str):
    """
    Company profile from the EDGAR submissions JSON.

    Returns company metadata (name, tickers, SIC) plus the five most recent
    10-K and 8-K filings.  Useful for inspecting what EDGAR has before
    triggering a full import.
    """
    async with EdgarService() as svc:
        try:
            company = await svc.get_company(cik)
            if not company:
                raise HTTPException(
                    status_code=404,
                    detail=f"CIK '{cik}' not found on EDGAR.",
                )
            tenk = await svc.get_10k_filings(cik)
        except HTTPException:
            raise
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    recent_8k = [
        EdgarFiling(
            form=f["form"],
            date=f["date"],
            accession_number=f["accession_number"],
            primary_document_url=f["primary_document_url"],
        )
        for f in company["recent_filings"]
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
# 4. Acquisition history (8-K Item 2.01)
# ---------------------------------------------------------------------------


@router.get("/acquisitions/{cik}", response_model=list[EdgarAcquisition])
async def get_acquisitions(cik: str):
    """
    Return 8-K Item 2.01 (Completion of Acquisition) filings for a company.

    Each entry is enriched with target name, date, and deal value parsed
    from the filing text on a best-effort basis.  Informational only —
    use POST /api/edgar/import/{project_uid} to write data to Neo4j.
    """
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
                    html   = await svc.fetch_exhibit_21_html(doc_url)
                    parsed = parse_8k_acquisition(html)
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
# Private helpers — Neo4j writes
# (all raw Cypher is in Neo4jService; helpers here only coordinate calls)
# ---------------------------------------------------------------------------


def _upsert_company_node(company_data: dict, project_uid: str) -> NodeResponse:
    """
    Return an existing :Company node for this CIK inside the project,
    or create a new one and link it with BELONGS_TO.

    Deduplication prevents duplicate company nodes when the same CIK is
    imported more than once into the same project.
    """
    cik    = company_data["cik"]
    name   = company_data["name"]
    ticker = (company_data.get("tickers") or [""])[0]

    with db.get_session() as session:
        svc = Neo4jService(session)

        existing = svc.find_company_by_cik(cik, project_uid)
        if existing:
            return existing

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


def _create_subsidiary_node(
    company_uid: str,
    sub: dict,
    parent_name: str,
    project_uid: str,
) -> None:
    """
    Create a :Subsidiary node, create the [:ACQUIRED] edge from the parent
    :Company, and wire both to the project via [:BELONGS_TO].

    The BELONGS_TO edge is created automatically by Neo4jService.create_node
    when project_id is set on the NodeCreate payload.
    """
    with db.get_session() as session:
        svc = Neo4jService(session)

        is_active = sub.get("is_active", True)
        sub_node = svc.create_node(NodeCreate(
            label=sub["name"],
            type=NodeType.subsidiary,
            risk=RiskLevel.low,
            details=(
                f"Subsidiary of {parent_name}. "
                f"Jurisdiction: {sub.get('jurisdiction', 'Unknown')}."
                + ("" if is_active else " Marked inactive in Exhibit 21.")
            ),
            metadata={
                "jurisdiction": sub.get("jurisdiction", ""),
                "is_active":    is_active,
                "source":       "edgar_exhibit_21",
            },
            project_id=project_uid,
        ))

        svc.create_edge(EdgeCreate(
            source_uid=company_uid,
            target_uid=sub_node.uid,
            type=EdgeType.acquired,
            properties={"source": "edgar_exhibit_21"},
        ))
