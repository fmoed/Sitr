# Sitr Roadmap

Sitr is built around a pragmatic principle: **safe document redaction requires eliminating hidden data layers, combining deterministic and neural detection, and keeping a human in the loop when confidence is uncertain.**

This roadmap outlines completed capabilities, active priorities, and longer-term milestones.

---

## Phase 1 — Clean Markdown & Local Review Gateway (Current)

**Goal:** Provide a production-minded, 100% local-first gateway that prepares Arabic and bilingual (Arabic/English) contracts and documents for safe LLM use—without PDF glyph-position leaks.

- [x] **Reconstructed Markdown Pipeline:** Convert PDFs, scans, Markdown, and plain text into clean Markdown, eliminating PDF `TJ` glyph-position leaks (PoPETs 2023) and hidden layers (UK ICO 2025).
- [x] **Pluggable OCR / VLM Layer:** Switch between `pypdfium` (zero-download default), `docling` (MIT), `ollama_vlm` (local vision-language models), and `passthrough`, with automatic scan orientation normalization and post-OCR Markdown cleaning.
- [x] **Rule-Based Arabic & Bilingual Detection:** `arabic_regex` covering Western and Eastern Arabic-Indic numerals, spelled-out Arabic amounts (*Tafqeet*), percentages, IBANs, phones, emails, national/CR IDs, dates, and contextual party names—plus optional `privacy_filter` (OpenAI Privacy Filter, Apache-2.0), `ollama_llm`, and `presidio`.
- [x] **Custom Detection Rules & Persistent Label Policies:** Define custom `exact` / `contains` / `regex` rules (via UI or JSON file import/export), apply bulk label decisions in a document, and save persistent per-label policies (`data/policies.json`).
- [x] **Rendered Markdown Preview UI:** Interactive RTL/LTR web viewer with XSS-safe rendered Markdown preview (plus Raw Markdown toggle), clickable span overrides, manual missed-span selection, and live re-analysis.
- [x] **Fail-Closed Security Gate & Redacted-Span Check:** Block export (`HTTP 409` / `SecurityGateError`) whenever unresolved `REVIEW` spans remain, apply consistent pseudonymization (`[PARTY_1]`, `[AMOUNT_1]`), and check exported output for residual occurrences of redacted spans.
- [x] **Toggleable Correction Logging:** Local `SQLite` / `JSONL` logging (`full`, `overrides_only`, `anonymized`, `off`) with `sitr export-corrections` for open-weight model evaluation and fine-tuning.

---

## Phase 2 — Pixel-Level PDF Redaction & Visual PII (Next)

**Goal:** Enable teams that must share redacted PDFs (not only Markdown) to do so safely, aligned with PoPETs 2023 and UK ICO round-trip guidance.

- [ ] **Round-Trip Rasterized PDF Export:** Render pages to high-DPI raster images via `pypdfium2`, burn redaction regions directly into pixels, scrub metadata, and rebuild clean PDFs with zero residual text layers or `TJ` coordinates.
- [ ] **Visual PII Detection:** Detect and mask non-text sensitive regions on scanned documents:
  - Official company and institutional stamps
  - Handwritten signatures
  - QR codes and barcodes encoding sensitive URLs or identifiers
- [ ] **Batch CLI & Folder Workflows:** Process directories of documents with shared policy/rule profiles and structured JSON audit summaries.
- [ ] **Reversible Local De-Pseudonymization:** Safely re-hydrate `[PARTY_1]` / `[AMOUNT_1]` placeholders in LLM responses locally using the user's private `mapping.json` without ever sending originals off-device.

---

## Phase 3 — Open-Weight Model Evaluation & Fine-Tuning Ecosystem (Future)

**Goal:** Close the loop between human-in-the-loop review and stronger open-weight Arabic & bilingual privacy models.

- [x] **Synthetic Bilingual PII Benchmark (v1):** Frozen golden set under `benchmarks/golden/v1/` (8 cases / 50 entities, EN+AR+mixed, hard negatives) with generator in `benchmarks/generate_golden.py`. Grow to >=40 EN docs / >=600 entities before any English default ships — see `docs/ASSESSMENT_AND_PLAN.ar.md`.
- [x] **Detector & VLM Evaluation Harness (MVP):** `sitr eval` (`src/sitr/evaluation.py`) scores detectors (exact/partial P/R/F1 per type & sensitivity tier) and OCR backends (CER/WER/empty-rate) on golden sets, diffs reports (`--baseline`), and gates CI (`--fail-under-high-recall`). Baseline for `arabic_regex`: exact P=1.00/R=0.46, HIGH-recall=0.50.
- [ ] **Fine-Tuning Recipes:** Documented, Apache-2.0 training scripts using opt-in `overrides_only` / `full` JSONL correction exports to fine-tune lightweight local token classifiers and System 1 decision engines.
- [ ] **Packaging & Distribution:** Official PyPI release, container image for air-gapped environments, and desktop/local-service packaging.

---

## Explicit Non-Goals

To keep Sitr focused and trustworthy, the following are intentionally **out of scope**:

- **Cosmetic PDF redaction:** Drawing black rectangles over an intact PDF text layer will never be supported.
- **Mandatory cloud processing or telemetry:** Sitr will always run 100% locally by default with zero phone-home behavior.
- **Copyleft core dependencies:** Core and default extras will remain strictly permissive (Apache-2.0 / MIT / BSD).

---

Have a use case or proposal? Open a GitHub Discussion or Issue following [`CONTRIBUTING.md`](CONTRIBUTING.md).
