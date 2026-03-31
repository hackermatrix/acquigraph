"""
Integration tests for the EDGAR API routes.

Strategy:
  - EdgarService is mocked (async context manager) to avoid real HTTP calls.
  - _fetch_html is mocked to return inline Exhibit 21 HTML.
  - Neo4j writes are real (same instance as other tests) so we can verify
    that the import pipeline actually persists nodes.
  - A cleanup fixture deletes all nodes created with the test CIK after each test.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from database import db

# ---------------------------------------------------------------------------
# Shared test data
# ---------------------------------------------------------------------------

_TEST_CIK       = "0009876543"    # fake CIK — won't collide with seed data
_TEST_ACCESSION = "0009876543-23-000001"

_FAKE_COMPANY = {
    "name":           "Test Corp",
    "cik":            _TEST_CIK,
    "tickers":        ["TEST"],
    "sic":            "7372",
    "sic_description": "Prepackaged Software",
    "recent_filings": [
        {
            "form":                 "10-K",
            "date":                 "2023-11-01",
            "accession_number":     _TEST_ACCESSION,
            "primary_document_url": "https://www.sec.gov/Archives/edgar/data/9876543/test.htm",
        }
    ],
}

_FAKE_10K_FILINGS = [
    {
        "accession_number":     _TEST_ACCESSION,
        "filing_date":          "2023-11-01",
        "primary_document_url": "https://www.sec.gov/Archives/edgar/data/9876543/test.htm",
    }
]

_FAKE_EX21_URL = "https://www.sec.gov/Archives/edgar/data/9876543/ex21.htm"

_EXHIBIT_21_HTML = """
<html><body>
<table>
  <tr><th>Name of Subsidiary</th><th>Jurisdiction</th></tr>
  <tr><td>Test Sub Alpha LLC</td><td>Delaware</td></tr>
  <tr><td>Test Sub Beta Inc.</td><td>Nevada</td></tr>
  <tr><td>Test Sub Gamma Ltd.</td><td>United Kingdom</td></tr>
