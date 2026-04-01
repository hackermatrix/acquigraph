"""
SEC EDGAR service for company and filing lookup.

All methods are async and use a shared httpx.AsyncClient.
Rate limiting: 0.12s between requests (EDGAR fair-use policy).
CIK numbers are always zero-padded to 10 digits.

Usage:
    async with EdgarService() as svc:
        results = await svc.search_companies("Microsoft")
        company  = await svc.get_company("789019")
"""
from __future__ import annotations

import asyncio
import re
from typing import Optional

import httpx

_USER_AGENT   = "AcquiGraph admin@acquigraph.io"
_RATE_LIMIT_S = 0.12   # seconds between requests

# Base URLs
_EFTS_BASE = "https://efts.sec.gov/LATEST"
_DATA_BASE  = "https://data.sec.gov"
_EDGAR_BASE = "https://www.sec.gov/Archives/edgar/data"


def _pad_cik(cik: str | int) -> str:
    """Zero-pad a CIK to 10 digits as required by EDGAR."""
    return str(cik).strip().lstrip("0").zfill(10)


def _accession_path(accession_number: str) -> str:
    """Convert '0001234567-24-000001' → '000123456724000001' (no dashes)."""
    return accession_number.replace("-", "")


class EdgarService:
    """
    Async client for the SEC EDGAR public API.

    Use as an async context manager so the underlying httpx session
    is properly opened and closed:

        async with EdgarService() as svc:
            data = await svc.search_companies("Apex Corp")
    """

    def __init__(self) -> None:
        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self) -> "EdgarService":
        self._client = httpx.AsyncClient(
            headers={
                "User-Agent":      _USER_AGENT,
                "Accept-Encoding": "gzip, deflate",
                "Accept":          "application/json",
            },
            timeout=30.0,
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, *_) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _get(self, url: str, **params) -> httpx.Response:
        """
        Perform a GET with rate limiting.
        Raises httpx.HTTPStatusError on 4xx/5xx (caller decides how to handle).
        """
        if self._client is None:
            raise RuntimeError("EdgarService must be used as an async context manager.")

        await asyncio.sleep(_RATE_LIMIT_S)

        response = await self._client.get(url, params=params or None)
        response.raise_for_status()
        return response

    # ------------------------------------------------------------------
    # 1. Search companies
    # ------------------------------------------------------------------

    async def search_companies(self, query: str) -> list[dict]:
        """
        Full-text search against EDGAR for companies with 10-K filings.

        Returns up to 10 deduplicated results, each containing:
            company_name, cik, ticker, sic_description
        """
        url = f"{_EFTS_BASE}/search-index"
        try:
            resp = await self._get(url, q=f'"{query}"', forms="10-K")
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            raise RuntimeError(f"EDGAR search failed ({exc.response.status_code}): {exc}") from exc
        except Exception as exc:
            raise RuntimeError(f"EDGAR search request error: {exc}") from exc

        hits = data.get("hits", {}).get("hits", [])
        seen_ciks: set[str] = set()
        results: list[dict] = []

        for hit in hits:
            src = hit.get("_source", {})
            cik = str(src.get("entity_id", "")).strip()
            if not cik or cik in seen_ciks:
                continue
            seen_ciks.add(cik)

            results.append({
                "company_name":    src.get("display_names", [src.get("entity_name", "")])[0]
                                   if src.get("display_names") else src.get("entity_name", ""),
                "cik":             _pad_cik(cik),
                "ticker":          src.get("ticker", ""),
                "sic_description": src.get("category", ""),
            })

            if len(results) >= 10:
                break

        return results

    # ------------------------------------------------------------------
    # 2. Get company profile
    # ------------------------------------------------------------------

    async def get_company_submissions(self, cik: str) -> dict:
        """
        Fetch company metadata and recent filings from the EDGAR submissions JSON.

        Alias for get_company() using the canonical spec method name.

        Returns:
            name, cik, tickers, sic, sic_description, recent_filings
        """
        return await self.get_company(cik)

    async def get_company(self, cik: str) -> dict:
        """
        Fetch company metadata and recent filings from submissions JSON.

        Returns:
            name, cik, tickers, sic, sic_description,
            recent_filings (list of dicts with form, date, accession, doc_url)
        """
        padded = _pad_cik(cik)
        url = f"{_DATA_BASE}/submissions/CIK{padded}.json"
        try:
            resp = await self._get(url)
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return {}
            raise RuntimeError(f"EDGAR submissions fetch failed: {exc}") from exc
        except Exception as exc:
            raise RuntimeError(f"EDGAR submissions request error: {exc}") from exc

        tickers = data.get("tickers", [])
        recent  = data.get("filings", {}).get("recent", {})

        # Zip parallel arrays into a list of filing dicts
        forms       = recent.get("form",            [])
        dates       = recent.get("filingDate",      [])
        accessions  = recent.get("accessionNumber", [])
        primary_docs= recent.get("primaryDocument", [])
        cik_raw     = str(data.get("cik", cik))

        recent_filings = [
            {
                "form":             forms[i],
                "date":             dates[i],
                "accession_number": accessions[i],
                "primary_document_url": (
                    f"https://www.sec.gov/Archives/edgar/data/{cik_raw}/"
                    f"{_accession_path(accessions[i])}/{primary_docs[i]}"
                    if primary_docs[i] else None
                ),
            }
            for i in range(len(forms))
        ]

        return {
            "name":            data.get("name", ""),
            "cik":             padded,
            "tickers":         tickers,
            "sic":             data.get("sic", ""),
            "sic_description": data.get("sicDescription", ""),
            "recent_filings":  recent_filings,
        }

    # ------------------------------------------------------------------
    # 3. Find latest 10-K / get all 10-K filings
    # ------------------------------------------------------------------

    async def find_latest_10k(self, cik: str) -> dict | None:
        """
        Return the most recent 10-K or 10-K/A filing for a company.

        Returns a dict with:
            accession_number, filing_date, primary_document_url
        or None if no 10-K exists.
        """
        filings = await self.get_10k_filings(cik)
        return filings[0] if filings else None

    async def get_10k_filings(self, cik: str) -> list[dict]:
        """
        Return all 10-K and 10-K/A filings sorted by date descending.

        Each entry: accession_number, filing_date, primary_document_url
        """
        company = await self.get_company(cik)
        if not company:
            return []

        filings = [
            {
                "accession_number":     f["accession_number"],
                "filing_date":          f["date"],
                "primary_document_url": f["primary_document_url"],
            }
            for f in company["recent_filings"]
            if f["form"] in ("10-K", "10-K/A")
        ]

        return sorted(filings, key=lambda x: x["filing_date"], reverse=True)

    # ------------------------------------------------------------------
    # 4. Get 8-K filings (acquisition disclosures)
    # ------------------------------------------------------------------

    async def get_8k_filings(
        self, cik: str, item_filter: str = "2.01"
    ) -> list[dict]:
        """
        Return 8-K filings, optionally filtered to those mentioning a
        specific item number (default "2.01" = completion of acquisition).

        Each entry: accession_number, filing_date, items, primary_document_url
        """
        padded  = _pad_cik(cik)
        url     = f"{_DATA_BASE}/submissions/CIK{padded}.json"
        try:
            resp = await self._get(url)
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            raise RuntimeError(f"EDGAR 8-K fetch failed: {exc}") from exc
        except Exception as exc:
            raise RuntimeError(f"EDGAR 8-K request error: {exc}") from exc

        recent       = data.get("filings", {}).get("recent", {})
        forms        = recent.get("form",            [])
        dates        = recent.get("filingDate",      [])
        accessions   = recent.get("accessionNumber", [])
        primary_docs = recent.get("primaryDocument", [])
        items_list   = recent.get("items",           [])
        cik_raw      = str(data.get("cik", cik))

        results: list[dict] = []
        for i, form in enumerate(forms):
            if form != "8-K":
                continue
            items_str = items_list[i] if i < len(items_list) else ""
            if item_filter and item_filter not in str(items_str):
                continue
            results.append({
                "accession_number":     accessions[i],
                "filing_date":          dates[i],
                "items":                items_str,
                "primary_document_url": (
                    f"https://www.sec.gov/Archives/edgar/data/{cik_raw}/"
                    f"{_accession_path(accessions[i])}/{primary_docs[i]}"
                    if i < len(primary_docs) and primary_docs[i] else None
                ),
            })

        return sorted(results, key=lambda x: x["filing_date"], reverse=True)

    # ------------------------------------------------------------------
    # 5. Get filing documents (index page)
    # ------------------------------------------------------------------

    async def get_filing_documents(
        self, cik: str, accession_number: str
    ) -> list[dict]:
        """
        Fetch the filing index JSON and return all attached documents.

        Each entry: filename, description, url, type
        """
        cik_raw  = str(int(cik))   # strip leading zeros for the URL path
        acc_path = _accession_path(accession_number)
        url      = (
            f"https://www.sec.gov/cgi-bin/browse-edgar"
            f"?action=getcompany&CIK={cik_raw}"
            f"&type=&dateb=&owner=include&count=1"
        )
        # Use the filing index JSON directly — more reliable than HTML scraping
        index_url = (
            f"https://www.sec.gov/Archives/edgar/data/{cik_raw}/"
            f"{acc_path}/{acc_path}-index.json"
        )
        try:
            resp = await self._get(index_url)
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            raise RuntimeError(f"Filing index fetch failed: {exc}") from exc
        except Exception as exc:
            raise RuntimeError(f"Filing index request error: {exc}") from exc

        directory = data.get("directory", {})
        items     = directory.get("item", [])
        base_url  = f"https://www.sec.gov{directory.get('name', '')}"

        documents: list[dict] = []
        for item in items:
            name = item.get("name", "")
            documents.append({
                "filename":    name,
                "description": item.get("type", ""),
                "url":         f"https://www.sec.gov/Archives/edgar/data/{cik_raw}/{acc_path}/{name}",
                "type":        item.get("type", ""),
            })

        return documents

    # ------------------------------------------------------------------
    # 6. Fetch Exhibit 21 HTML
    # ------------------------------------------------------------------

    async def fetch_exhibit_21_html(self, url: str) -> str:
        """
        Fetch the raw HTML content of an Exhibit 21 document.

        Args:
            url: Full EDGAR URL returned by find_exhibit_21_url().

        Returns:
            Raw HTML string.

        Raises:
            RuntimeError: on 404, 403, timeout, or any HTTP error.
        """
        try:
            resp = await self._get(url)
            return resp.text
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code == 404:
                raise RuntimeError(f"Exhibit 21 document not found (404): {url}") from exc
            if code == 403:
                raise RuntimeError(f"Access denied fetching Exhibit 21 (403): {url}") from exc
            raise RuntimeError(f"HTTP {code} fetching Exhibit 21: {url}") from exc
        except httpx.TimeoutException as exc:
            raise RuntimeError(f"Timeout fetching Exhibit 21: {url}") from exc
        except Exception as exc:
            raise RuntimeError(f"Error fetching Exhibit 21: {exc}") from exc

    # ------------------------------------------------------------------
    # 7. Find Exhibit 21 URL
    # ------------------------------------------------------------------

    async def find_exhibit_21_url(
        self, cik: str, accession_number: str
    ) -> Optional[str]:
        """
        Locate the Exhibit 21 (list of subsidiaries) attachment in a filing.

        Checks document type for "EX-21" and description for "Exhibit 21"
        or "SUBSIDIARIES" (case-insensitive).

        Returns the full EDGAR URL, or None if not found.
        """
        docs = await self.get_filing_documents(cik, accession_number)

        for doc in docs:
            doc_type = doc.get("type",        "").upper()
            desc     = doc.get("description", "").upper()
            filename = doc.get("filename",    "").upper()

            is_ex21 = (
                "EX-21"        in doc_type
                or "EX-21"     in desc
                or "EXHIBIT 21" in desc
                or "SUBSIDIARIES" in desc
                or re.search(r"EX[\-_]?21", filename) is not None
            )
            if is_ex21:
                return doc["url"]

        return None
