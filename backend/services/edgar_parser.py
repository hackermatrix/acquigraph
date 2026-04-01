"""
SEC EDGAR filing parser — Exhibit 21 (subsidiary list) and 8-K acquisition notices.

Exhibit 21 formats vary widely across filers:
  - Clean HTML tables with two columns (Name | Jurisdiction)
  - Multi-column tables (Name | State of Inc. | Doing Business As)
  - Plain-text lists: "CompanyName, a Delaware corporation"
  - Nested tables, merged cells, footnote rows

8-K Item 2.01 ("Completion of Acquisition or Disposition") also has no
fixed schema — we use regex heuristics for the most common sentence patterns.
"""
from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup, Tag

# ---------------------------------------------------------------------------
# Legal-suffix patterns for clean_subsidiary_name
# ---------------------------------------------------------------------------

_LEGAL_SUFFIXES = re.compile(
    r"""
    \b(
        L\.?L\.?C\.?      |   # LLC / L.L.C.
        Inc\.?            |
        Corp\.?           |
        Corporation       |
        Ltd\.?            |
        Limited           |
        L\.?P\.?          |   # LP / L.P.
        P\.?L\.?C\.?      |   # PLC
        Co\.?             |
        GmbH              |
        S\.?A\.?          |   # SA / S.A.
        B\.?V\.?          |   # BV
        N\.?V\.?          |   # NV
        A\.?G\.?          |   # AG
        S\.?A\.?R\.?L\.?  |   # SARL
        Pty\.?\s+Ltd\.?   |
        Trust             |
        Foundation
    )\s*$
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Single-cell text that is almost certainly a column header
_HEADER_PATTERNS = re.compile(
    r"^(name|subsidiary|subsidiaries|jurisdiction|state|country|"
    r"incorporated|organization|entity|the following|exhibit\s*21)$",
    re.IGNORECASE,
)

# Multi-word header phrases found in real Exhibit 21 filings
_HEADER_PHRASE_RE = re.compile(
    r"^(name\s+of|state\s+or|jurisdiction\s+of|country\s+of|"
    r"legal\s+entity|place\s+of|percentage|%\s+owned|ownership)",
    re.IGNORECASE,
)

# Footnote markers to strip from cell text
_FOOTNOTE_RE = re.compile(r"[\*†‡§¶]|\(\d+\)|\[\d+\]")

# Inactive/dormant markers
_INACTIVE_RE = re.compile(r"\b(inactive|dormant|dissolved|wound[\s-]up)\b", re.IGNORECASE)

# DBA pattern: "FooBar, d/b/a Baz" or "FooBar (doing business as Baz)"
_DBA_RE = re.compile(
    r"\s*[,\(]?\s*(?:d/?b/?a\.?|doing business as)\s*[,\):]?\s*",
    re.IGNORECASE,
)

# US-state extraction from plain-text descriptions
_PLAIN_TEXT_RE = re.compile(
    r"^(.+?),?\s+a\s+(.+?)\s+(?:corporation|llc|company|limited|partnership)",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# 1. parse_exhibit_21
# ---------------------------------------------------------------------------

def parse_exhibit_21(html_content: str) -> list[dict]:
    """
    Parse an Exhibit 21 HTML filing into a list of subsidiary dicts.

    Each returned dict has:
        name         str   — cleaned subsidiary name
        jurisdiction str   — state/country of incorporation
        is_active    bool  — False if filing marks the entity inactive/dormant

    Strategy:
      1. Try to find HTML tables and parse them row-by-row.
      2. If no usable table is found, fall back to plain-text heuristics.
      3. Deduplicate by normalized (lowercase, stripped) name.

    Examples of real Exhibit 21 table headers encountered in the wild:
        "Name of Subsidiary | State or Other Jurisdiction of Incorporation"
        "Subsidiary | Jurisdiction of Organization"
        "Legal Entity Name | Country of Incorporation | % Owned"
    """
    soup = BeautifulSoup(html_content, "lxml")

    # Remove script/style noise
    for tag in soup(["script", "style"]):
        tag.decompose()

    results: list[dict] = []
    seen: set[str] = set()

    tables = soup.find_all("table")
    parsed_from_table = False

    for table in tables:
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue

        for row in rows:
            cells = row.find_all(["td", "th"])
            if len(cells) < 1:
                continue

            texts = [_clean_cell(c) for c in cells]
            if not texts[0]:
                continue

            # Skip pure-header rows
            if _is_header_row(texts):
                continue

            name_raw  = texts[0]
            juris_raw = texts[-1] if len(texts) > 1 else ""

            entry = _build_entry(name_raw, juris_raw)
            if entry is None:
                continue

            key = entry["name"].lower()
            if key and key not in seen:
                seen.add(key)
                results.append(entry)
                parsed_from_table = True

    # Fallback: plain-text parsing when no tables found
    if not parsed_from_table:
        results = _parse_plain_text(soup.get_text(separator="\n"), seen)

    return results


# ---------------------------------------------------------------------------
# 2. parse_8k_acquisition
# ---------------------------------------------------------------------------

def parse_8k_acquisition(html_content: str) -> Optional[dict]:
    """
    Extract acquisition details from an 8-K filing's Item 2.01 section.

    Looks for the most common sentence patterns filed by public companies:
        "completed its acquisition of Acme Corp"
        "acquired Acme Corp, a Delaware corporation"
        "completed the merger with Acme Corp"
        "for approximately $1.2 billion"
        "for a total consideration of $500 million"
        "on January 15, 2024"

    Returns a dict with any or all of:
        target_company_name  str | None
        acquisition_date     str | None
        deal_value           str | None
        deal_value_raw       str | None   (original matched text)
        source_section       str          (the paragraph matched in)

    Returns None if Item 2.01 cannot be located in the document.
    """
    soup = BeautifulSoup(html_content, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text(separator=" ")
    text = re.sub(r"\s+", " ", text)

    # Locate Item 2.01 section
    item_match = re.search(
        r"Item\s+2\.01[^.]*?\.",
        text,
        re.IGNORECASE,
    )
    if not item_match:
        return None

    # Take up to 2000 chars after the item header as the relevant section
    section_start = item_match.start()
    section = text[section_start: section_start + 2000]

    result: dict = {"source_section": section[:300].strip()}

    # --- Target company name ---
    company_patterns = [
        r"(?:acquisition of|acquired|merger with|purchase of)\s+([A-Z][^,\.]+?)(?:,|\.|a\s+\w+\s+corporation|Inc|LLC|Corp)",
        r"(?:acquisition of|acquired|merger with)\s+\"?([A-Z][^\"]+?)\"?\s*(?:,|\(|Inc|LLC|Corp|\bfor\b)",
    ]
    for pat in company_patterns:
        m = re.search(pat, section, re.IGNORECASE)
        if m:
            result["target_company_name"] = m.group(1).strip()
            break

    # --- Deal value ---
    value_patterns = [
        r"(?:approximately|total(?:\s+consideration)?(?:\s+of)?|for)\s+\$\s*([\d,\.]+\s*(?:billion|million|thousand)?)",
        r"\$\s*([\d,\.]+\s*(?:billion|million|thousand))",
    ]
    for pat in value_patterns:
        m = re.search(pat, section, re.IGNORECASE)
        if m:
            result["deal_value_raw"] = m.group(0).strip()
            result["deal_value"]     = _normalise_deal_value(m.group(1))
            break

    # --- Acquisition date ---
    date_patterns = [
        r"(?:on|closed on|completed on|effective)\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})",
        r"(?:on|closed on|completed on|effective)\s+(\w+\s+\d{1,2},\s+\d{4})",
        r"\b(\d{1,2}/\d{1,2}/\d{4})\b",
        r"\b(\d{4}-\d{2}-\d{2})\b",
    ]
    for pat in date_patterns:
        m = re.search(pat, section, re.IGNORECASE)
        if m:
            result["acquisition_date"] = m.group(1).strip()
            break

    return result


# ---------------------------------------------------------------------------
# 3. clean_company_name
# ---------------------------------------------------------------------------

# Encoding-garbled characters produced by Latin-1 → UTF-8 mojibake
_ENCODING_FIXES: list[tuple[str, str]] = [
    ("â€™", "'"),   # right single quote
    ("â€œ", '"'),   # left double quote
    ("â€\x9d", '"'),# right double quote
    ("â€\x93", "\u2013"),   # en dash
    ("â€\x94", "\u2014"),   # em dash
    ("Ã©", "\u00e9"),   # é
    ("Ã¨", "\u00e8"),   # è
    ("Ã ", "\u00e0"),   # à
    ("Ã¢", "\u00e2"),   # â
    ("Ã®", "\u00ee"),   # î
    ("Ã´", "\u00f4"),   # ô
    ("Ã»", "\u00fb"),   # û
    ("Ã§", "\u00e7"),   # ç
    ("Ã¼", "\u00fc"),   # ü
    ("Ã¶", "\u00f6"),   # ö
    ("Ã¤", "\u00e4"),   # ä
    ("Ã±", "\u00f1"),   # ñ
    ("\u00a0", " "),  # non-breaking space
    ("\u2019", "'"),  # right single quotation mark
    ("\u2018", "'"),  # left single quotation mark
    ("\u201c", '"'),  # left double quotation mark
    ("\u201d", '"'),  # right double quotation mark
    ("\u2013", "-"),  # en dash
    ("\u2014", "-"),  # em dash
]


def clean_company_name(raw: str) -> str:
    """
    Normalize a raw company/subsidiary name string.

    Steps applied in order:
      1. Fix common encoding mojibake (Ã©, â€™, \\xa0, Unicode quotes, dashes).
      2. Normalize all whitespace runs (tabs, newlines, non-breaking spaces) to a
         single ASCII space.
      3. Strip leading/trailing whitespace.
      4. Remove trailing punctuation characters: . , ; : — but preserve
         abbreviation dots inside the string (e.g., "Corp." is kept).

    Examples:
        "  Acme Holdings, LLC\\n"     → "Acme Holdings, LLC"
        "GlobalTech Ã©diteur S.A."   → "GlobalTech éditeur S.A."
        "Foo Barâ€™s Inc.,"          → "Foo Bar's Inc."
        "Widget Co.\\t"              → "Widget Co."

    Args:
        raw: Raw text from an Exhibit 21 table cell or plain-text line.

    Returns:
        Cleaned, normalized company name string.
    """
    s = raw

    # Step 1 — fix encoding mojibake (multi-char sequences first)
    for bad, good in _ENCODING_FIXES:
        s = s.replace(bad, good)

    # Step 2 — normalize whitespace
    s = re.sub(r"[\t\r\n\f\v]+", " ", s)
    s = re.sub(r" {2,}", " ", s)

    # Step 3 — strip edges
    s = s.strip()

    # Step 4 — remove trailing punctuation that isn't part of an abbreviation.
    # An abbreviation ends with a letter before the dot: "Inc." vs "Inc.,"
    # Strip commas, semicolons, colons unconditionally; strip a trailing period
    # only when it is preceded by another punctuation char or whitespace.
    s = re.sub(r"[,;:]+$", "", s)
    s = re.sub(r"(?<=[,;:\s])\.+$", "", s)
    s = s.strip()

    return s


# ---------------------------------------------------------------------------
# 4. clean_subsidiary_name
# ---------------------------------------------------------------------------

def clean_subsidiary_name(raw: str) -> dict:
    """
    Normalise a subsidiary name, separating the legal suffix.

    Returns:
        { "name": str, "suffix": str }  — suffix is "" if none found

    Examples:
        "Acme Holdings, LLC"   → {"name": "Acme Holdings",    "suffix": "LLC"}
        "Foo Bar Corporation"  → {"name": "Foo Bar",           "suffix": "Corporation"}
        "GlobalTech Ltd."      → {"name": "GlobalTech",        "suffix": "Ltd."}
        "Just A Name"          → {"name": "Just A Name",        "suffix": ""}
    """
    s = raw.strip()
    # Strip trailing comma/period before checking suffix
    s = re.sub(r"[,\.]+$", "", s).strip()

    m = _LEGAL_SUFFIXES.search(s)
    if m:
        suffix = m.group(0).strip().rstrip(".,")
        name   = s[: m.start()].strip().rstrip(",").strip()
        return {"name": name, "suffix": suffix}

    return {"name": s, "suffix": ""}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _clean_cell(cell: Tag) -> str:
    """Extract text from a table cell, stripping footnotes and whitespace."""
    text = cell.get_text(separator=" ")
    text = _FOOTNOTE_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _is_header_row(texts: list[str]) -> bool:
    """Return True if every non-empty cell looks like a column header."""
    non_empty = [t for t in texts if t]
    if not non_empty:
        return True
    return all(
        _HEADER_PATTERNS.match(t) or _HEADER_PHRASE_RE.match(t)
        for t in non_empty
    )


def _build_entry(name_raw: str, juris_raw: str) -> Optional[dict]:
    """
    Build a subsidiary dict from raw cell text.
    Returns None if the name is clearly not a real subsidiary.
    """
    # Handle DBA — keep only the primary name
    name_raw = _DBA_RE.split(name_raw)[0].strip()

    # Strip footnotes and trailing punctuation
    # Strip commas but NOT periods — periods are significant in "Corp.", "S.A.", etc.
    name_raw  = _FOOTNOTE_RE.sub("", name_raw).strip().strip(",")
    juris_raw = _FOOTNOTE_RE.sub("", juris_raw).strip().strip(",")

    # Normalize encoding and whitespace
    name_raw  = clean_company_name(name_raw)
    juris_raw = clean_company_name(juris_raw)

    if not name_raw or len(name_raw) < 2:
        return None

    # Skip rows that are headers slipping through
    if _HEADER_PATTERNS.match(name_raw):
        return None

    # Detect inactive
    is_active = not bool(_INACTIVE_RE.search(name_raw) or _INACTIVE_RE.search(juris_raw))

    return {
        "name":         name_raw,
        "jurisdiction": juris_raw,
        "is_active":    is_active,
    }


def _parse_plain_text(text: str, seen: set[str]) -> list[dict]:
    """
    Fallback plain-text parser for Exhibit 21s that contain no HTML tables.

    Handles patterns like:
        "Acme Corp, a Delaware corporation"
        "Acme Corp\tDelaware"
        "Acme Corp - Delaware"
    """
    results: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or len(line) < 3:
            continue
        if _HEADER_PATTERNS.match(line):
            continue

        # Pattern: "Name, a [Jurisdiction] corporation/LLC/..."
        m = _PLAIN_TEXT_RE.match(line)
        if m:
            name_raw  = m.group(1).strip()
            juris_raw = m.group(2).strip()
        else:
            # Try tab or " - " separation
            parts = re.split(r"\t|\s{3,}|\s+-\s+", line, maxsplit=1)
            name_raw  = parts[0].strip()
            juris_raw = parts[1].strip() if len(parts) > 1 else ""

        entry = _build_entry(name_raw, juris_raw)
        if entry is None:
            continue

        key = entry["name"].lower()
        if key and key not in seen:
            seen.add(key)
            results.append(entry)

    return results


def _normalise_deal_value(raw: str) -> Optional[str]:
    """Normalise a matched deal value string to a readable form."""
    raw = raw.strip().lower()
    raw = re.sub(r"\s+", " ", raw)
    # e.g. "1.2 billion" → "$1.2B", "500 million" → "$500M"
    raw = re.sub(r"(\d[\d,\.]*)\s*billion",  lambda m: f"${m.group(1)}B", raw, flags=re.IGNORECASE)
    raw = re.sub(r"(\d[\d,\.]*)\s*million",  lambda m: f"${m.group(1)}M", raw, flags=re.IGNORECASE)
    raw = re.sub(r"(\d[\d,\.]*)\s*thousand", lambda m: f"${m.group(1)}K", raw, flags=re.IGNORECASE)
    return raw if raw else None
