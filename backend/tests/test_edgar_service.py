"""
Unit tests for EdgarService.

All HTTP calls are intercepted with unittest.mock — no real network traffic.
Tests validate:
  - CIK/accession number helpers (pure functions)
  - search_companies: result shape, deduplication, 404 handling
  - get_company: structure, ZIP of filing arrays, 404 handling
  - Rate limiting: asyncio.sleep(0.12) is called on every request
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from services.edgar_service import (
    EdgarService,
    _accession_path,
    _pad_cik,
)


# ---------------------------------------------------------------------------
# Pure-function helpers — no mocking needed
# ---------------------------------------------------------------------------

class TestPadCik:
    def test_short_cik_gets_zero_padded(self):
        assert _pad_cik("320193") == "0000320193"

    def test_integer_input_accepted(self):
        assert _pad_cik(320193) == "0000320193"

    def test_cik_1_pads_to_ten_digits(self):
        assert _pad_cik("1") == "0000000001"

    def test_already_10_digit_cik_unchanged(self):
        assert _pad_cik("0000320193") == "0000320193"

    def test_strips_surrounding_whitespace(self):
        assert _pad_cik("  789019  ") == "0000789019"

    def test_output_always_10_chars(self):
        for raw in ("1", "999", "12345", "9999999999"):
            assert len(_pad_cik(raw)) == 10


class TestAccessionPath:
    def test_removes_dashes(self):
        assert _accession_path("0001234567-24-000001") == "000123456724000001"

    def test_no_dashes_passthrough(self):
        assert _accession_path("000123456724000001") == "000123456724000001"

    def test_multiple_segments(self):
        assert _accession_path("0000320193-23-000106") == "000032019323000106"


# ---------------------------------------------------------------------------
# Helpers shared across HTTP-mocking tests
# ---------------------------------------------------------------------------

def _ok_response(payload: dict) -> MagicMock:
    """Build a mock httpx.Response that returns payload from .json()."""
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = 200
    resp.json.return_value = payload
    resp.raise_for_status = MagicMock()   # no-op
    return resp


def _error_response(status: int) -> MagicMock:
    """Build a mock httpx.Response that raises HTTPStatusError on raise_for_status."""
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status
    resp.raise_for_status = MagicMock(
        side_effect=httpx.HTTPStatusError(
            f"HTTP {status}", request=MagicMock(), response=resp
        )
    )
    return resp


# Canned EDGAR search payload (matches efts.sec.gov LATEST/search-index format)
_SEARCH_PAYLOAD = {
    "hits": {
        "hits": [
            {
                "_source": {
                    "entity_id":     "320193",
                    "entity_name":   "Apple Inc.",
                    "display_names": ["Apple Inc."],
                    "ticker":        "AAPL",
                    "category":      "Electronic Computers",
                }
            },
            {
                "_source": {
                    "entity_id":     "789019",
                    "entity_name":   "Microsoft Corporation",
                    "display_names": ["Microsoft Corporation"],
                    "ticker":        "MSFT",
                    "category":      "Services-Prepackaged Software",
                }
            },
        ]
    }
}

# Canned EDGAR submissions payload (matches data.sec.gov/submissions/CIK*.json)
_COMPANY_PAYLOAD = {
    "name":           "Apple Inc.",
    "cik":            "320193",
    "tickers":        ["AAPL"],
    "sic":            "3571",
    "sicDescription": "Electronic Computers",
    "filings": {
        "recent": {
            "form":            ["10-K", "8-K",  "10-Q"],
            "filingDate":      ["2023-11-03", "2023-11-02", "2023-11-01"],
            "accessionNumber": [
                "0000320193-23-000106",
                "0000320193-23-000105",
                "0000320193-23-000104",
            ],
            "primaryDocument": [
                "0000320193-23-000106-index.htm",
                "",
                "",
            ],
        }
    },
}


# ---------------------------------------------------------------------------
# search_companies
# ---------------------------------------------------------------------------

class TestSearchCompanies:
    async def test_returns_list(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_SEARCH_PAYLOAD))
                results = await svc.search_companies("Apple")
        assert isinstance(results, list)

    async def test_returns_correct_count(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_SEARCH_PAYLOAD))
                results = await svc.search_companies("Apple")
        assert len(results) == 2

    async def test_result_contains_required_fields(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_SEARCH_PAYLOAD))
                results = await svc.search_companies("Apple")
        first = results[0]
        assert "company_name"    in first
        assert "cik"             in first
        assert "ticker"          in first
        assert "sic_description" in first

    async def test_cik_is_zero_padded_in_result(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_SEARCH_PAYLOAD))
                results = await svc.search_companies("Apple")
        ciks = [r["cik"] for r in results]
        assert all(len(c) == 10 for c in ciks)
        assert "0000320193" in ciks

    async def test_deduplicates_same_cik(self):
        dup_payload = {
            "hits": {
                "hits": [
                    {"_source": {"entity_id": "320193", "entity_name": "Apple", "ticker": "", "category": ""}},
                    {"_source": {"entity_id": "320193", "entity_name": "Apple", "ticker": "", "category": ""}},
                ]
            }
        }
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(dup_payload))
                results = await svc.search_companies("Apple")
        assert len(results) == 1

    async def test_returns_empty_list_on_404(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_error_response(404))
                results = await svc.search_companies("nonexistent")
        assert results == []

    async def test_raises_runtime_error_on_502(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_error_response(502))
                with pytest.raises(RuntimeError):
                    await svc.search_companies("Apple")

    async def test_rate_limiting_sleep_called(self):
        with patch("services.edgar_service.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_SEARCH_PAYLOAD))
                await svc.search_companies("Apple")
        mock_sleep.assert_called_once_with(0.12)

    async def test_caps_at_10_results(self):
        many_hits = [
            {"_source": {"entity_id": str(i), "entity_name": f"Co {i}", "ticker": "", "category": ""}}
            for i in range(1, 20)
        ]
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response({"hits": {"hits": many_hits}}))
                results = await svc.search_companies("Co")
        assert len(results) <= 10


# ---------------------------------------------------------------------------
# get_company
# ---------------------------------------------------------------------------

class TestGetCompany:
    async def test_returns_dict_with_name(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_COMPANY_PAYLOAD))
                result = await svc.get_company("320193")
        assert result["name"] == "Apple Inc."

    async def test_cik_is_zero_padded_in_result(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_COMPANY_PAYLOAD))
                result = await svc.get_company("320193")
        assert result["cik"] == "0000320193"

    async def test_returns_tickers_list(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_COMPANY_PAYLOAD))
                result = await svc.get_company("320193")
        assert result["tickers"] == ["AAPL"]

    async def test_sic_description_mapped(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_COMPANY_PAYLOAD))
                result = await svc.get_company("320193")
        assert result["sic_description"] == "Electronic Computers"

    async def test_recent_filings_list_present(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_COMPANY_PAYLOAD))
                result = await svc.get_company("320193")
        assert "recent_filings" in result
        assert isinstance(result["recent_filings"], list)

    async def test_zips_filing_arrays_into_dicts(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_COMPANY_PAYLOAD))
                result = await svc.get_company("320193")
        filings = result["recent_filings"]
        assert len(filings) == 3
        first = filings[0]
        assert first["form"]             == "10-K"
        assert first["date"]             == "2023-11-03"
        assert first["accession_number"] == "0000320193-23-000106"

    async def test_primary_document_url_built_for_existing_doc(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_COMPANY_PAYLOAD))
                result = await svc.get_company("320193")
        first = result["recent_filings"][0]
        assert first["primary_document_url"] is not None
        assert "sec.gov" in first["primary_document_url"]

    async def test_primary_document_url_none_for_empty_doc(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_COMPANY_PAYLOAD))
                result = await svc.get_company("320193")
        # Second filing has empty primaryDocument
        assert result["recent_filings"][1]["primary_document_url"] is None

    async def test_returns_empty_dict_on_404(self):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_error_response(404))
                result = await svc.get_company("0000000000")
        assert result == {}

    async def test_rate_limiting_sleep_called(self):
        with patch("services.edgar_service.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            async with EdgarService() as svc:
                svc._client = AsyncMock()
                svc._client.get = AsyncMock(return_value=_ok_response(_COMPANY_PAYLOAD))
                await svc.get_company("320193")
        mock_sleep.assert_called_once_with(0.12)


# ---------------------------------------------------------------------------
# Context manager protocol
# ---------------------------------------------------------------------------

class TestContextManager:
    async def test_raises_if_used_without_context_manager(self):
        svc = EdgarService()
        with pytest.raises(RuntimeError, match="context manager"):
            await svc._get("https://example.com")

    async def test_client_closed_after_exit(self):
        async with EdgarService() as svc:
            client = svc._client
        # After __aexit__ the client reference is cleared
        assert svc._client is None
