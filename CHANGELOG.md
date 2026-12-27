# Changelog

All notable changes to **Sitr (سِتر)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- **Reconciled with `main` (3 commits):** adopted fail-closed OCR diagnostics (`OCRExtractionResult.unreadable_pages` gate across pipeline/API/CLI/UI), the `ollama_review_only=True` default, Arabic/English regex hardening, and the synthetic eval harness + CI step from `main`, while keeping this branch's `english_regex` detector, `fuse_spans` fusion, golden dev/test sets, and OCR CER/WER suite. Current state and measured before/after numbers: `docs/STUDY_AND_EVALUATION_PLAN.ar.md`.
- **Unified eval system:** `src/sitr/evaluation.py` folded into `src/sitr/eval.py` (single eval home); `sitr eval` dispatches by dataset kind (synthetic contracts file, golden-set directory, OCR pairs) and accepts both flag spellings (`--min-high-risk-recall`/`--json-out` and `--fail-under-*`/`--out`). No gate weakened: CI keeps the synthetic gate (high-risk recall >= 0.90) and the golden test gate (exact F1 >= 0.95, HIGH recall >= 0.90). Measured post-merge: synthetic identical to main's baseline (P=0.926, R=0.889, F1=0.907, high-risk 55/55); golden test unchanged (F1=0.9841, HIGH=0.9583). `tests/test_evaluation.py` renamed to `tests/test_eval_golden.py`.
- **Fail-Closed preserved through the merge:** `force=True` remains deprecated/ignored and cannot bypass unreadable-page, REVIEW, empty-document, or leak rejection (main's interim force-bypass for unreadable pages was not adopted; two tests updated to the hardened semantics). Advisory forced-REVIEW spans (review-only Ollama) no longer demote stronger structured spans during fusion; custom-rule forced decisions still win their cluster.

### Fixed / Improved
- **Mixed scanned PDFs no longer lose pages silently (`pypdfium` backend):** text-less pages are now render-checked for visible ink — a scanned page inside a born-digital PDF raises an explicit error naming the page(s) and the `docling`/`ollama_vlm` switch, instead of being logged and dropped (the redaction would have proceeded on partial content). Genuinely blank pages are still skipped with a warning.
- **Color-preserving VLM preprocessing:** `OllamaVLMOCR` preprocessing no longer forces grayscale or per-channel autocontrast (which destroyed hues/stamps); it derives one contrast curve from luminance percentiles and applies it uniformly, with light sharpening.
- **Opt-in small-angle deskew (`SITR_OCR_DESKEW_SCANS=false` default):** Pure-PIL row-oscillation estimator searches ±5° (0.5° steps) and rotates only when |correction| ≥ 0.5° — per research §4, deskew is the reliably-beneficial preprocessing step, while blanket binarization/sharpening is not applied. Default stays off until the OCR-pair suite (CER) verifies the gain on real scans.
### Added
- **Golden evaluation CI gate:** `sitr eval` gains `--fail-under-f1` / `--fail-under-recall` (generalizing the existing HIGH-recall gate); CI now enforces frozen thresholds on the locked test split (exact F1 ≥ 0.95, HIGH-recall ≥ 0.90 with `arabic_regex,english_regex`) and reports the dev split informationally.
- **Cross-detector span fusion (`fuse_spans`):** Pipeline fusion no longer discards losing spans silently. Same-type agreement merges with a capped confidence boost and combined provenance; nested same-type mentions keep the longest; type conflicts keep the higher-priority span but force REVIEW naming both types; explicit custom-rule decisions always win their cluster. `sitr eval` mirrors production fusion. Intra-detector `deduplicate_spans` behavior is unchanged.
- **English structured detector (`english_regex`):** Zero-dependency CPU detector with checksum validation — IBAN mod-97 (invalid checksums fall to the REVIEW band instead of vanishing), payment cards (Luhn), SSN SSA ranges, contextual passport/EIN/routing/NINO, US (+1 formatted) and UK phone formats, English verbal and magnitude amounts (`one hundred twenty-five thousand US dollars`, `EUR 1.5 million`), US/UK textual dates plus ambiguous-numeric-as-REVIEW, UK postcodes and full US/UK street addresses, company legal suffixes, and titled/contextual persons. Select via `SITR_DETECTOR_BACKENDS=arabic_regex,english_regex`. Golden ablation (locked test): exact R 0.42->0.97, HIGH-recall 0.42->0.96 at P=1.00.
### Added
- **Golden-set evaluation harness (`sitr eval`):** Frozen synthetic benchmark (`benchmarks/golden/v1/`, 8 cases / 50 entities EN+AR+mixed, deterministic generator) scoring detectors with exact/partial precision/recall/F1 per entity type and per sensitivity tier, plus OCR CER/WER/empty-rate on input/reference pairs; supports `--baseline` report diffs and CI gating via `--fail-under-high-recall`. Baseline for the default `arabic_regex` detector: P=1.00, R=0.46, HIGH-tier recall=0.50 (English PERSON/PARTY/ADDRESS coverage is the known gap).
- **Assessment & English-production plan:** `docs/ASSESSMENT_AND_PLAN.ar.md` documents strengths, P0–P2 weaknesses, English gap matrix, research-backed OCR/NER choices, phased roadmap with numeric acceptance gates, and the full automatic-testing design.

### Fixed
- **Security Gate `force` loophole closed:** `export_redacted(..., force=True)` (and CLI `--force` / API `force`) previously bypassed unresolved-REVIEW rejection and ignored post-redaction `leak_warnings`, allowing unreviewed or demonstrably leaking exports. `force` is now deprecated and ignored (with a warning): unresolved REVIEW spans, leak-scan findings, and empty documents always raise `SecurityGateError` (API: HTTP 409 with `reason`/`leak_warnings`; CLI: exit 2 and no output files written). `SecurityGateError` now carries `reason` (`review|leak|empty`) and `leak_warnings`; the API 409 count uses effective (post-override) decisions.
- **Empty/scanned Fail-Open hardening:** whitespace-only text/markdown ingestion, empty-document export, text-layer-less (scanned) PDFs via `pypdfium` (all pages empty => `RuntimeError` naming the backend switch; individual text-less pages are logged by number), empty Docling results, all-empty Ollama-VLM page results, and empty `passthrough` files are now rejected instead of flowing through as gate-passing empty documents. CLI ingestion failures exit 2 cleanly and write nothing.
- **Privacy Filter label map:** Native `private_person`/`private_email`/`account_number`/… labels now map to typed `EntityType`s instead of falling through to `OTHER`.
- **Fail-closed empty OCR:** Feeding a scanned/image-only PDF to a text-layer backend now raises an explicit error (guiding to `docling`/`ollama_vlm`) instead of silently exporting an empty document.

## [0.1.0] - 2026-12-23

### Added
- **Local-First Reconstructed Markdown Pipeline:** Convert PDFs, scans, images, Markdown, and plain text into clean Markdown to eliminate PDF glyph-position leaks.
- **Pluggable OCR / VLM Backends:**
  - `pypdfium` (zero-download default), `docling` (optional MIT extra with accurate table structure options), `ollama_vlm` (local vision-language models), and `passthrough`.
  - Automatic sideways scan orientation detection and normalization (`src/sitr/ocr/orientation.py`, `SITR_OCR_AUTO_ORIENT`).
  - Post-OCR Markdown artifact, scanner noise, and standalone watermark banner cleanup (`src/sitr/cleaning.py`).
- **PII Detectors & Custom Rules:**
  - Rule-based `arabic_regex` supporting Western and Eastern Arabic-Indic numerals, spelled-out Arabic amounts (*Tafqeet*), percentages, IBANs, phone numbers, emails, IDs, dates, and contextual party names.
  - Optional `privacy_filter` (Apache-2.0), `ollama_llm`, and `presidio` backends.
  - Custom JSON detection rules (`exact`, `contains`, `regex`) with UI management, `.json` import/export, and instant document re-analysis (`SITR_CUSTOM_RULES_PATH`).
- **Decision Engines & Persistent Label Policies:**
  - `heuristic` and optional `laya` decision engines producing `REDACT` / `REVIEW` / `KEEP`.
  - Document-wide bulk label decisions and persistent per-label policies stored in `data/policies.json` (`SITR_POLICIES_PATH`).
- **Interactive Web UI:**
  - XSS-safe Rendered Markdown Preview (tables, headings, lists, RTL/LTR layout) with **Preview / Raw MD** toggle in both review and export views.
  - Inline span override popover, manual missed-span selection (`MANUAL_ADD_MISSED`), **Policies** drawer, and **Custom Rules** drawer.
- **Fail-Closed Security Gate & Review Logging:**
  - Consistent entity pseudonymization (`[PARTY_1]`, `[AMOUNT_1]`) with a post-redaction check for residual occurrences of redacted spans and `HTTP 409` / `SecurityGateError` export gate when unresolved `REVIEW` spans remain.
  - Toggleable local human correction logging in `SQLite` or `JSONL` (`full`, `overrides_only`, `anonymized`, `off`) and `sitr export-corrections`.
- **Documentation & CI:**
  - Bilingual `README.md` / `README.ar.md`, `CONTRIBUTING.md`, `ROADMAP.md`, `SECURITY.md`, `docs/RESEARCH_AND_ARCHITECTURE.md`, and `docs/LICENSES.md`.
  - GitHub Actions CI (`pytest` on Python 3.11/3.12, `sitr check-env`, JS syntax check) and tag-based release workflow.