</table>
</body></html>
"""

_SEARCH_RESULTS = [
    {
        "company_name":    "Apple Inc.",
        "cik":             "0000320193",
        "ticker":          "AAPL",
        "sic_description": "Electronic Computers",
    }
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_edgar_service(**method_returns) -> MagicMock:
    """
    Return a mock class that satisfies `async with EdgarService() as svc:`.

    Keyword arguments become coroutine return values on the mock service object.
    Example: _make_edgar_service(search_companies=[...], get_company={...})
    """
    mock_svc = AsyncMock()
    for name, value in method_returns.items():
        getattr(mock_svc, name).return_value = value

    mock_cm = MagicMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_svc)
    mock_cm.__aexit__ = AsyncMock(return_value=None)

    return MagicMock(return_value=mock_cm)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def cleanup_test_cik():
    """
    Delete all Neo4j nodes whose metadata JSON contains the test CIK string,
    plus the :Project node created for this import.
    Runs after each test that uses this fixture.
    """
    yield
    with db.get_session() as session:
        session.run(
            "MATCH (n) WHERE n.metadata CONTAINS $cik DETACH DELETE n",
            cik=_TEST_CIK,
        )
        session.run(
            "MATCH (p:Project {cik: $cik}) DETACH DELETE p",
            cik=_TEST_CIK,
        )


# ---------------------------------------------------------------------------
# GET /api/edgar/search
# ---------------------------------------------------------------------------

class TestEdgarSearch:
    def test_returns_200_with_results(self, client):
        mock_cls = _make_edgar_service(search_companies=_SEARCH_RESULTS)
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.get("/api/edgar/search", params={"q": "Apple"})
        assert r.status_code == 200

    def test_response_is_list(self, client):
        mock_cls = _make_edgar_service(search_companies=_SEARCH_RESULTS)
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.get("/api/edgar/search", params={"q": "Apple"})
        assert isinstance(r.json(), list)

    def test_result_has_required_fields(self, client):
        mock_cls = _make_edgar_service(search_companies=_SEARCH_RESULTS)
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.get("/api/edgar/search", params={"q": "Apple"})
        first = r.json()[0]
        assert "company_name"    in first
        assert "cik"             in first
        assert "ticker"          in first
        assert "sic_description" in first

    def test_company_name_populated(self, client):
        mock_cls = _make_edgar_service(search_companies=_SEARCH_RESULTS)
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.get("/api/edgar/search", params={"q": "Apple"})
        assert r.json()[0]["company_name"] == "Apple Inc."

    def test_missing_query_returns_422(self, client):
        r = client.get("/api/edgar/search")
        assert r.status_code == 422

    def test_short_query_returns_422(self, client):
        r = client.get("/api/edgar/search", params={"q": "A"})
        assert r.status_code == 422

    def test_empty_results_returns_empty_list(self, client):
        mock_cls = _make_edgar_service(search_companies=[])
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.get("/api/edgar/search", params={"q": "zzznomatch"})
        assert r.status_code == 200
        assert r.json() == []

    def test_edgar_502_returns_502(self, client):
        mock_svc = AsyncMock()
        mock_svc.search_companies.side_effect = RuntimeError("EDGAR unavailable")
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_svc)
        mock_cm.__aexit__ = AsyncMock(return_value=None)
        mock_cls = MagicMock(return_value=mock_cm)

        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.get("/api/edgar/search", params={"q": "Apple"})
        assert r.status_code == 502


# ---------------------------------------------------------------------------
# POST /api/edgar/import/{cik}
# ---------------------------------------------------------------------------

class TestEdgarImport:
    def test_import_returns_200(self, client, cleanup_test_cik):
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=_FAKE_10K_FILINGS,
            find_exhibit_21_url=_FAKE_EX21_URL,
        )
        with (
            patch("routes.edgar.EdgarService", mock_cls),
            patch("routes.edgar._fetch_html", new_callable=AsyncMock, return_value=_EXHIBIT_21_HTML),
        ):
            r = client.post(f"/api/edgar/import/{_TEST_CIK}")
        assert r.status_code == 200

    def test_import_creates_subsidiaries(self, client, cleanup_test_cik):
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=_FAKE_10K_FILINGS,
            find_exhibit_21_url=_FAKE_EX21_URL,
        )
        with (
            patch("routes.edgar.EdgarService", mock_cls),
            patch("routes.edgar._fetch_html", new_callable=AsyncMock, return_value=_EXHIBIT_21_HTML),
        ):
            r = client.post(f"/api/edgar/import/{_TEST_CIK}")
        body = r.json()
        assert body["subsidiaries_created"] == 3

    def test_import_response_shape(self, client, cleanup_test_cik):
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=_FAKE_10K_FILINGS,
            find_exhibit_21_url=_FAKE_EX21_URL,
        )
        with (
            patch("routes.edgar.EdgarService", mock_cls),
            patch("routes.edgar._fetch_html", new_callable=AsyncMock, return_value=_EXHIBIT_21_HTML),
        ):
            r = client.post(f"/api/edgar/import/{_TEST_CIK}")
        body = r.json()
        assert "company_name"         in body
        assert "company_uid"          in body
        assert "cik"                  in body
        assert "subsidiaries_created" in body
        assert "subsidiaries"         in body
        assert "exhibit_21_found"     in body
        assert "warnings"             in body

    def test_import_company_name_matches(self, client, cleanup_test_cik):
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=_FAKE_10K_FILINGS,
            find_exhibit_21_url=_FAKE_EX21_URL,
        )
        with (
            patch("routes.edgar.EdgarService", mock_cls),
            patch("routes.edgar._fetch_html", new_callable=AsyncMock, return_value=_EXHIBIT_21_HTML),
        ):
            r = client.post(f"/api/edgar/import/{_TEST_CIK}")
        assert r.json()["company_name"] == "Test Corp"

    def test_import_subsidiary_list_populated(self, client, cleanup_test_cik):
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=_FAKE_10K_FILINGS,
            find_exhibit_21_url=_FAKE_EX21_URL,
        )
        with (
            patch("routes.edgar.EdgarService", mock_cls),
            patch("routes.edgar._fetch_html", new_callable=AsyncMock, return_value=_EXHIBIT_21_HTML),
        ):
            r = client.post(f"/api/edgar/import/{_TEST_CIK}")
        subs = r.json()["subsidiaries"]
        assert len(subs) == 3
        names = [s["name"] for s in subs]
        assert "Test Sub Alpha LLC" in names

    def test_import_nodes_persisted_in_neo4j(self, client, cleanup_test_cik):
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=_FAKE_10K_FILINGS,
            find_exhibit_21_url=_FAKE_EX21_URL,
        )
        with (
            patch("routes.edgar.EdgarService", mock_cls),
            patch("routes.edgar._fetch_html", new_callable=AsyncMock, return_value=_EXHIBIT_21_HTML),
        ):
            client.post(f"/api/edgar/import/{_TEST_CIK}")

        # Verify nodes actually landed in Neo4j
        with db.get_session() as session:
            result = session.run(
                "MATCH (n) WHERE n.metadata CONTAINS $cik RETURN count(n) AS cnt",
                cik=_TEST_CIK,
            ).single()
        # Company node + 3 subsidiary nodes = 4
        assert result["cnt"] == 4

    def test_import_exhibit_21_found_true(self, client, cleanup_test_cik):
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=_FAKE_10K_FILINGS,
            find_exhibit_21_url=_FAKE_EX21_URL,
        )
        with (
            patch("routes.edgar.EdgarService", mock_cls),
            patch("routes.edgar._fetch_html", new_callable=AsyncMock, return_value=_EXHIBIT_21_HTML),
        ):
            r = client.post(f"/api/edgar/import/{_TEST_CIK}")
        assert r.json()["exhibit_21_found"] is True

    def test_import_no_10k_returns_partial_result(self, client, cleanup_test_cik):
        """When no 10-K exists, import should succeed with 0 subsidiaries."""
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=[],           # no 10-K filings
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(f"/api/edgar/import/{_TEST_CIK}")
        assert r.status_code == 200
        body = r.json()
        assert body["subsidiaries_created"] == 0
        assert body["exhibit_21_found"]     is False
        assert len(body["warnings"]) > 0

    def test_import_no_exhibit_21_returns_partial_result(self, client, cleanup_test_cik):
        """When Exhibit 21 is not found, import returns company node only."""
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=_FAKE_10K_FILINGS,
            find_exhibit_21_url=None,     # no Exhibit 21
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(f"/api/edgar/import/{_TEST_CIK}")
        assert r.status_code == 200
        body = r.json()
        assert body["subsidiaries_created"] == 0
        assert body["exhibit_21_found"]     is False

    def test_import_nonexistent_cik_returns_404(self, client):
        """When EDGAR does not recognise the CIK, the route should 404."""
        mock_cls = _make_edgar_service(get_company={})   # empty → not found
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post("/api/edgar/import/0000000000")
        assert r.status_code == 404

    def test_second_import_same_cik_does_not_duplicate_company(self, client, cleanup_test_cik):
        """Importing the same CIK twice must reuse the existing Company node."""
        mock_cls = _make_edgar_service(
            get_company=_FAKE_COMPANY,
            get_10k_filings=_FAKE_10K_FILINGS,
            find_exhibit_21_url=_FAKE_EX21_URL,
        )
        with (
            patch("routes.edgar.EdgarService", mock_cls),
            patch("routes.edgar._fetch_html", new_callable=AsyncMock, return_value=_EXHIBIT_21_HTML),
        ):
            r1 = client.post(f"/api/edgar/import/{_TEST_CIK}")
            r2 = client.post(f"/api/edgar/import/{_TEST_CIK}")

        assert r1.json()["company_uid"] == r2.json()["company_uid"]
