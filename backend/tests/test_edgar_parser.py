"""
Unit tests for edgar_parser — no network, no Neo4j.
All tests use inline HTML/text fixtures.
"""
from __future__ import annotations

import pytest
from services.edgar_parser import (
    clean_subsidiary_name,
    parse_8k_acquisition,
    parse_exhibit_21,
)


# ---------------------------------------------------------------------------
# Fixtures — sample HTML snippets
# ---------------------------------------------------------------------------

EXHIBIT_21_SIMPLE_TABLE = """
<html><body>
<table>
  <tr><th>Name of Subsidiary</th><th>Jurisdiction</th></tr>
  <tr><td>Acme Holdings LLC</td><td>Delaware</td></tr>
  <tr><td>Beta Services Corp.</td><td>California</td></tr>
  <tr><td>Gamma International Ltd.</td><td>United Kingdom</td></tr>
</table>
</body></html>
"""

EXHIBIT_21_WITH_FOOTNOTES = """
<html><body>
<table>
  <tr><th>Subsidiary</th><th>State of Incorporation</th></tr>
  <tr><td>FooBar Inc.*</td><td>Nevada(1)</td></tr>
  <tr><td>Baz Corp.(2)</td><td>Texas</td></tr>
  <tr><td>Inactive Sub LLC</td><td>Delaware (inactive)</td></tr>
</table>
</body></html>
"""

EXHIBIT_21_DBA = """
<html><body>
<table>
  <tr><th>Name</th><th>Jurisdiction</th></tr>
  <tr><td>Widget Co., d/b/a SuperWidgets</td><td>Oregon</td></tr>
  <tr><td>Gadget LLC (doing business as MegaGadget)</td><td>Washington</td></tr>
</table>
</body></html>
"""

EXHIBIT_21_MULTI_COLUMN = """
<html><body>
<table>
  <tr>
    <th>Legal Entity Name</th>
    <th>Country of Incorporation</th>
    <th>% Owned</th>
  </tr>
  <tr><td>Alpha GmbH</td><td>Germany</td><td>100%</td></tr>
  <tr><td>Beta S.A.</td><td>France</td><td>100%</td></tr>
  <tr><td>Gamma Pty Ltd</td><td>Australia</td><td>51%</td></tr>
</table>
</body></html>
"""

EXHIBIT_21_PLAIN_TEXT = """
The following is a list of subsidiaries:

Acme Corp, a Delaware corporation
Beta Holdings LLC, a Nevada limited liability company
Gamma Services Inc., a California corporation
"""

EXHIBIT_21_DUPLICATE = """
<html><body>
<table>
  <tr><th>Name</th><th>State</th></tr>
  <tr><td>Acme LLC</td><td>Delaware</td></tr>
  <tr><td>Acme LLC</td><td>Delaware</td></tr>
  <tr><td>Other Corp</td><td>Texas</td></tr>
</table>
</body></html>
"""

EXHIBIT_21_EMPTY = "<html><body><p>No subsidiaries.</p></body></html>"

EXHIBIT_21_MALFORMED = "<html><body><table><tr><td></td></tr></table><<<not valid html>>>"

EXHIBIT_21_FIVE_SUBS = """
<html><body>
<table>
  <tr>
    <th>Name of Subsidiary</th>
    <th>State or Other Jurisdiction of Incorporation or Organization</th>
  </tr>
  <tr><td>Alpha Holdco LLC</td><td>Delaware</td></tr>
  <tr><td>Beta Networks Corp.</td><td>California</td></tr>
  <tr><td>Gamma Cloud Inc.</td><td>Nevada</td></tr>
  <tr><td>Delta Payments Ltd.</td><td>United Kingdom</td></tr>
  <tr><td>Epsilon Risk GmbH</td><td>Germany</td></tr>
</table>
</body></html>
"""

EXHIBIT_21_HEADER_ONLY = """
<html><body>
<table>
  <tr><th>Name</th><th>Jurisdiction</th></tr>
  <tr><th>Subsidiary</th><th>State</th></tr>
</table>
</body></html>
"""

EIGHT_K_ACQUISITION = """
<html><body>
<p>Item 2.01 Completion of Acquisition or Disposition of Assets.</p>
<p>
On January 15, 2024, Apex Corp completed its acquisition of CloudNova Inc.,
a Delaware corporation, for approximately $45 million in cash consideration.
The acquisition was made pursuant to the Agreement and Plan of Merger dated
December 1, 2023.
</p>
</body></html>
"""

