"""Tests for the Sitr synthetic evaluation harness and CLI command."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from sitr.cli import cli
from sitr.eval import DEFAULT_DATASET_PATH, evaluate_dataset, load_eval_dataset

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = REPO_ROOT / DEFAULT_DATASET_PATH


def test_synthetic_dataset_loads_and_resolves_cleanly() -> None:
    contracts = load_eval_dataset(DATASET_PATH)
    assert len(contracts) == 15
    for cid, text, gold_spans in contracts:
        assert cid
        assert text.strip()
        assert len(gold_spans) >= 3
        for g in gold_spans:
            assert text[g.start : g.end] == g.text


def test_evaluate_dataset_computes_metrics_and_high_risk_recall() -> None:
    report = evaluate_dataset(DATASET_PATH)
    assert report.contract_count == 15
    assert report.gold_total > 80
    assert 0.0 <= report.exact_precision <= 1.0
    assert 0.0 <= report.exact_recall <= 1.0
    assert 0.0 <= report.exact_f1 <= 1.0
    assert 0.0 <= report.overlap_recall <= 1.0
    assert report.high_risk_support > 40
    assert report.high_risk_recall >= 0.90
    assert report.high_risk_leak_rate == round(1.0 - report.high_risk_recall, 4)


def test_cli_eval_outputs_valid_json_report(tmp_path: Path) -> None:
    out_json = tmp_path / "eval_report.json"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "eval",
            "--dataset",
            str(DATASET_PATH),
            "--json-out",
            str(out_json),
            "--min-high-risk-recall",
            "0.90",
        ],
    )
    assert result.exit_code == 0, result.output
    assert out_json.exists()
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["contract_count"] == 15
    assert data["high_risk_recall"] >= 0.90
