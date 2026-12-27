"""Golden-dataset regression tests driven by ``sitr.evaluation``.

These tests are the CI ratchet for detection quality: they run the default
pipeline over the annotated fixtures in ``tests/eval_data`` and assert
minimum strict-match precision/recall. Raise the floors as the English
detector improves (see docs/STUDY_AND_EVALUATION_PLAN.ar.md §6.4) — never
lower them to make a change pass; a drop means a regression to investigate.

Current baselines (measured 2026-12-27, default ``arabic_regex`` only):
* Arabic sample: strict P=1.00 R≈0.97 (only ADDRESS is missed).
* English fixture: strict P=1.00 R=0.478 — PERSON/PARTY_NAME/ADDRESS,
  English verbal amounts, US phones with parentheses, SSN/passport/VIN and
  routing numbers are the known gaps tracked in the study plan.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sitr.config import SitrSettings
from sitr.evaluation import evaluate_detection, merge_reports
from sitr.pipeline import SitrPipeline

REPO_ROOT = Path(__file__).resolve().parents[1]
EVAL_DATA = REPO_ROOT / "tests" / "eval_data"


def _pipeline(tmp_path: Path) -> SitrPipeline:
    settings = SitrSettings(
        ocr_backend="passthrough",
        detector_backends=["arabic_regex"],
        decision_backend="heuristic",
        review_log_enabled=False,
        data_dir=tmp_path / "data",
        policies_path=tmp_path / "policies.json",
        custom_rules_path=tmp_path / "custom_rules.json",
    )
    return SitrPipeline(settings)


def _load_case(name: str) -> tuple[str, list[dict]]:
    spec = json.loads((EVAL_DATA / f"{name}.gold.json").read_text(encoding="utf-8"))
    text = (EVAL_DATA / spec["document"]).resolve().read_text(encoding="utf-8") \
        if not spec["document"].startswith("..") else \
        (REPO_ROOT / "samples" / "sample_contract_ar.md").read_text(encoding="utf-8")
    return text, spec["spans"]


def test_arabic_golden_recall_and_precision(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    text, gold = _load_case("ar_contract")
    doc = pipeline.ingest_markdown(text, filename="sample_contract_ar.md")
    report = evaluate_detection(doc.raw_markdown, gold, doc.spans)
    assert report["strict"]["precision"] >= 0.90, report["false_positives"]
    assert report["strict"]["recall"] >= 0.90, report["missed"]
    # Only the unbracketed ADDRESS is a sanctioned leak today.
    assert report["leak_rate"] <= 0.10, report["leaked"]


def test_english_golden_baseline_ratchet(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    text, gold = _load_case("en_contract")
    doc = pipeline.ingest_markdown(text, filename="en_contract.md")
    report = evaluate_detection(doc.raw_markdown, gold, doc.spans)
    # Baseline ratchet for the pre-English-detector era: structured entities
    # (email/IBAN/amount/intl-phone/percentages) must never regress.
    assert report["strict"]["precision"] >= 0.85, report["false_positives"]
    assert report["strict"]["recall"] >= 0.45, report["missed"]
    for entity in ("EMAIL", "IBAN", "AMOUNT"):
        assert report["by_type"][entity]["recall"] == 1.0, (entity, report["missed"])


def test_corpus_merge_over_fixtures(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    reports = []
    for name in ("ar_contract", "en_contract"):
        text, gold = _load_case(name)
        doc = pipeline.ingest_markdown(text, filename=f"{name}.md")
        reports.append(evaluate_detection(doc.raw_markdown, gold, doc.spans))
    merged = merge_reports(reports)
    assert merged["n_documents"] == 2
    assert merged["by_type"]["EMAIL"]["recall"] == 1.0
    # Person names are the documented English gap: tracked, not yet gated.
    assert merged["by_type"]["PERSON"]["recall"] == 0.0
