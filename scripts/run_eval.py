#!/usr/bin/env python3
"""Automatic evaluation harness for Sitr (detection + OCR).

Detection mode (default): run the configured pipeline over every gold
fixture in ``tests/eval_data`` (``*.gold.json`` sidecars whose ``document``
field points at a Markdown/text file) and report strict/overlap span
precision-recall-F1 per type, the security leak rate, and the human-review
burden. Exits non-zero when a configured minimum is not met, so it can gate
CI or a nightly job:

    python scripts/run_eval.py detect --min-recall 0.90 --min-precision 0.90
    python scripts/run_eval.py detect --detectors arabic_regex,presidio \
        --ocr ollama_vlm --min-leak-rate 0.0  # fail on any leak

OCR mode: compare a gold transcript against a backend's extracted Markdown
for each case directory ``<case>/gold.txt`` + ``<case>/input.*``:

    python scripts/run_eval.py ocr --ocr docling --cases path/to/cases \
        --min-cer 0.02

Only the deterministic, dependency-free backends are exercised in CI;
model-heavy backends (docling / ollama_vlm / privacy_filter / presidio)
run locally or nightly via the flags above. See
``docs/STUDY_AND_EVALUATION_PLAN.ar.md`` §6.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from sitr.config import SitrSettings  # noqa: E402
from sitr.evaluation import evaluate_detection, evaluate_ocr_text, merge_reports  # noqa: E402
from sitr.pipeline import SitrPipeline  # noqa: E402


def _make_pipeline(args: argparse.Namespace, tmp: Path) -> SitrPipeline:
    settings = SitrSettings(
        ocr_backend=args.ocr,
        detector_backends=[d.strip() for d in args.detectors.split(",") if d.strip()],
        decision_backend=args.decision,
        review_log_enabled=False,
        data_dir=tmp / "data",
        policies_path=tmp / "policies.json",
        custom_rules_path=tmp / "custom_rules.json",
    )
    return SitrPipeline(settings)


def _fmt(metrics: dict) -> str:
    return (
        f"P={metrics['precision']:.3f} R={metrics['recall']:.3f} F1={metrics['f1']:.3f} "
        f"(tp={metrics['tp']} fp={metrics['fp']} fn={metrics['fn']})"
    )


def run_detect(args: argparse.Namespace) -> int:
    data_dir = Path(args.data)
    gold_files = sorted(data_dir.glob("*.gold.json"))
    if not gold_files:
        print(f"No *.gold.json fixtures found in {data_dir}", file=sys.stderr)
        return 2

    reports: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as tmp:
        pipeline = _make_pipeline(args, Path(tmp))
        for gold_path in gold_files:
            spec = json.loads(gold_path.read_text(encoding="utf-8"))
            doc_path = (gold_path.parent / spec["document"]).resolve()
            text = doc_path.read_text(encoding="utf-8")
            started = time.perf_counter()
            doc = pipeline.ingest_markdown(text, filename=doc_path.name)
            elapsed = time.perf_counter() - started
            report = evaluate_detection(doc.raw_markdown, spec["spans"], doc.spans)
            report["seconds"] = round(elapsed, 3)
            report["language"] = spec.get("language", "?")
            reports[doc_path.name] = report
            print(f"\n== {doc_path.name} [{spec.get('language', '?')}] "
                  f"gold={report['n_gold']} pred={report['n_pred']} {elapsed:.2f}s")
            print(f"   strict : {_fmt(report['strict'])}")
            print(f"   overlap: {_fmt(report['overlap'])}")
            print(f"   leak_rate={report['leak_rate']:.3f} "
                  f"({len(report['leaked'])}/{report['n_sensitive_gold']} sensitive gold) "
                  f"review_rate={report['review_rate']:.3f}")
            for entry in report["missed"]:
                print(f"   FN  {entry['type']:16s} {entry['text']!r}")
            for entry in report["false_positives"]:
                print(f"   FP  {entry['type']:16s} {entry['text']!r}")

    merged = merge_reports(list(reports.values()))
    print(f"\n== CORPUS strict : {_fmt(merged['strict'])}")
    print(f"== CORPUS overlap: {_fmt(merged['overlap'])}")
    print(f"== CORPUS leak_rate={merged['leak_rate']:.3f} ({merged['n_leaked']} leaked)")
    print("\nPer-type (strict):")
    for entity, m in merged["by_type"].items():
        print(f"   {entity:18s} {_fmt(m)}")

    payload = {"documents": reports, "corpus": merged,
               "config": {"ocr": args.ocr, "detectors": args.detectors,
                          "decision": args.decision}}
    if args.out:
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
        print(f"\nReport written to {args.out}")

    failures: list[str] = []
    strict = merged["strict"]
    if strict["recall"] < args.min_recall:
        failures.append(f"strict recall {strict['recall']:.3f} < --min-recall {args.min_recall}")
    if strict["precision"] < args.min_precision:
        failures.append(f"strict precision {strict['precision']:.3f} < --min-precision {args.min_precision}")
    if merged["leak_rate"] > args.max_leak_rate:
        failures.append(f"leak_rate {merged['leak_rate']:.3f} > --max-leak-rate {args.max_leak_rate}")
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    return 1 if failures else 0


def run_ocr(args: argparse.Namespace) -> int:
    cases_root = Path(args.cases)
    case_dirs = sorted(p for p in cases_root.iterdir() if p.is_dir()) if cases_root.is_dir() else []
    if not case_dirs:
        print(f"No case directories found under {cases_root}", file=sys.stderr)
        return 2

    results: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as tmp:
        pipeline = _make_pipeline(args, Path(tmp))
        for case in case_dirs:
            gold_path = case / "gold.txt"
            inputs = [p for p in sorted(case.iterdir()) if p.name != "gold.txt"]
            if not gold_path.exists() or not inputs:
                continue
            gold = gold_path.read_text(encoding="utf-8")
            started = time.perf_counter()
            extracted = pipeline.ocr_backend.extract_markdown(inputs[0])
            # Mirror the production pipeline's post-OCR cleanup for fairness.
            if pipeline.settings.clean_ocr_markdown:
                from sitr.cleaning import clean_extracted_markdown

                extracted = clean_extracted_markdown(extracted)
            elapsed = time.perf_counter() - started
            metrics = evaluate_ocr_text(gold, extracted)
            metrics["seconds"] = round(elapsed, 3)
            results[case.name] = metrics
            print(f"{case.name:24s} CER={metrics['cer']:.4f} WER={metrics['wer']:.4f} "
                  f"(stripped CER={metrics['cer_stripped']:.4f}) {elapsed:.2f}s")

    if args.out:
        Path(args.out).write_text(
            json.dumps({"ocr_backend": args.ocr, "cases": results}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    worst = max((m["cer"] for m in results.values()), default=0.0)
    if worst > args.max_cer:
        print(f"FAIL: worst CER {worst:.4f} > --max-cer {args.max_cer}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Sitr automatic evaluation harness")
    sub = parser.add_subparsers(dest="command", required=True)

    p_detect = sub.add_parser("detect", help="Span-detection evaluation over gold fixtures")
    p_detect.add_argument("--data", default=str(REPO_ROOT / "tests" / "eval_data"))
    p_detect.add_argument("--ocr", default="passthrough",
                          help="OCR backend (only used for non-text fixtures)")
    p_detect.add_argument("--detectors", default="arabic_regex")
    p_detect.add_argument("--decision", default="heuristic")
    p_detect.add_argument("--min-recall", type=float, default=0.0)
    p_detect.add_argument("--min-precision", type=float, default=0.0)
    p_detect.add_argument("--max-leak-rate", type=float, default=1.0)
    p_detect.add_argument("--out", default=None, help="Write JSON report to this path")
    p_detect.set_defaults(func=run_detect)

    p_ocr = sub.add_parser("ocr", help="OCR CER/WER evaluation over case directories")
    p_ocr.add_argument("--cases", required=True,
                       help="Directory of cases: <case>/gold.txt + <case>/input.*")
    p_ocr.add_argument("--ocr", default="pypdfium")
    p_ocr.add_argument("--detectors", default="arabic_regex")
    p_ocr.add_argument("--decision", default="heuristic")
    p_ocr.add_argument("--max-cer", type=float, default=1.0)
    p_ocr.add_argument("--out", default=None)
    p_ocr.set_defaults(func=run_ocr)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
