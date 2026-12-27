# Sitr (سِتر)

**English** | [العربية](README.ar.md)

**A local-first, open-source (Apache-2.0) document redaction and AI-readiness platform for Arabic and bilingual (Arabic/English) contracts and documents.**

> [!WARNING]
> **Experimental (Alpha):** Sitr is under active development and is **not yet suitable for unreviewed real contracts**. Automated detection can miss sensitive entities (such as uncontextualized names, addresses, or organization names). Always perform a **full human review** before sharing any exported output. The default `pypdfium` backend reads embedded text layers only—scanned/image-only PDF pages require enabling `docling` or `ollama_vlm`.

Sitr prepares sensitive PDFs, scans, and text documents for safe use with Large Language Models (LLMs) or external reviewers—completely on your own machine. Instead of drawing fragile black boxes over PDF text layers, Sitr reconstructs **clean Markdown** (eliminating PDF glyph-position leaks), combines pluggable OCR/VLM and PII engines with **custom rules and persistent label policies**, enforces a **Fail-Closed Security Gate**, and supports **opt-in human correction logging** for open-weight model evaluation and fine-tuning.

---

## Why Sitr?

1. **In-place PDF redaction leaks data:** Research (PoPETs 2023) and regulatory guidance (UK ICO, July 2025) show that cosmetic overlays and even text-deleting PDF redactors can leak redacted words through residual `TJ` glyph-position offsets and hidden metadata. Sitr exports clean, reconstructed Markdown with zero PDF coordinate layers.
2. **Arabic & bilingual contracts break generic PII tools:** Spelled-out Arabic monetary amounts (*Tafqeet* such as `مائة وخمسة وثمانون ألف ريال فقط لا غير`), Eastern/Western Arabic-Indic numerals, mixed RTL/LTR tables, and sideways scans routinely evade off-the-shelf redactors.
3. **Blind automation is unsafe:** Sitr keeps a human reviewer in the loop for uncertain spans (`REVIEW`), blocks export until every ambiguous span is resolved, and runs a post-redaction leak check before releasing output.

---

## Architecture Overview

```text
PDF / Scan / Image / Markdown / Text
        │
        ▼
┌──────────────────────────────────────────────────────────┐
│ Pluggable OCR & Normalization                            │
│ pypdfium (default) · docling · ollama_vlm · passthrough  │
│ + automatic scan orientation & Markdown artifact cleanup │
└──────────────────────────┬───────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────┐
│ Pluggable PII Detectors + Custom JSON Rules              │
│ arabic_regex · custom_rules · privacy_filter ·           │
│ ollama_llm · presidio                                    │
└──────────────────────────┬───────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────┐
│ Decision Engine + Persistent Label Policies              │
│ heuristic · laya  ──►  REDACT / REVIEW / KEEP            │
└──────────────────────────┬───────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────┐
│ Interactive Review UI (Rendered Markdown Preview + RTL)  │
│ Override spans · Bulk label actions · Add missed spans   │
│ Optional Correction Log (SQLite / JSONL)                 │
└──────────────────────────┬───────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────┐
│ Fail-Closed Security Gate (HTTP 409 if REVIEW > 0)       │
│ Consistent Pseudonymizer ([PARTY_1], [AMOUNT_1])         │
│ + Automated Post-Redaction Leak Check                    │
└──────────────────────────┬───────────────────────────────┘
                           ▼
   Clean Redacted Markdown (.md) + Local-Only mapping.json
```

---

## Key Capabilities

