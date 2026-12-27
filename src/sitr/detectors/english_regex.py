"""High-precision English structured detector with checksum validators.

Zero-ML, zero-dependency companion to ``arabic_regex``: it owns the
*structured* English surface (phones in US/UK formats, IBANs, cards, SSNs,
passports, routing/EIN/NINO in context, postcodes, magnitude and verbal
amounts, unambiguous textual dates) plus a small set of high-precision
contextual name patterns (titles, ``represented/signed by``, company legal
suffixes). Bare free-text names/addresses remain the job of neural NER
(privacy_filter / gliner / presidio) — rules must not guess them.

Checksum policy (security-first):
- IBAN: mod-97 valid -> auto-redact confidence; checksum failure -> still
  emitted at REVIEW-band confidence (a corrupted IBAN is likely a real
  IBAN misread by OCR, so silence would be the unsafe outcome).
- Cards: Luhn valid -> high confidence; grouped card shapes that fail Luhn
  -> REVIEW band; bare digit strings are emitted only when Luhn passes.
- SSN: format + SSA range rules (area 001-899 excl. 666, group 01-99,
  serial 0001-9999); range-invalid dashed numbers are skipped as non-SSN.
"""

from __future__ import annotations

import re
from typing import Callable

from sitr.detectors.base import Detector, RawSpan, deduplicate_spans
from sitr.schemas import EntityType

# ---------------------------------------------------------------------------
# Validators
# ---------------------------------------------------------------------------

_IBAN_LENGTHS: dict[str, int] = {
    "SA": 24, "AE": 23, "QA": 29, "KW": 30, "BH": 22, "OM": 23, "JO": 30,
    "EG": 29, "GB": 22, "DE": 22, "FR": 27, "NL": 18, "CH": 21, "ES": 24,
    "IT": 27, "BE": 16, "SE": 24, "NO": 15, "DK": 18, "FI": 18, "AT": 20,
    "PL": 28, "TR": 26, "IL": 23,
}


def _iban_numeric_mod97(value: str) -> int:
    rearranged = value[4:] + value[:4]
    remainder = 0
    for ch in rearranged:
        if ch.isdigit():
            digits = ch
        else:
            digits = str(ord(ch) - 55)
        for d in digits:
            remainder = (remainder * 10 + int(d)) % 97
    return remainder


def iban_checksum_valid(text: str) -> bool:
    """True iff ``text`` is a mod-97-valid IBAN for a known country/length."""
    compact = re.sub(r"\s+", "", text).upper()
    if len(compact) < 15 or len(compact) > 34 or not compact[:2].isalpha() or not compact[2:4].isdigit():
        return False
    country = compact[:2]
    expected = _IBAN_LENGTHS.get(country)
    if expected is not None and len(compact) != expected:
        return False
    return _iban_numeric_mod97(compact) == 1


def luhn_valid(digits: str) -> bool:
    """Standard Luhn checksum over a digit string (13–19 digits)."""
    nums = [int(c) for c in digits if c.isdigit()]
    if not 13 <= len(nums) <= 19:
        return False
    total = 0
    for i, n in enumerate(reversed(nums)):
        if i % 2 == 1:
            n = n * 2 - 9 if n * 2 > 9 else n * 2
        total += n
    return total % 10 == 0


def ssn_valid(text: str) -> bool:
    """SSA format/range rules for a dashed SSN specimen."""
    m = re.fullmatch(r"(\d{3})-(\d{2})-(\d{4})", text.strip())
    if not m:
        return False
    area, group, serial = (int(g) for g in m.groups())
    return 1 <= area <= 899 and area != 666 and 1 <= group <= 99 and 1 <= serial <= 9999


def _iban_confidence(match_text: str) -> float | None:
    compact = re.sub(r"\s+", "", match_text).upper()
    if compact[:2] not in _IBAN_LENGTHS and len(compact) > 34:
        return None
    return 0.97 if iban_checksum_valid(compact) else 0.40


