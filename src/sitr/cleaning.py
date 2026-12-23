"""Post-OCR Markdown cleaning utilities for Sitr (سِتر)."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

# Match standalone HTML image placeholder comments (e.g. `<!-- image -->`).
_IMAGE_PLACEHOLDER_RE = re.compile(r"^\s*<!--\s*image\s*-->\s*$", re.IGNORECASE)

# Match Arabic/Western digits.
_DIGITS = r"[0-9\u0660-\u0669]+"

# Generic standalone page-number / footer furniture lines (no org-specific strings).
_PAGE_NUMBER_LINE_RE = re.compile(
    rf"""^\s*(?:
        (?:رقم\s+الصفحة|الصفحة|صفحة)\s*[:\-–—]?\s*{_DIGITS}(?:\s*(?:من|/|\\)\s*{_DIGITS})?
        | {_DIGITS}\s+من\s+{_DIGITS}
        | (?:page|pg\.?|p\.?)\s*[:\-–—]?\s*{_DIGITS}(?:\s*(?:of|/)\s*{_DIGITS})?
        | [-–—]\s*{_DIGITS}\s*[-–—]
    )\s*$""",
    re.IGNORECASE | re.VERBOSE,
)

# Cell-level check for fake footer tables (empty, blank underscores/dots/dashes, or page number).
_BLANK_CELL_RE = re.compile(r"^[\s_\-.·…:]*$")

# Markdown table separator row (e.g. `| --- | :---: |`).
_TABLE_SEP_ROW_RE = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$")

# Markdown horizontal rules.
_HORIZONTAL_RULE_RE = re.compile(r"^\s*[-*_]{3,}\s*$")

# Markdown heading prefix (e.g. `## `).
_HEADING_PREFIX_RE = re.compile(r"^\s*#{1,6}\s*")

# Any Unicode letter or digit (Latin, Arabic, Western/Arabic-Indic numerals, etc.).
_HAS_ALNUM_RE = re.compile(r"[^\W_]", re.UNICODE)

# Standalone non-contract watermark / test-stamp banners commonly emitted by OCR.
_STANDALONE_WATERMARK_RE = re.compile(
    r"""^\s*(?:#{1,6}\s*)?(?:
        .*?\bSYNTHETIC\s+(?:AGREEMENT|OCR\s+TEST)\b.*?\bNO\s+LEGAL\s+EFFECT\b.*?
        | .*?\bTEST\s+FIXTURE\b.*?\bNOT\s+FOR\s+SIGNATURE\b.*?
        | SPECIMEN[\s\-–—·/]+NOT\s+VALID[\s\-–—·/]*
    )\s*$""",
    re.IGNORECASE | re.VERBOSE,
)

# Trailing/leading punctuation noise to ignore when normalizing repeated watermarks.
_EDGE_PUNCT_RE = re.compile(r"^[\s\-–—·/|\\]+|[\s\-–—·/|\\]+$")

# Orphan lines consisting solely of Arabic diacritics and/or whitespace.
_ORPHAN_DIACRITIC_LINE_RE = re.compile(r"^[\s\u064B-\u065F\u0670]+$")

# Tatweel (kashida) between Arabic letters.
_TATWEEL_IN_WORD_RE = re.compile(r"(?<=[\u0621-\u064A])\u0640+(?=[\u0621-\u064A])")

# Arabic diacritics for repeat-key normalization only.
_ARABIC_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]+")

_WHITESPACE_RE = re.compile(r"\s+")
_EXCESS_BLANK_LINES_RE = re.compile(r"\n{3,}")


def _split_table_cells(line: str) -> list[str]:
    """Split a Markdown pipe-table row into stripped cell strings."""
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _is_furniture_table_row(line: str) -> bool:
    """Return True if a Markdown table row contains only page-number or blank footer cells."""
    if "|" not in line:
        return False
    if _TABLE_SEP_ROW_RE.match(line):
        return False
    cells = _split_table_cells(line)
    if not cells:
        return False
    has_page_num = False
    for cell in cells:
        if _BLANK_CELL_RE.match(cell):
            continue
        if _PAGE_NUMBER_LINE_RE.match(cell):
            has_page_num = True
            continue
        return False
    return has_page_num


def _is_eligible_for_repeat_check(line: str) -> bool:
    """Return True if a line is a candidate for repeated header/footer/watermark detection."""
    stripped = line.strip()
    if not stripped:
        return False
    if len(stripped) < 3 or len(stripped) > 100:
        return False
    # Never treat Markdown structural lines or field labels as watermarks/headers.
    if stripped.startswith(("#", ">", "```", "- ", "* ", "+ ")):
        return False
    if "|" in stripped:
        return False
    if stripped.endswith(":") or stripped.endswith("："):
        return False
    if _HORIZONTAL_RULE_RE.match(stripped):
        return False
    return True


def _repeat_key(line: str) -> str:
    """Normalize a line strictly for counting repeated page furniture."""
    key = _ARABIC_DIACRITICS_RE.sub("", line)
    key = _EDGE_PUNCT_RE.sub("", key)
    return _WHITESPACE_RE.sub(" ", key).strip().casefold()


def _is_scanner_noise_line(line: str) -> bool:
    """Return True for punctuation/symbol-only scanner artifacts like `## —)(` or `-)(`.

    Preserves valid Markdown horizontal rules (`---`, `***`, `___`), pipe-table rows,
    fenced code delimiters, and any line containing at least one letter or digit.
    """
    stripped = line.strip()
    if not stripped:
        return False
    if "|" in stripped or stripped.startswith("```"):
        return False
    if _HORIZONTAL_RULE_RE.match(stripped):
        return False
    body = _HEADING_PREFIX_RE.sub("", stripped).strip()
    if not body:
        return True
    return _HAS_ALNUM_RE.search(body) is None


def _is_standalone_watermark_line(line: str) -> bool:
    """Return True for unambiguous non-contract watermark/specimen banner lines."""
    stripped = line.strip()
    if not stripped or "|" in stripped:
        return False
    return _STANDALONE_WATERMARK_RE.match(stripped) is not None


def _strip_fake_footer_tables(lines: list[str]) -> list[str]:
    """Remove fake single-row Markdown tables consisting only of page-number/blank cells."""
    result: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if "|" in line and not _TABLE_SEP_ROW_RE.match(line):
            # Gather contiguous pipe-table block.
            j = i
            while j < n and "|" in lines[j] and lines[j].strip():
                j += 1
            block = lines[i:j]
            data_rows = [row for row in block if not _TABLE_SEP_ROW_RE.match(row)]
            if len(data_rows) == 1 and _is_furniture_table_row(data_rows[0]):
                i = j
                continue
            result.extend(block)
            i = j
            continue
        result.append(line)
        i += 1
    return result


def clean_extracted_markdown(
    text: str,
    *,
    strip_image_placeholders: bool = True,
    strip_page_furniture: bool = True,
    strip_scanner_noise: bool = True,
    strip_watermarks: bool = True,
    normalize_arabic: bool = True,
) -> str:
    """Clean OCR-extracted Markdown without altering dates or document semantics.

    Official Saudi/Arabic Hijri dates in ``YYYY/MM/DD`` format are preserved verbatim
    and are never reversed.
    """
    if not text:
        return ""

    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")

    if normalize_arabic:
        cleaned = unicodedata.normalize("NFC", cleaned)

    lines = cleaned.split("\n")

    if strip_image_placeholders:
        lines = [line for line in lines if not _IMAGE_PLACEHOLDER_RE.match(line)]

    if strip_scanner_noise:
        in_code_fence = False
        denoised_lines: list[str] = []
        for line in lines:
            if line.strip().startswith("```"):
                in_code_fence = not in_code_fence
                denoised_lines.append(line)
                continue
            if not in_code_fence:
                if _is_scanner_noise_line(line):
                    continue
                if "&amp;" in line:
                    line = line.replace("&amp;", "&")
            denoised_lines.append(line)
        lines = denoised_lines

    if strip_watermarks:
        lines = [line for line in lines if not _is_standalone_watermark_line(line)]

    if strip_page_furniture:
        lines = _strip_fake_footer_tables(lines)
        lines = [line for line in lines if not _PAGE_NUMBER_LINE_RE.match(line)]

        counts: Counter[str] = Counter()
        for line in lines:
            if _is_eligible_for_repeat_check(line):
                counts[_repeat_key(line)] += 1
        repeated_keys = {key for key, count in counts.items() if count >= 3}
        if repeated_keys:
            lines = [
                line
                for line in lines
                if not (
                    _is_eligible_for_repeat_check(line)
                    and _repeat_key(line) in repeated_keys
                )
            ]

    if normalize_arabic:
        normalized_lines: list[str] = []
        for line in lines:
            if line and _ORPHAN_DIACRITIC_LINE_RE.match(line) and line.strip():
                continue
            line = _TATWEEL_IN_WORD_RE.sub("", line)
            normalized_lines.append(line)
        lines = normalized_lines

    result = "\n".join(lines)
    result = _EXCESS_BLANK_LINES_RE.sub("\n\n", result)
    return result.strip()
