# Changelog

All notable changes to **Sitr (سِتر)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