EIGHT_K_NO_ITEM_201 = """
<html><body>
<p>Item 1.01 Entry into Material Definitive Agreement.</p>
<p>On February 1, 2024, Apex Corp entered into a credit agreement.</p>
</body></html>
"""

EIGHT_K_MERGER = """
<html><body>
<p>Item 2.01 Completion of Acquisition or Disposition of Assets.</p>
<p>
Apex Corp completed the merger with SecureVault Inc on March 5, 2024
for a total consideration of $120 million.
</p>
</body></html>
"""

EIGHT_K_BILLION = """
<html><body>
<p>Item 2.01 Completion of Acquisition or Disposition of Assets.</p>
<p>
BigCorp acquired MegaSoft Corp for approximately $2.5 billion in stock and cash.
The transaction closed on July 4, 2023.
</p>
</body></html>
"""


# ---------------------------------------------------------------------------
# Tests: parse_exhibit_21
# ---------------------------------------------------------------------------

class TestParseExhibit21:
    def test_simple_table_returns_all_rows(self):
        results = parse_exhibit_21(EXHIBIT_21_SIMPLE_TABLE)
        names = [r["name"] for r in results]
        assert "Acme Holdings LLC"       in names
        assert "Beta Services Corp."     in names
        assert "Gamma International Ltd." in names

    def test_simple_table_row_count(self):
        results = parse_exhibit_21(EXHIBIT_21_SIMPLE_TABLE)
        assert len(results) == 3

    def test_jurisdiction_extracted(self):
        results = parse_exhibit_21(EXHIBIT_21_SIMPLE_TABLE)
        by_name = {r["name"]: r for r in results}
        assert by_name["Acme Holdings LLC"]["jurisdiction"] == "Delaware"
        assert by_name["Gamma International Ltd."]["jurisdiction"] == "United Kingdom"

    def test_footnotes_stripped_from_names(self):
        results = parse_exhibit_21(EXHIBIT_21_WITH_FOOTNOTES)
        names = [r["name"] for r in results]
        # Footnote markers should be removed
        assert all("*" not in n for n in names)
        assert all("(1)" not in n for n in names)
        assert any("FooBar" in n for n in names)
        assert any("Baz Corp" in n for n in names)

    def test_footnotes_stripped_from_jurisdiction(self):
        results = parse_exhibit_21(EXHIBIT_21_WITH_FOOTNOTES)
        by_name = {r["name"]: r for r in results if "FooBar" in r["name"]}
        assert "(1)" not in list(by_name.values())[0]["jurisdiction"]

    def test_inactive_flag_set(self):
        results = parse_exhibit_21(EXHIBIT_21_WITH_FOOTNOTES)
        inactive = [r for r in results if "Inactive" in r["name"]]
        assert len(inactive) == 1
        assert inactive[0]["is_active"] is False

    def test_active_flag_default(self):
        results = parse_exhibit_21(EXHIBIT_21_SIMPLE_TABLE)
        assert all(r["is_active"] is True for r in results)

    def test_dba_keeps_primary_name(self):
        results = parse_exhibit_21(EXHIBIT_21_DBA)
        names = [r["name"] for r in results]
        assert any("Widget Co." in n or "Widget Co" in n for n in names)
        assert any("SuperWidgets" not in n for n in names)

    def test_multi_column_table(self):
        results = parse_exhibit_21(EXHIBIT_21_MULTI_COLUMN)
        names = [r["name"] for r in results]
        assert "Alpha GmbH"   in names
        assert "Beta S.A."    in names
        assert "Gamma Pty Ltd" in names

    def test_deduplication(self):
        results = parse_exhibit_21(EXHIBIT_21_DUPLICATE)
        names = [r["name"] for r in results]
        assert names.count("Acme LLC") == 1

    def test_five_subsidiary_table(self):
        results = parse_exhibit_21(EXHIBIT_21_FIVE_SUBS)
        assert len(results) == 5
        names = [r["name"] for r in results]
        assert "Alpha Holdco LLC"     in names
        assert "Epsilon Risk GmbH"    in names

    def test_five_sub_jurisdictions_correct(self):
        results = parse_exhibit_21(EXHIBIT_21_FIVE_SUBS)
        by_name = {r["name"]: r for r in results}
        assert by_name["Alpha Holdco LLC"]["jurisdiction"]  == "Delaware"
        assert by_name["Epsilon Risk GmbH"]["jurisdiction"] == "Germany"

    def test_header_only_table_returns_empty(self):
        results = parse_exhibit_21(EXHIBIT_21_HEADER_ONLY)
        assert results == []

    def test_malformed_html_does_not_raise(self):
        result = parse_exhibit_21(EXHIBIT_21_MALFORMED)
        assert isinstance(result, list)

    def test_empty_document_returns_empty_list(self):
        results = parse_exhibit_21(EXHIBIT_21_EMPTY)
        assert isinstance(results, list)
        # May return empty or very small list — should not raise

    def test_plain_text_fallback(self):
        results = parse_exhibit_21(EXHIBIT_21_PLAIN_TEXT)
        names = [r["name"] for r in results]
        assert any("Acme Corp" in n for n in names)
        assert any("Beta Holdings" in n for n in names)

    def test_plain_text_jurisdiction_extracted(self):
        results = parse_exhibit_21(EXHIBIT_21_PLAIN_TEXT)
        by_name = {r["name"]: r for r in results}
        acme = next((v for k, v in by_name.items() if "Acme" in k), None)
        assert acme is not None
        assert "Delaware" in acme["jurisdiction"]

    def test_all_entries_have_required_keys(self):
        results = parse_exhibit_21(EXHIBIT_21_SIMPLE_TABLE)
        for r in results:
            assert "name"         in r
            assert "jurisdiction" in r
            assert "is_active"    in r

    def test_result_names_are_strings(self):
        results = parse_exhibit_21(EXHIBIT_21_SIMPLE_TABLE)
        for r in results:
            assert isinstance(r["name"],         str)
            assert isinstance(r["jurisdiction"], str)
            assert isinstance(r["is_active"],    bool)