def _card_confidence(match_text: str) -> float | None:
    digits = re.sub(r"\D", "", match_text)
    grouped = any(sep in match_text for sep in (" ", "-"))
    if luhn_valid(digits):
        return 0.92
    return 0.45 if grouped else None


def _ssn_confidence(match_text: str) -> float | None:
    return 0.92 if ssn_valid(match_text) else None


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

_MONTHS = (
    r"January|February|March|April|May|June|July|August|September|October|November|December"
    r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec"
)
_EN_UNITS = r"one|two|three|four|five|six|seven|eight|nine"
_EN_TEENS = r"ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
_EN_TENS = r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_EN_MAGNITUDE = r"hundred|thousand|million|billion"
_EN_NUMTOKEN = rf"(?:{_EN_UNITS}|{_EN_TEENS}|(?:{_EN_TENS})(?:[- ](?:{_EN_UNITS}))?|{_EN_MAGNITUDE})"
_EN_CURRENCY = (
    r"(?:US\s+dollars?|dollars?|euros?|pounds?|riyals?|dirhams?|USD|EUR|GBP|SAR|AED|QAR|KWD)"
)
_EN_CCY_CODE = r"USD|EUR|GBP|SAR|AED|QAR|KWD|BHD|OMR|CHF|CAD|AUD"
_AMOUNT_NUM = r"\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?"

