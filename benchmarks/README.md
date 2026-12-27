# Benchmarks — frozen golden sets (synthetic only)

This directory holds the versioned golden datasets behind `sitr eval`.
Design rationale, metrics, ablation protocol, and CI tiers live in
[`docs/ASSESSMENT_AND_PLAN.ar.md`](../docs/ASSESSMENT_AND_PLAN.ar.md) (§8).

## Detection suite — `golden/v1/`

8 JSON cases (50 annotated entities): English/US-UK formats, Arabic core
(Tafqeet, Eastern numerals, GCC phones), one mixed RTL/LTR case, and hard
negative cases that must produce **zero** spans. All values are synthetic
(reserved test numbers); offsets are machine-checked.

Regenerate deterministically (never hand-edit the JSON):

```bash
python benchmarks/generate_golden.py
```

Run / compare:

```bash
sitr eval --detectors arabic_regex --out reports/base.json
sitr eval --detectors arabic_regex,presidio --baseline reports/base.json --out reports/cand.json
sitr eval --fail-under-high-recall 0.90        # CI gate: exit 1 below the bar
```

Tune thresholds only on a future `golden/v1-dev` split; `v1` is the frozen
test set. Growth target before any English default ships: ≥40 EN docs,
≥600 entities, ≥8 pure-negative docs (see plan §8.2).

## OCR suite — pairs format

A suite is a directory of `<name>.input.<ext>` + `<name>.ref.md`
(ground-truth Markdown). Score any configured backend against it:

```bash
sitr eval --suite ocr --ocr-dir benchmarks/ocr/v1 --out reports/ocr.json
# backend/model come from SITR_OCR_BACKEND / SITR_OCR_MODEL (or --ocr)
```

Reports include mean CER/WER, empty-page rate, and per-case latency.
Run the same suite per backend before changing an OCR default.
