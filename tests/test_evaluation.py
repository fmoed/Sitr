"""Tests for the golden-set evaluation harness and its bundled dataset."""

from __future__ import annotations

from pathlib import Path

import pytest

from sitr.detectors.arabic_regex import ArabicRegexDetector
from sitr.detectors.privacy_filter import entity_type_for_label
from sitr.evaluation import (
    GoldEntity,
    cer,
    compare_reports,
    load_golden_cases,
    ocr_text_metrics,
    run_detection_eval,
    wer,
)
from sitr.schemas import EntityType

REPO_ROOT = Path(__file__).resolve().parents[1]
GOLDEN_V1 = REPO_ROOT / "benchmarks" / "golden" / "v1"


class TestTextMetrics:
    def test_perfect_extraction_scores_zero(self) -> None:
        assert cer("hello world", "hello world") == 0.0
        assert wer("hello world", "hello world") == 0.0
        assert ocr_text_metrics("a b", "a b") == {"cer": 0.0, "wer": 0.0}

    def test_known_edit_distances(self) -> None:
        # One wrong char in 4-char reference -> CER 0.25; one wrong word of 2 -> WER 0.5.
        assert cer("abxd", "abcd") == pytest.approx(0.25)
        assert wer("hello mars", "hello world") == pytest.approx(0.5)

    def test_empty_reference(self) -> None:
        assert cer("", "") == 0.0
        assert cer("noise", "") == 1.0


class TestPrivacyFilterLabelMap:
    def test_native_taxonomy_maps_to_typed_entities_not_other(self) -> None:
        assert entity_type_for_label("private_person") == EntityType.PERSON
        assert entity_type_for_label("PRIVATE_EMAIL") == EntityType.EMAIL
        assert entity_type_for_label("private_phone") == EntityType.PHONE
        assert entity_type_for_label("private_address") == EntityType.ADDRESS
        assert entity_type_for_label("private_date") == EntityType.DATE
        assert entity_type_for_label("account_number") == EntityType.BANK_ACCOUNT
        assert entity_type_for_label("secret") == EntityType.SECRET

    def test_bio_prefixes_are_stripped(self) -> None:
        assert entity_type_for_label("B-PRIVATE_PERSON") == EntityType.PERSON
        assert entity_type_for_label("I-PERSON") == EntityType.PERSON
        assert entity_type_for_label("nonsense_label") == EntityType.OTHER


class TestGoldenV1Dataset:
    def test_bundled_dataset_loads_with_valid_offsets(self) -> None:
        cases = load_golden_cases(GOLDEN_V1)
        assert len(cases) >= 8
        total = 0
        for case in cases:
            for ent in case.entities:
                assert case.text[ent.start : ent.end] == ent.text
                total += 1
        assert total >= 50

    def test_dataset_has_english_and_hard_negative_cases(self) -> None:
        cases = load_golden_cases(GOLDEN_V1)
        langs = {c.language for c in cases}
        assert {"en", "ar", "mixed"} <= langs
        negative_cases = [c for c in cases if not c.entities]
        assert len(negative_cases) >= 2

    def test_baseline_arabic_regex_report_shape(self) -> None:
        cases = load_golden_cases(GOLDEN_V1)
        report = run_detection_eval(cases, [ArabicRegexDetector()])
        assert report["num_gold_entities"] >= 50
        # Structured identifiers are the current detector's strength...
        assert report["per_type"]["IBAN"]["recall"] == 1.0
        assert report["per_type"]["EMAIL"]["recall"] == 1.0
        # ...while unstructured English NER (persons/parties) is the known gap.
        assert report["per_type"]["PERSON"]["recall"] == 0.0
        assert "high" in report["recall_by_sensitivity_exact"]
        # Hard-negative cases must not produce false positives.
        neg_ids = {c.case_id for c in cases if not c.entities}
        for per_case in report["cases"]:
            if per_case["case_id"] in neg_ids:
                assert per_case["fp"] == 0, per_case


class TestScoringLogic:
    def test_partial_match_counts_separately_from_exact(self) -> None:
        from sitr.detectors.base import RawSpan

        gold = [GoldEntity(0, 8, "PERSON", "high", text="John Doe"[0:8])]
        # Prediction covers only "John" (partial) -> exact recall 0, partial 1.
        pred = [RawSpan(0, 4, "John", EntityType.PERSON, "dummy", 0.9)]
        case_text = "John Doe signed."

        class _Dummy:
            name = "dummy"

            def detect(self, text: str) -> list[RawSpan]:
                assert text == case_text
                return pred

        from sitr.evaluation import GoldenCase

        report = run_detection_eval(
            [GoldenCase("c1", case_text, gold)], [_Dummy()]  # type: ignore[arg-type]
        )
        assert report["exact"]["recall"] == 0.0
        assert report["partial"]["recall"] == 1.0

    def test_compare_reports_delta_sign(self) -> None:
        base = {"exact": {"precision": 0.9, "recall": 0.4, "f1": 0.55}, "partial": {}, "recall_by_sensitivity_exact": {"high": 0.4}, "detectors": ["a"]}
        cand = {"exact": {"precision": 0.9, "recall": 0.7, "f1": 0.79}, "partial": {}, "recall_by_sensitivity_exact": {"high": 0.7}, "detectors": ["a", "b"]}
        diff = compare_reports(base, cand)
        assert diff["exact"]["recall"] == pytest.approx(0.3)
        assert diff["recall_by_sensitivity_exact"]["high"] == pytest.approx(0.3)


class TestEvalCliGates:
    def test_fail_under_f1_rejects_below_threshold_and_passes_above(self) -> None:
        from typer.testing import CliRunner

        from sitr.cli import cli

        runner = CliRunner()
        dataset = str(REPO_ROOT / "benchmarks" / "golden" / "v1")
        # arabic_regex alone on v1: F1=0.6301 — gate at 0.99 must fail (exit 1).
        failed = runner.invoke(
            cli,
            ["eval", "--dataset", dataset, "--detectors", "arabic_regex", "--fail-under-f1", "0.99"],
        )
        assert failed.exit_code == 1
        # Gate at 0.50 must pass (exit 0).
        passed = runner.invoke(
            cli,
            ["eval", "--dataset", dataset, "--detectors", "arabic_regex", "--fail-under-f1", "0.50"],
        )
        assert passed.exit_code == 0

    def test_fail_under_recall_gate(self) -> None:
        from typer.testing import CliRunner

        from sitr.cli import cli

        runner = CliRunner()
        dataset = str(REPO_ROOT / "benchmarks" / "golden" / "v1")
        failed = runner.invoke(
            cli,
            ["eval", "--dataset", dataset, "--detectors", "arabic_regex", "--fail-under-recall", "0.99"],
        )
        assert failed.exit_code == 1