# (name, regex, entity_type, base_confidence, group, reason, validator)
_Pattern = tuple[str, re.Pattern[str], EntityType, float, int, str, Callable[[str], float | None] | None]
_PATTERNS: list[_Pattern] = [
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        EntityType.EMAIL, 0.98, 0, "Email address pattern", None,
    ),
    (
        "iban",
        re.compile(
            r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,4})?\b"
            r"|\b[A-Z]{2}\d{2}[A-Z0-9]{14,30}\b",
            re.IGNORECASE,
        ),
        EntityType.IBAN, 0.97, 0, "IBAN (mod-97 checked; invalid goes to REVIEW)", _iban_confidence,
    ),
    (
        "card_grouped",
        re.compile(r"\b(?:\d{4}[ -]){3}\d{4}\b|\b\d{4}[ ]\d{6}[ ]\d{5}\b"),
        EntityType.BANK_ACCOUNT, 0.92, 0, "Payment card (Luhn checked)", _card_confidence,
    ),
    (
        "card_contiguous",
        re.compile(r"\b\d{15,16}\b"),
        EntityType.BANK_ACCOUNT, 0.88, 0, "Contiguous card candidate (Luhn checked)", _card_confidence,
    ),
    (
        "ssn",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        EntityType.ID_NUMBER, 0.92, 0, "US SSN (SSA ranges checked)", _ssn_confidence,
    ),
    (
        "routing_number",
        re.compile(r"(?i)\bRouting\s*(?:Number|No\.?|#)?\s*[:#]?\s*(\d{9})\b"),
        EntityType.BANK_ACCOUNT, 0.88, 1, "Bank routing number in context",
        None,
    ),
    (
        "ein_tax_id",
        re.compile(r"(?i)\b(?:EIN|Tax\s*ID(?:\s*Number)?)\s*[:#]?\s*(\d{2}-\d{7})\b"),
        EntityType.ID_NUMBER, 0.90, 1, "US EIN / Tax ID in context", None,
    ),
    (
        "passport",
        re.compile(
            r"(?i)\bPassport\s*(?:No\.?|Number|#)?\s*[:#]?\s*([A-Z]{1,2}\d{6,8}|\d{9})\b"
        ),
        EntityType.ID_NUMBER, 0.90, 1, "Passport number in context", None,
    ),
    (
        "uk_nino",
        re.compile(
            r"(?i)\bNational\s*Insurance(?:\s*Number)?\s*[:#]?\s*([A-Z]{2}\d{6}[A-D])\b"
        ),
        EntityType.ID_NUMBER, 0.90, 1, "UK National Insurance number in context", None,
    ),
    (
        "phone_us",
        re.compile(r"(?<!\d)(?:\+1[\s-]?)?(?:\(\d{3}\)\s?|\d{3}[\s-])\d{3}[\s-]\d{4}(?!\d)"),
        EntityType.PHONE, 0.93, 0, "US phone (formatted)", None,
    ),
    (
        "phone_uk_intl",
        re.compile(r"(?<!\d)\+44[\s-]?\(?\d{2,4}\)?(?:[\s-]\d{3,4}){1,2}(?!\d)"),
        EntityType.PHONE, 0.92, 0, "UK phone (international format)", None,
    ),
    (
        "phone_uk_local",
        re.compile(r"(?<!\d)0\d{2,4}[\s-]\d{3,4}[\s-]\d{3,4}(?!\d)"),
        EntityType.PHONE, 0.90, 0, "UK phone (local format)", None,
    ),
    (
        "phone_intl_generic",
        re.compile(r"(?<!\w)\+\d{1,3}[\s-]?\(?\d{2,4}\)?(?:[\s-]\d{2,4}){1,3}(?!\d)"),
        EntityType.PHONE, 0.90, 0, "International phone (formatted)", None,
    ),
    (
        "amount_symbol_or_code",
        re.compile(
            rf"(?:(?<!\w)(?:[$€£]|{_EN_CCY_CODE})\s*(?:{_AMOUNT_NUM})(?!\d)"
            rf"|(?<!\w)(?:{_AMOUNT_NUM})\s*(?:{_EN_CCY_CODE})(?!\w))",
            re.IGNORECASE,
        ),
        EntityType.AMOUNT, 0.95, 0, "Numeric amount with currency symbol/code", None,
    ),
    (
        "amount_magnitude",
        re.compile(
            rf"(?:(?<!\w)(?:[$€£]|{_EN_CCY_CODE})\s*(?:{_AMOUNT_NUM})\s+(?:million|billion)\b"
            rf"|(?<!\w)(?:{_AMOUNT_NUM})\s+(?:million|billion)(?:\s+(?:dollars?|euros?|pounds?|riyals?|dirhams?))?\b)",
            re.IGNORECASE,
        ),
        EntityType.AMOUNT, 0.96, 0, "Magnitude amount (million/billion)", None,
    ),
    (
        "verbal_amount_en",
        re.compile(
            rf"\b{_EN_NUMTOKEN}(?:\s+{_EN_NUMTOKEN}){{0,7}}?\s+{_EN_CURRENCY}\b",
            re.IGNORECASE,
        ),
        EntityType.VERBAL_AMOUNT, 0.90, 0, "English verbal amount", None,
    ),
    (
        "date_textual_us",
        re.compile(rf"\b(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b", re.IGNORECASE),
        EntityType.DATE, 0.70, 0, "Textual date (month-first)", None,
    ),
    (
        "date_textual_uk",
        re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MONTHS})\.?,?\s+\d{{4}}\b", re.IGNORECASE),
        EntityType.DATE, 0.70, 0, "Textual date (day-first)", None,
    ),
    (
        "date_iso",
        re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b"),
        EntityType.DATE, 0.70, 0, "ISO date", None,
    ),
    (
        "date_numeric_ambiguous",
        re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"),
        EntityType.DATE, 0.55, 0, "Ambiguous numeric date — review (US vs EU order)", None,
    ),
    (
        "uk_postcode",
        re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b"),
        EntityType.ADDRESS, 0.85, 0, "UK postcode", None,
    ),
    (
        "address_us_full",
        re.compile(
            r"\b\d{1,6}\s+[A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*){0,3}\s+"
            r"(?:Street|St\.?|Avenue|Ave\.?|Road|Rd\.?|Boulevard|Blvd\.?|Lane|Ln\.?|Drive|Dr\.?|Court|Ct\.?|Place|Pl\.?)"
            r"\s*,\s*[A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*)?\s*,\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?\b"
        ),
        EntityType.ADDRESS, 0.88, 0, "Full US street address", None,
    ),
    (
        "address_uk_full",
        re.compile(
            r"\b\d{1,6}\s+[A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*){0,3}\s+"
            r"(?:Street|St\.?|Road|Rd\.?|Avenue|Ave\.?|Lane|Square|Sq\.?)"
            r"\s*,\s*[A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*)?\s+"
            r"[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b"
        ),
        EntityType.ADDRESS, 0.88, 0, "Full UK street address", None,
    ),
    (
        "company_suffix",
        re.compile(
            r"\b[A-Z][A-Za-z&']*(?:\s+(?:[A-Z][A-Za-z&']*|&|and)){0,3}\s+"
            r"(?:Inc\.|Corp\.|Corporation|LLC|L\.L\.C\.|Ltd\.?|Limited|PLC|GmbH|Company|Co\.)"
        ),
        EntityType.PARTY_NAME, 0.84, 0, "Organisation with legal-form suffix", None,
    ),
    (
        "person_title",
        re.compile(
            r"\b(?:Dr\.|Mr\.|Mrs\.|Ms\.|Miss|Prof\.|Professor)\s+"
            r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}\b"
        ),
        EntityType.PERSON, 0.88, 0, "Person with title/honorific", None,
    ),
    (
        "person_context",
        re.compile(
            r"\b(?i:represented by|signed by|approved by|contact|attn\.?|attention)\s+"
            r"([A-Z][a-z]+\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"
        ),
        EntityType.PERSON, 0.82, 1, "Person after role/context verb", None,
    ),
    (
        "contract_id_en",
        re.compile(
            r"(?i)\bContract\s*(?:No\.?|Number|ID|#|reference)?\s*[:#]\s*"
            r"([A-Z]{2,}-\d[\w-]*|[A-Z0-9][A-Z0-9\-/]{3,20})\b"
        ),
        EntityType.CONTRACT_ID, 0.88, 1, "Contract reference in context", None,
    ),
]


