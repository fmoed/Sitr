"""Tests for the structured English detector (validators + patterns) and its
golden-set ablation against the locked test split."""

from __future__ import annotations

from pathlib import Path

from sitr.config import SitrSettings
from sitr.detectors import build_detectors
from sitr.detectors.english_regex import (
    EnglishRegexDetector,
    iban_checksum_valid,
    luhn_valid,
    ssn_valid,
)
from sitr.evaluation import load_golden_cases, run_detection_eval
from sitr.schemas import EntityType

REPO_ROOT = Path(__file__).resolve().parents[1]


def _detect(text: str):
    return EnglishRegexDetector().detect(text)


def _by_type(spans, entity_type: EntityType):
    return [s for s in spans if s.entity_type == entity_type]


class TestValidators:
    def test_iban_mod97(self) -> None:
        assert iban_checksum_valid("GB29 NWBK 6016 1331 9268 19") is True
        assert iban_checksum_valid("DE89370400440532013000") is True
        assert iban_checksum_valid("SA4420000001234567891234") is True
        # One digit mutated -> checksum must fail.
        assert iban_checksum_valid("GB29 NWBK 6016 1331 9268 18") is False
        assert iban_checksum_valid("not-an-iban") is False

    def test_luhn(self) -> None:
        assert luhn_valid("4111111111111111") is True
        assert luhn_valid("378282246310005") is True
        assert luhn_valid("4111111111111112") is False
        assert luhn_valid("123") is False

    def test_ssn_ranges(self) -> None:
        assert ssn_valid("123-45-6789") is True
        assert ssn_valid("666-45-6789") is False  # excluded area
        assert ssn_valid("900-45-6789") is False  # ITIN range, not SSN
        assert ssn_valid("123-00-6789") is False  # group 00
        assert ssn_valid("123-45-0000") is False  # serial 0000


class TestStructuredPatterns:
    def test_us_and_uk_phone_formats(self) -> None:
        text = "Call +1 (415) 555-0132 or (212) 555-0147, UK +44 20 7946 0958 or 020 7946 0958."
        phones = {s.text for s in _by_type(_detect(text), EntityType.PHONE)}
        assert "+1 (415) 555-0132" in phones
        assert "(212) 555-0147" in phones
        assert "+44 20 7946 0958" in phones
        assert "020 7946 0958" in phones

    def test_contextual_identifiers(self) -> None:
        text = (
            "Passport No: X1234567\nSSN: 123-45-6789\n"
            "Card: 4111 1111 1111 1111\nRouting Number: 021000021\n"
            "EIN: 12-3456789\n"
        )
        spans = _detect(text)
        ids = {s.text for s in _by_type(spans, EntityType.ID_NUMBER)}
        assert {"X1234567", "123-45-6789", "12-3456789"} <= ids
        banks = {s.text for s in _by_type(spans, EntityType.BANK_ACCOUNT)}
        assert {"4111 1111 1111 1111", "021000021"} <= banks

    def test_invalid_iban_goes_to_review_band_not_silent_skip(self) -> None:
        spans = _by_type(_detect("IBAN: GB29 NWBK 6016 1331 9268 18"), EntityType.IBAN)
        assert len(spans) == 1
        assert spans[0].confidence < 0.85  # REVIEW band, not auto-redact

    def test_english_verbal_amounts(self) -> None:
        text = (
            "Pay one hundred twenty-five thousand US dollars only, "
            "plus EUR 1.5 million and seventy-five thousand euros."
        )
        verbals = {s.text for s in _by_type(_detect(text), EntityType.VERBAL_AMOUNT)}
        amounts = {s.text for s in _by_type(_detect(text), EntityType.AMOUNT)}
        assert "one hundred twenty-five thousand US dollars" in verbals
        assert "seventy-five thousand euros" in verbals
        assert any("1.5 million" in a for a in amounts)

    def test_dates_and_postcode(self) -> None:
        text = "Dated March 15, 2024 and 15th March 2024; office SW1A 1AA."
        dates = {s.text for s in _by_type(_detect(text), EntityType.DATE)}
        assert "March 15, 2024" in dates
        assert "15th March 2024" in dates
        assert any(s.text == "SW1A 1AA" for s in _by_type(_detect(text), EntityType.ADDRESS))

    def test_company_suffix_and_titled_person(self) -> None:
        text = "Acme Corporation hired Dr. Emily Chen of Globex Inc. and Umbrella LLC."
        parties = {s.text for s in _by_type(_detect(text), EntityType.PARTY_NAME)}
        assert "Acme Corporation" in parties
        assert "Globex Inc." in parties
        assert "Umbrella LLC" in parties
        persons = {s.text for s in _by_type(_detect(text), EntityType.PERSON)}
        assert "Dr. Emily Chen" in persons

    def test_person_after_contact_verb_excludes_preposition(self) -> None:
        spans = _by_type(_detect("Contact John Smith at john@example.com."), EntityType.PERSON)
        assert [s.text for s in spans] == ["John Smith"]

    def test_full_us_address(self) -> None:
        text = "Office: 123 Main Street, San Francisco, CA 94105."
        addrs = {s.text for s in _by_type(_detect(text), EntityType.ADDRESS)}
        assert "123 Main Street, San Francisco, CA 94105" in addrs

    def test_hard_negatives_produce_no_spans(self) -> None:
        text = (
            "Chapter 7 applies. Deliver 25 units within 45 days. "
            "Section 9.4: warranty 24 months. Pages 18 of 60."
        )
        assert _detect(text) == []


class TestGoldenAblation:
    def test_combined_detectors_clear_locked_test_bar(self) -> None:
        cases = load_golden_cases(REPO_ROOT / "benchmarks" / "golden" / "test")
        detectors = build_detectors(
            SitrSettings(detector_backends=["arabic_regex", "english_regex"])
        )
        report = run_detection_eval(cases, detectors)
        # Frozen-set gates (measured 2026-12-27: R=0.9688, HIGH=0.9583, P=1.0).
        # Remaining misses are bare PERSON mentions — neural NER territory.
        assert report["exact"]["precision"] == 1.0
        assert report["exact"]["recall"] >= 0.95
        assert report["recall_by_sensitivity_exact"]["high"] >= 0.95
        neg_ids = {c.case_id for c in cases if not c.entities}
        for per_case in report["cases"]:
            if per_case["case_id"] in neg_ids:
                assert per_case["fp"] == 0