- **100% Local-First Privacy:** Document parsing, detection, pseudonymization, and `mapping.json` stay strictly on your machine. Zero telemetry and zero mandatory cloud calls.
- **Pluggable OCR & VLM Layer:** Works out of the box with `pypdfium`, or switch via `.env` to `docling` (MIT), `ollama_vlm` (local vision-language models such as `qwen2.5vl:7b`), or `passthrough`. Includes automatic page orientation correction for sideways scans and post-OCR Markdown cleanup.
- **Rule-Based Arabic & Bilingual Detection (`arabic_regex`):** Detects Western and Eastern Arabic-Indic numerals (`٤٥٬٠٠٠ ريال يمني`), spelled-out Arabic amounts (*Tafqeet*), percentages, IBANs and bank accounts, phone numbers, emails, national and commercial registration IDs, dates, and contextual party names—while avoiding false positives on clause numbers and simple quantities (`المادة 5`, `30 يومًا`, `50 جهازًا`).
- **Custom Detection Rules (UI & JSON):** Add domain- or organization-specific `exact`, `contains`, or `regex` rules (for specific client names, project codes, or internal identifiers) directly in the Web UI or by importing/exporting `custom_rules.json`, then re-analyze the active document immediately.
- **Persistent Label Policies & Bulk Actions:** Apply a decision (`Redact` / `Keep`) to a single span, to all spans of that label in the current document, or save it as a persistent policy in `data/policies.json` (e.g., always `KEEP` `DATE` or always `REDACT` `PARTY_NAME`).
- **Rendered Markdown Preview UI:** Review documents in an XSS-safe rendered Markdown preview (tables, headings, lists, and proper RTL/LTR handling) with an instant **Preview / Raw MD** toggle, clickable highlighted spans (`REDACT`, `REVIEW`, `KEEP`), and manual missed-span selection (`MANUAL_ADD_MISSED`).
- **Fail-Closed Security Gate & Redacted-Span Check:** Refuses export (`HTTP 409 Conflict` / `SecurityGateError`) whenever unresolved `REVIEW` spans remain, applies consistent entity pseudonymization (`[PARTY_1]`, `[AMOUNT_1]`, `[IBAN_1]`), and checks the exported Markdown for residual occurrences of **redacted spans** (does not guarantee zero undetected PII).
- **Toggleable Human Correction Logging:** Capture opt-in review overrides in local `SQLite` or `JSONL` (`full`, `overrides_only`, `anonymized`, or `off`) and export datasets via `sitr export-corrections` for open-weight model evaluation and fine-tuning.
- **Strictly Permissive Stack (Apache-2.0):** Core and default extras depend exclusively on Apache-2.0 / MIT / BSD-3 libraries—no AGPL-3.0 (`PyMuPDF`) or GPL-3.0/RAIL-M (`Marker`) dependencies.

---

## Quickstart

> **Python 3.12** is recommended (`>=3.11` supported).

```bash
# 1. Create and activate a virtual environment
uv venv --python 3.12
source .venv/bin/activate

# 2. Install Sitr with core and test dependencies
uv pip install -e ".[dev]"
# Or via pip:
# pip install -r requirements.txt

# 3. Copy the environment configuration template
cp .env.example .env

# 4. Launch the local Web UI & API server
sitr serve --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser to upload a contract (`.pdf`, `.png`, `.jpg`, `.md`, `.txt`), paste text, or load the built-in synthetic sample.

> **Zero-download default:** `SITR_OCR_BACKEND=pypdfium` works immediately after installing core dependencies with no external model downloads.

### Optional Extras

Install only the optional backends you want to use:

```bash
uv pip install -e ".[ocr-docling]"      # Docling (MIT) for structured PDF/image-to-Markdown
uv pip install -e ".[privacy-filter]"   # OpenAI Privacy Filter (Apache-2.0) via transformers/torch
uv pip install -e ".[laya]"             # Laya (Apache-2.0) System 1 decision engine
uv pip install -e ".[presidio]"         # Microsoft Presidio (MIT)
```

> **Note on Docling:** On its first run with `SITR_OCR_BACKEND=docling`, Docling downloads ~1–2 GB of local Hugging Face models.

---

## Configuration (`.env`)

All settings use the `SITR_` prefix and can be set in `.env` or via environment variables:

```env
# --- OCR / Document Parsing Backend ---
# Options: pypdfium (default), docling (requires .[ocr-docling]), ollama_vlm, passthrough
SITR_OCR_BACKEND=pypdfium
SITR_OCR_MODEL=qwen2.5vl:7b
SITR_OCR_AUTO_ORIENT=true
SITR_OCR_RENDER_SCALE=3.0
SITR_CLEAN_OCR_MARKDOWN=true

# --- PII Detection Backends ---
# Comma-separated list or JSON: arabic_regex, privacy_filter, ollama_llm, presidio
SITR_DETECTOR_BACKENDS=arabic_regex
SITR_PRIVACY_FILTER_MODEL=openai/privacy-filter

# --- Decision Engine Backend ---
# Options: heuristic, laya
SITR_DECISION_BACKEND=heuristic
SITR_LAYA_MODEL=convaiinnovations/laya-multilingual

# --- Local Ollama ---
SITR_OLLAMA_BASE_URL=http://localhost:11434
SITR_OLLAMA_MODEL=qwen2.5:7b