class EnglishRegexDetector(Detector):
    """Structured English PII detector with checksum validation (CPU, zero deps)."""

    name = "english_regex"

    def detect(self, text: str) -> list[RawSpan]:
        if not text:
            return []

        spans: list[RawSpan] = []
        for pat_name, regex, entity_type, confidence, group_idx, reason, validator in _PATTERNS:
            for match in regex.finditer(text):
                raw = match.group(group_idx)
                if raw is None:
                    continue
                start, end = match.span(group_idx)
                while start < end and text[start] in " \t\r\n*":
                    start += 1
                while end > start and text[end - 1] in " \t\r\n*.,:;-":
                    if text[end - 1] == "." and pat_name == "company_suffix":
                        last_word = text[start : end - 1].split()[-1] if text[start : end - 1].split() else ""
                        if last_word in {"Inc", "Corp", "Ltd", "Co"}:
                            break  # abbreviation dot is part of the legal name
                    end -= 1
                cleaned = text[start:end]
                if len(cleaned) < 2:
                    continue

                span_confidence = confidence
                if validator is not None:
                    validated = validator(cleaned)
                    if validated is None:
                        continue
                    span_confidence = validated

                if pat_name == "verbal_amount_en":
                    lowered = cleaned.lower()
                    has_magnitude = any(
                        w in lowered for w in ("hundred", "thousand", "million", "billion")
                    )
                    if not has_magnitude and len(cleaned.split()) < 3:
                        continue

                spans.append(
                    RawSpan(
                        start=start,
                        end=end,
                        text=cleaned,
                        entity_type=entity_type,
                        source=self.name,
                        confidence=min(max(span_confidence, 0.0), 1.0),
                        reason=reason,
                    )
                )
        return deduplicate_spans(spans)
