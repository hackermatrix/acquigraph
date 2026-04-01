"""
Integration tests for the EDGAR API routes.

Strategy:
  - EdgarService is mocked (async context manager) to avoid real HTTP calls.
  - Neo4j writes are real (same instance as other tests) so we can verify
    that the import pipeline actually persists nodes.
  - A `test_project` fixture creates a project for import tests and
    deletes it (cascading to all member nodes) after each test.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Shared test data
# ---------------------------------------------------------------------------

_TEST_CIK       = "0009876543"    # fake CIK — won't collide with seed data
_TEST_ACCESSION = "0009876543-23-000001"

_FAKE_COMPANY = {
    "name":            "Test Corp",
    "cik":             _TEST_CIK,
    "tickers":         ["TEST"],
    "sic":             "7372",
    "sic_description": "Prepackaged Software",
    "recent_filings":  [],
}

# find_latest_10k returns a single dict (the most recent 10-K), not a list
_FAKE_LATEST_10K = {
    "accession_number":     _TEST_ACCESSION,
    "filing_date":          "2023-11-01",
    "primary_document_url": "https://www.sec.gov/Archives/edgar/data/9876543/test.htm",
}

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
    Example:
        _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=_FAKE_LATEST_10K,
        )
    """
    mock_svc = AsyncMock()
    for name, value in method_returns.items():
        getattr(mock_svc, name).return_value = value

    mock_cm = MagicMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_svc)
    mock_cm.__aexit__  = AsyncMock(return_value=None)

    return MagicMock(return_value=mock_cm)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def test_project(client):
    """
    Create a project for import tests.
    Deleted (with all associated nodes) after each test.
    """
    r = client.post("/api/projects", json={"name": "EDGAR Test Project [PYTEST]"})
    assert r.status_code == 201
    project = r.json()
    yield project
    client.delete(f"/api/projects/{project['uid']}")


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
        assert "name"     in first   # mapped from company_name in EdgarSearchResult
        assert "cik"      in first
        assert "ticker"   in first
        assert "industry" in first   # mapped from sic_description

    def test_company_name_populated(self, client):
        mock_cls = _make_edgar_service(search_companies=_SEARCH_RESULTS)
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.get("/api/edgar/search", params={"q": "Apple"})
        assert r.json()[0]["name"] == "Apple Inc."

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

    def test_edgar_service_error_returns_502(self, client):
        mock_svc = AsyncMock()
        mock_svc.search_companies.side_effect = RuntimeError("EDGAR unavailable")
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_svc)
        mock_cm.__aexit__  = AsyncMock(return_value=None)
        mock_cls = MagicMock(return_value=mock_cm)

        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.get("/api/edgar/search", params={"q": "Apple"})
        assert r.status_code == 502


# ---------------------------------------------------------------------------
# POST /api/edgar/import/{project_uid}
# ---------------------------------------------------------------------------


class TestEdgarImport:
    def test_import_returns_200(self, client, test_project):
        mock_cls = _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=_FAKE_LATEST_10K,
            find_exhibit_21_url=_FAKE_EX21_URL,
            fetch_exhibit_21_html=_EXHIBIT_21_HTML,
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )
        assert r.status_code == 200

    def test_import_creates_three_subsidiaries(self, client, test_project):
        mock_cls = _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=_FAKE_LATEST_10K,
            find_exhibit_21_url=_FAKE_EX21_URL,
            fetch_exhibit_21_html=_EXHIBIT_21_HTML,
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )
        body = r.json()
        assert body["subsidiaries_found"]    == 3
        assert body["subsidiaries_imported"] == 3

    def test_import_response_shape(self, client, test_project):
        mock_cls = _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=_FAKE_LATEST_10K,
            find_exhibit_21_url=_FAKE_EX21_URL,
            fetch_exhibit_21_html=_EXHIBIT_21_HTML,
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )
        body = r.json()
        assert "company"               in body
        assert "subsidiaries_found"    in body
        assert "subsidiaries_imported" in body
        assert "filing_date"           in body
        assert "errors"                in body

    def test_import_company_node_label(self, client, test_project):
        mock_cls = _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=_FAKE_LATEST_10K,
            find_exhibit_21_url=_FAKE_EX21_URL,
            fetch_exhibit_21_html=_EXHIBIT_21_HTML,
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )
        assert r.json()["company"]["label"] == "Test Corp"

    def test_import_filing_date_populated(self, client, test_project):
        mock_cls = _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=_FAKE_LATEST_10K,
            find_exhibit_21_url=_FAKE_EX21_URL,
            fetch_exhibit_21_html=_EXHIBIT_21_HTML,
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )
        assert r.json()["filing_date"] == "2023-11-01"

    def test_import_nodes_persisted_in_neo4j(self, client, test_project):
        """Project graph must contain 1 Company + 3 Subsidiary nodes after import."""
        mock_cls = _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=_FAKE_LATEST_10K,
            find_exhibit_21_url=_FAKE_EX21_URL,
            fetch_exhibit_21_html=_EXHIBIT_21_HTML,
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )

        graph = client.get(f"/api/projects/{test_project['uid']}/graph").json()
        assert len(graph["nodes"]) == 4  # 1 Company + 3 Subsidiaries

    def test_import_no_10k_returns_partial_success(self, client, test_project):
        """Import with no 10-K filing must succeed with 0 subsidiaries and an error message."""
        mock_cls = _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=None,
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )
        assert r.status_code == 200
        body = r.json()
        assert body["subsidiaries_imported"] == 0
        assert len(body["errors"]) > 0

    def test_import_no_exhibit_21_returns_partial_success(self, client, test_project):
        """Import without Exhibit 21 must return the company node with 0 subsidiaries."""
        mock_cls = _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=_FAKE_LATEST_10K,
            find_exhibit_21_url=None,
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )
        assert r.status_code == 200
        assert r.json()["subsidiaries_imported"] == 0

    def test_import_nonexistent_project_returns_404(self, client):
        r = client.post(
            "/api/edgar/import/nonexistent-project-uid",
            json={"cik": _TEST_CIK},
        )
        assert r.status_code == 404

    def test_import_nonexistent_cik_returns_404(self, client, test_project):
        """Empty response from EDGAR (unknown CIK) must return 404."""
        mock_cls = _make_edgar_service(get_company_submissions={})
        with patch("routes.edgar.EdgarService", mock_cls):
            r = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": "0000000000"},
            )
        assert r.status_code == 404

    def test_second_import_same_cik_reuses_company_node(self, client, test_project):
        """Re-importing the same CIK must reuse the existing Company node (dedup)."""
        mock_cls = _make_edgar_service(
            get_company_submissions=_FAKE_COMPANY,
            find_latest_10k=_FAKE_LATEST_10K,
            find_exhibit_21_url=_FAKE_EX21_URL,
            fetch_exhibit_21_html=_EXHIBIT_21_HTML,
        )
        with patch("routes.edgar.EdgarService", mock_cls):
            r1 = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )
            r2 = client.post(
                f"/api/edgar/import/{test_project['uid']}",
                json={"cik": _TEST_CIK},
            )
        assert r1.json()["company"]["uid"] == r2.json()["company"]["uid"]