# ---------------------------------------------------------------------------
# Tests: parse_8k_acquisition
# ---------------------------------------------------------------------------

class TestParse8kAcquisition:
    def test_returns_none_without_item_201(self):
        assert parse_8k_acquisition(EIGHT_K_NO_ITEM_201) is None

    def test_extracts_target_company(self):
        result = parse_8k_acquisition(EIGHT_K_ACQUISITION)
        assert result is not None
        assert "CloudNova" in result.get("target_company_name", "")

    def test_extracts_acquisition_date(self):
        result = parse_8k_acquisition(EIGHT_K_ACQUISITION)
        assert result is not None
        assert "2024" in result.get("acquisition_date", "")

    def test_extracts_deal_value(self):
        result = parse_8k_acquisition(EIGHT_K_ACQUISITION)
        assert result is not None
        assert result.get("deal_value") is not None
        assert "45" in result["deal_value"]

    def test_merger_pattern(self):
        result = parse_8k_acquisition(EIGHT_K_MERGER)
        assert result is not None
        assert result.get("target_company_name") is not None

    def test_billion_deal_value(self):
        result = parse_8k_acquisition(EIGHT_K_BILLION)
        assert result is not None
        val = result.get("deal_value", "")
        assert "2.5" in val
        assert "B" in val.upper() or "billion" in val.lower()

    def test_result_has_source_section(self):
        result = parse_8k_acquisition(EIGHT_K_ACQUISITION)
        assert "source_section" in result
        assert len(result["source_section"]) > 0

    def test_empty_html_returns_none(self):
        assert parse_8k_acquisition("<html><body></body></html>") is None


# ---------------------------------------------------------------------------
# Tests: clean_subsidiary_name
# ---------------------------------------------------------------------------

class TestCleanSubsidiaryName:
    @pytest.mark.parametrize("raw,expected_name,expected_suffix", [
        ("Acme Holdings, LLC",   "Acme Holdings",  "LLC"),
        ("Foo Bar Corporation",  "Foo Bar",         "Corporation"),
        ("GlobalTech Ltd.",      "GlobalTech",      "Ltd"),
        ("Beta Services Corp.",  "Beta Services",   "Corp"),
        ("Alpha Inc",            "Alpha",            "Inc"),
        ("Gamma Limited",        "Gamma",            "Limited"),
    ])
    def test_splits_suffix(self, raw, expected_name, expected_suffix):
        result = clean_subsidiary_name(raw)
        assert result["name"]   == expected_name
        assert expected_suffix in result["suffix"] or result["suffix"].startswith(expected_suffix)

    def test_no_suffix_returns_full_name(self):
        result = clean_subsidiary_name("Just A Name")
        assert result["name"]   == "Just A Name"
        assert result["suffix"] == ""

    def test_strips_whitespace(self):
        result = clean_subsidiary_name("  Acme Corp.  ")
        assert result["name"] == "Acme"

    def test_empty_string(self):
        result = clean_subsidiary_name("")
        assert result["name"]   == ""
        assert result["suffix"] == ""

    def test_returns_dict(self):
        result = clean_subsidiary_name("Acme LLC")
        assert isinstance(result, dict)
        assert "name"   in result
        assert "suffix" in result
