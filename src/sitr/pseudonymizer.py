"""Consistent placeholder pseudonymization and post-redaction leak scanning."""

from __future__ import annotations

import re
import unicodedata

from sitr.schemas import CandidateSpan, Decision, EntityType

# Short, human-readable token prefixes per entity type.
_TOKEN_PREFIX: dict[EntityType, str] = {
    EntityType.AMOUNT: "AMOUNT",
    EntityType.VERBAL_AMOUNT: "AMOUNT",
    EntityType.PERCENTAGE: "PERCENT",
    EntityType.PARTY_NAME: "PARTY",
    EntityType.PERSON: "PERSON",
    EntityType.IBAN: "IBAN",
    EntityType.BANK_ACCOUNT: "BANK_ACCOUNT",
    EntityType.PHONE: "PHONE",
    EntityType.EMAIL: "EMAIL",
    EntityType.ID_NUMBER: "ID",
    EntityType.COMMERCIAL_REG: "CR",
    EntityType.DATE: "DATE",
    EntityType.ADDRESS: "ADDRESS",
    EntityType.CONTRACT_ID: "CONTRACT_ID",
    EntityType.SECRET: "SECRET",
    EntityType.OTHER: "REDACTED",
}

_WHITESPACE_RE = re.compile(r"\s+")
_ARABIC_DIACRITICS_TATWEEL_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]+")
_ARABIC_CHAR_MAP = str.maketrans("أإآةى", "اااهي")


def _normalize_value(text: str) -> str:
    """Normalize Arabic variants, diacritics, whitespace, and casing for mapping & leak detection."""
    normalized = unicodedata.normalize("NFC", text)
    normalized = _ARABIC_DIACRITICS_TATWEEL_RE.sub("", normalized)
    normalized = normalized.translate(_ARABIC_CHAR_MAP)
    return _WHITESPACE_RE.sub(" ", normalized).strip().casefold()


def pseudonymize(
    raw_markdown: str,
    spans: list[CandidateSpan],
) -> tuple[str, dict[str, str], list[str]]:
    """Replace all spans whose effective decision is REDACT with consistent tokens.

    Returns:
        (redacted_markdown, mapping, leak_warnings)
        where ``mapping`` maps ``token -> original_text`` (e.g. ``"[PARTY_1]": "شركة النور"``).
    """
    redact_spans = [
        span
        for span in spans
        if span.effective_decision() == Decision.REDACT
        and 0 <= span.start < span.end <= len(raw_markdown)
    ]

    # Sort deterministically by start ascending to assign stable token numbers.
    redact_spans_asc = sorted(redact_spans, key=lambda s: (s.start, -(s.end - s.start)))

    # Deduplicate overlapping spans before replacing (keep higher confidence / longer span).
    non_overlapping: list[CandidateSpan] = []
    for span in redact_spans_asc:
        if non_overlapping and span.start < non_overlapping[-1].end:
            prev = non_overlapping[-1]
            # Prefer higher confidence, then longer span.
            if (span.confidence, span.end - span.start) > (
                prev.confidence,
                prev.end - prev.start,
            ):
                non_overlapping[-1] = span
            continue
        non_overlapping.append(span)

    # Build consistent mapping keyed by (token_prefix, normalized_text).
    counters: dict[str, int] = {}
    value_to_token: dict[tuple[str, str], str] = {}
    mapping: dict[str, str] = {}
    span_tokens: list[tuple[CandidateSpan, str]] = []

    for span in non_overlapping:
        eff_type = span.effective_entity_type()
        prefix = _TOKEN_PREFIX.get(eff_type, "REDACTED")
        raw_text = raw_markdown[span.start : span.end]
        key = (prefix, _normalize_value(raw_text))
        if key not in value_to_token:
            idx = counters.get(prefix, 0) + 1
            counters[prefix] = idx
            token = f"[{prefix}_{idx}]"
            value_to_token[key] = token
            mapping[token] = raw_text.strip()
        span_tokens.append((span, value_to_token[key]))

    # Replace from end-to-start so earlier character offsets remain valid.
    redacted = raw_markdown
    for span, token in sorted(span_tokens, key=lambda item: item[0].start, reverse=True):
        redacted = redacted[: span.start] + token + redacted[span.end :]

    leak_warnings = run_leak_scan(redacted, mapping)
    return redacted, mapping, leak_warnings


def run_leak_scan(redacted_markdown: str, mapping: dict[str, str]) -> list[str]:
    """Verify none of the redacted raw values remain anywhere in redacted_markdown."""
    warnings: list[str] = []
    normalized_doc = _normalize_value(redacted_markdown)

    seen_values: set[str] = set()
    for token, original in mapping.items():
        norm_val = _normalize_value(original)
        if len(norm_val) < 4 or norm_val in seen_values:
            continue
        seen_values.add(norm_val)
        if norm_val in normalized_doc:
            warnings.append(
                f"Potential leak: value redacted as {token} ('{original}') still appears in output."
            )

    return warnings