# --- Confidence Thresholds ---
SITR_REDACT_THRESHOLD=0.85
SITR_KEEP_THRESHOLD=0.25

# --- Persistent Policies & Custom Rules ---
SITR_POLICIES_PATH=data/policies.json
SITR_CUSTOM_RULES_PATH=data/custom_rules.json

# --- Toggleable Human Review & Correction Logging ---
SITR_REVIEW_LOG_ENABLED=true
# Options: full, overrides_only, anonymized, off
SITR_REVIEW_LOG_MODE=full
# Options: sqlite, jsonl
SITR_REVIEW_LOG_FORMAT=sqlite
SITR_REVIEW_LOG_PATH=data/corrections.sqlite

# --- Storage ---
SITR_DATA_DIR=data
```

### Review Logging Modes (`SITR_REVIEW_LOG_MODE`)

| Mode | Behavior |
|---|---|
| `full` | Logs the complete review event including `span_text` and surrounding `context_window` locally. |
| `overrides_only` | Logs only human corrections (`OVERRIDE_*`, `MANUAL_ADD_MISSED`, `LABEL_CHANGED`, `REVIEW_RESOLVED`); ignores routine confirmations. |
| `anonymized` | Logs event metadata, decisions, and labels only (`span_text=None`, `context_window=None`). |
| `off` | Writes nothing and creates no log file (same as `SITR_REVIEW_LOG_ENABLED=false`). |

---

## CLI Usage

```bash
# Inspect environment, installed extras, active backends, and local Ollama status
sitr check-env

# Start the interactive Web UI and FastAPI server
sitr serve --host 127.0.0.1 --port 8000

# Redact a document directly from the command line
# CLI export is fail-closed: it succeeds only when no REVIEW spans remain
# (use the Web UI to resolve them first) and the leak scan is clean.
sitr redact samples/sample_contract_ar.md --out redacted.md --mapping-out map.json

# Export local human corrections as JSONL for evaluation or fine-tuning
sitr export-corrections --out corrections.jsonl
```

Common override flags for `sitr serve` and `sitr redact`:
`--ocr`, `--detectors`, `--decision`, `--review-log-mode`. The legacy `--force` flag on `redact` is deprecated and ignored: the Fail-Closed Security Gate cannot be bypassed — unresolved `REVIEW` spans or leak-scan findings always reject the export (exit code 2, no files written). Resolve reviews in the Web UI (`sitr serve`) or via persistent policies.

---

## Interactive Web UI Workflow

1. **Ingest:** Upload a document (`.pdf`, `.png`, `.jpg`, `.md`, `.txt`), paste text, or click **Load Sample**.
2. **Inspect in Rendered Markdown Preview:** Switch freely between **Preview** (rendered headings, tables, and RTL/LTR layout) and **Raw MD**:
   - **Red (`REDACT`):** Scheduled for consistent pseudonymization.
   - **Amber (`REVIEW`):** Ambiguous span—must be resolved before export unlocks.
   - **Green (`KEEP`):** Preserved as-is.
3. **Decide, Bulk-Apply, or Save Policies:** Click any span to confirm or override it (`Redact` / `Keep` / `Change Label`), apply the decision to **all spans of that label in the document**, or save it as a **permanent policy** in the **Policies** drawer.
4. **Manage Custom Rules:** Open the **Custom Rules** drawer to add `exact`, `contains`, or `regex` rules, import/export `.json` rule files, and click **Re-analyze** to immediately refresh spans.
5. **Catch Missed Entities:** Highlight any undetected sensitive text in the viewer and click **Add as Sensitive** (recorded as `MANUAL_ADD_MISSED`).
6. **Export Safely:** Once unresolved `REVIEW` spans reach `0`, **Export Redacted Markdown** unlocks—displaying rendered redacted Markdown (with Raw MD toggle), automated `leak_warnings` status, the local mapping table, and download buttons for `.md` and `mapping.json`.

---

## Testing

```bash
.venv/bin/pytest -v
```

All test fixtures in `tests/` and `samples/` are 100% synthetic.

---

## Documentation & Community

- [Research & Technical Architecture](docs/RESEARCH_AND_ARCHITECTURE.md)
- [Licenses & Tooling Matrix](docs/LICENSES.md)
- [Roadmap](ROADMAP.md)
- [Contributing Guide](CONTRIBUTING.md)
- [Security Policy](SECURITY.md)
- [License (Apache-2.0)](LICENSE)
