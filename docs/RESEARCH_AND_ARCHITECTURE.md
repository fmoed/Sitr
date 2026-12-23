# Research & Technical Architecture — Sitr

> **Sitr** is a local-first, open-source (Apache-2.0) engine for redacting and pseudonymizing sensitive data (PII & sensitive business data) in Arabic and bilingual contracts and documents before sharing them with Large Language Models (LLMs) or external parties.

---

## 1. Research Synthesis

Sitr's design is grounded in five verified academic and regulatory references that explain why traditional "black box" redaction tools fail and how to build a safe, Arabic-aware redaction pipeline:

### 1.1 PDF Glyph-Position Leaks — PoPETs 2023

- **Reference:** Maxwell Bland, Anushya Iyer, Kirill Levchenko, *"Story Beyond the Eye: Glyph Positions Break PDF Text Redaction"*, *Proceedings on Privacy Enhancing Technologies (PoPETs)*, 2023.
- **Core finding:** Even PDF redaction tools that genuinely delete the underlying text (so it can no longer be copied or pasted) can remain **unsafe**. PDFs rely on precise glyph positioning instructions (such as the `TJ` text-showing operator and kerning offsets). When a name or phrase is deleted while surrounding characters stay in their original positions, those characters retain horizontal offsets that leak the width, length, and identity of the redacted text.
- **Practical impact:** The authors evaluated 11 widely used tools and tens of thousands of government documents, successfully recovering hundreds of redactions from FOIA releases, investigative reports, and court filings.
- **Architectural takeaway for Sitr:**
  - In **Phase 1**, Sitr exports **clean, fully reconstructed Markdown** rather than mutating PDF objects in place, eliminating the glyph-coordinate layer and hidden metadata completely.
  - In **Phase 2**, PDF redaction must rely on **pixel-level rasterization (round-trip redaction)** and rebuilding clean pages rather than drawing black rectangles over text.

### 1.2 UK Information Commissioner's Office Guidance — UK ICO (July 31, 2025)

- **Reference:** UK Information Commissioner's Office (ICO), *"Disclosing documents to the public securely: hidden personal information and how to avoid an accidental breach"*, published **31 July 2025**.
- **Core recommendations:**
  - Cosmetic techniques (drawing a black box or changing font color to match the background) are **ineffective** and routinely lead to accidental breaches.
  - When dedicated native redaction tools are unavailable, the ICO recommends **round-trip redaction**: cover sensitive regions, flatten pages to a static raster image (e.g., BMP/TIFF/PNG) to destroy hidden text layers and metadata, and rebuild a clean document.
  - **Mandatory post-redaction checks:** copy-paste test, search test, metadata scrubbing, and **human review**.
- **Architectural takeaway for Sitr:** Enforce a **Fail-Closed Security Gate** that blocks export while unresolved `REVIEW` items remain, and run an automated **Leak Check** after pseudonymization before delivering output.

### 1.3 KITAB-Bench for Arabic Document Understanding — ACL 2025

- **Reference:** *"KITAB-Bench: A Comprehensive Multi-Domain Benchmark for Arabic OCR and Document Understanding"*, *Findings of the Association for Computational Linguistics (ACL 2025)* (MBZUAI et al.).
- **Scope:** **8,809 samples** across **9 primary domains** and **36 subdomains**, covering layout detection, line recognition, tables, chart-to-JSON conversion, Arabic numerals, and **PDF-to-Markdown** conversion.
- **Key challenges observed:**
  - Vision-Language Models (VLMs) outperform traditional OCR engines by roughly **60% lower Character Error Rate (CER)** on average.
  - Even the strongest models still face a clear bottleneck in **Arabic PDF-to-Markdown** (around **65% accuracy** on complex layouts involving nested tables, diverse fonts, Eastern/Western numerals, and tatweel/kashida).
- **Architectural takeaway for Sitr:** Because Arabic OCR is not yet infallible, relying on a single model or blind automation is unsafe. Sitr pairs **pluggable OCR backends** with an **interactive human-in-the-loop review layer** that shows full context and supports adding missed spans (`MANUAL_ADD_MISSED`).

### 1.4 OpenAI Privacy Filter — arXiv:2608.18274 & arXiv:2608.02616

- **Reference 1 (Model Card):** *Model Card for OpenAI Privacy Filter* (`arXiv:2608.18274`).
- **Reference 2 (Independent Evaluation):** *OpenAI Privacy Filter: A Cross-Lingual, Cross-Domain PII Evaluation Across 32 Benchmarks* (`arXiv:2608.02616`, Rohith Uppala) across 32 benchmarks, 14 languages, and 5 domains.
- **Key specifications:**
  - Bidirectional token classifier with **1.5B total parameters / 50M active parameters per token**.
  - **128K-token** context window (Banded Attention + Constrained Viterbi Decoder).
  - **Apache-2.0** license, fully open for commercial use and customization.
  - **8 privacy categories:** `private_person`, `private_email`, `private_phone`, `private_address`, `private_url`, `private_date`, `account_number`, `secret`.
  - **Recall & context bias note:** The model exposes tunable operating points to trade off precision and recall, but it relies heavily on surrounding linguistic context and may lose recall on isolated or terse strings. For that reason, Sitr uses it as an optional layer **alongside** high-recall `arabic_regex` and human review.

### 1.5 Laya Decision Engine — `NandhaKishorM/laya`

- **Reference:** `NandhaKishorM/laya` (Convai Innovations) — **Apache-2.0** license.
- **Architectural characteristics:**
  - Non-autoregressive **System 1** decision engine that returns structured decisions (choice / score / probability) in a **single forward pass** with low latency (~33–38ms on a standard GPU).
  - **Calibrated probabilities:** Trained with reinforcement learning objectives under proper scoring rules to output reliable numeric confidence without text hallucination or LLM JSON-parsing overhead.
  - Supports **100+ languages** via multilingual checkpoints (e.g., `convaiinnovations/laya-multilingual`).
- **Role in Sitr:** Serves as an optional decision backend (`SITR_DECISION_BACKEND=laya`) that classifies each candidate span with its context into `REDACT` / `KEEP` / `REVIEW`, replacing fixed rules (`heuristic`).

---

## 2. Threat Model

**Sitr** addresses two distinct risk classes:

| Threat Class | Description | Examples | How Sitr Mitigates It |
|---|---|---|---|
| **1. Direct Data Extraction** | Sensitive text, hidden layers, or glyph coordinates remain inside the shared file. | Black box over PDF text, copyable text layer, hidden metadata, or inferring word length from `TJ` positions. | Clean **Markdown reconstruction** (Phase 1), automated post-redaction leak check (`leak_warnings`), and pixel-level flattening in Phase 2. |
| **2. Indirect Inference & Re-identification** | Parties or financial values can be re-identified even after direct names are removed. | Leaving Arabic spelled-out amounts (`مائة وخمسون ألف ريال`) after redacting `150,000`, leaving commercial registration/IBAN/phone numbers, or inconsistent placeholders (`[PARTY_1]` vs `[PARTY_2]`). | Specialized Arabic detectors covering **Tafqeet and Eastern/Western numerals**, plus **consistent pseudonymization** that preserves coreference across the contract. |

**Out of Scope for Phase 1:**
- Visual stamps, handwritten signatures, and QR codes embedded inside images/PDFs (planned for Phase 2).
- Cloud storage or remote processing: **Sitr is designed to run completely locally**; the `mapping` table linking placeholders back to original values remains strictly on the user's machine.

---

## 3. Why Phase 1 Is Markdown-Only

1. **Eliminates glyph-position attacks (PoPETs 2023):** Clean Markdown contains no `TJ` coordinates, kerning offsets, or hidden layers.
2. **Immediate LLM readiness:** Procurement and consulting contracts are typically shared as text with LLMs for clause review or risk summarization; Markdown is the ideal format.
3. **Accurate human review:** Highlighting spans (`REDACT` / `REVIEW` / `KEEP`), overriding decisions, and adding missed text are straightforward with exact character offsets.
4. **Structured fine-tuning data:** Capturing human review decisions in a clean text representation creates a solid foundation for improving Arabic detectors later.

---

## 4. Architecture Diagram

```mermaid
flowchart TD
    A["Input Document (PDF / Image / Markdown / Text)"] --> B["OCR / Parsing Layer\n(docling | ollama_vlm | pypdfium | passthrough)"]
    B --> C["Unified Raw Markdown (raw_markdown)"]
    C --> D["Pluggable PII Detectors\narabic_regex | privacy_filter | ollama_llm | presidio"]
    D --> E["Overlap Resolution & Candidate Spans (CandidateSpans)"]
    E --> F["Decision Engine\nheuristic | laya"]
    F --> G{"Threshold Classification\nREDACT / REVIEW / KEEP"}
    G --> H["Interactive Human Review UI (RTL Web UI)\nConfirm / Override Decision / Change Label / Add Missed Span"]
    H --> I[("Optional Correction Log (ReviewLogger)\nfull | overrides_only | anonymized | off\nSQLite / JSONL")]
    H --> J{"Fail-Closed Security Gate\nunresolved REVIEW == 0?"}
    J -- "No (Blocked: HTTP 409 / SecurityGateError)" --> H
    J -- "Yes" --> K["Consistent Pseudonymizer\n[PARTY_1], [AMOUNT_1], [IBAN_1]"]
    K --> L["Automated Canary Leak Check"]
    L --> M["Redacted Markdown Output + Local-Only Mapping Table"]
```

---

## 5. Pluggable Model Architecture

All backends are managed through `SITR_*` environment variables in `.env` (via `SitrSettings` in `src/sitr/config.py`):

| Layer | Variable | Available Options | Default |
|---|---|---|---|
| **OCR / Parsing** | `SITR_OCR_BACKEND` | `pypdfium`, `docling`, `ollama_vlm`, `passthrough` | `pypdfium` |
| **VLM Model** | `SITR_OCR_MODEL` | Any vision model in Ollama | `qwen2.5vl:7b` |
| **PII Detectors** | `SITR_DETECTOR_BACKENDS` | Comma-separated list or JSON: `arabic_regex`, `privacy_filter`, `ollama_llm`, `presidio` | `arabic_regex` |
| **Privacy Filter** | `SITR_PRIVACY_FILTER_MODEL` | Hugging Face model ID | `openai/privacy-filter` |
| **Decision Engine** | `SITR_DECISION_BACKEND` | `heuristic`, `laya` | `heuristic` |
| **Laya Model** | `SITR_LAYA_MODEL` | Hugging Face model ID | `convaiinnovations/laya-multilingual` |
| **Local LLM** | `SITR_OLLAMA_BASE_URL` / `SITR_OLLAMA_MODEL` | Local Ollama server | `http://localhost:11434` / `qwen2.5:7b` |
| **Thresholds** | `SITR_REDACT_THRESHOLD` / `SITR_KEEP_THRESHOLD` | Float values between `0.0` and `1.0` | `0.85` / `0.25` |

### Threshold Rule

- Confidence `>= SITR_REDACT_THRESHOLD` (default `0.85`) → **`REDACT`** (auto-redacted, still reviewable).
- Confidence `<= SITR_KEEP_THRESHOLD` (default `0.25`) → **`KEEP`**.
- Between the two thresholds → **`REVIEW`** (mandatory stop at the security gate until resolved by a human reviewer).

---

## 6. Fail-Closed Security Gate

**Sitr** refuses to export a document unless all safety conditions pass:

1. **Block export on unresolved reviews:** `export_redacted(doc, force=False)` raises `SecurityGateError` (and the HTTP API returns **`HTTP 409 Conflict`**) if the number of unresolved `REVIEW` spans is greater than `0`.
2. **Consistent pseudonymization:** Replacements are applied from the end of the text toward the beginning to prevent offset shifting, and repeated entities of the same type receive the exact same placeholder (`[PARTY_1]`, `[AMOUNT_1]`, `[IBAN_1]`).
3. **Post-redaction leak scan:** The resulting text is scanned to confirm that no redacted value (length `>= 4` characters after whitespace normalization) remains; any match is recorded in `leak_warnings`.

---

## 7. Toggleable Review & Correction Logging

To enable better Arabic detectors through **fine-tuning** without forcing users to store sensitive text, Sitr provides four levels of control via `.env`:

| Variable | Options | Default | Purpose |
|---|---|---|---|
| `SITR_REVIEW_LOG_ENABLED` | `true` / `false` | `true` | Global on/off switch; when `false`, no file is created and no log is written. |
| `SITR_REVIEW_LOG_MODE` | `full`, `overrides_only`, `anonymized`, `off` | `full` | Controls how much data is logged (see modes below). |
| `SITR_REVIEW_LOG_FORMAT` | `sqlite`, `jsonl` | `sqlite` | Local storage format (lazy table/file creation on first write only). |
| `SITR_REVIEW_LOG_PATH` | File path | `data/corrections.sqlite` | Path to the local correction log. |

### Logging Modes (`SITR_REVIEW_LOG_MODE`)

- **`off`**: Nothing is ever written.
- **`overrides_only`**: Logs only actual corrections (`OVERRIDE_KEEP_TO_REDACT`, `OVERRIDE_REDACT_TO_KEEP`, `MANUAL_ADD_MISSED`, `LABEL_CHANGED`, `REVIEW_RESOLVED`) and ignores routine confirmations (`CONFIRMED`).
- **`anonymized`**: Logs only event metadata, decisions, and labels, with `span_text=None` and `context_window=None` so no contract text is retained.
- **`full`**: Logs the full event including `span_text` and `context_window` locally for building future training/evaluation datasets.

Export the log as JSONL ready for analysis or fine-tuning with:

```bash
sitr export-corrections --out corrections.jsonl
```

---

## 8. Phase 2 Roadmap

- **Pixel-level round-trip PDF redaction:** Render every page to a high-resolution raster image (via `pypdfium2`), burn redaction boxes directly into the pixels, and rebuild a clean PDF with no text layer, `TJ` coordinates, or metadata (aligned with PoPETs 2023 and UK ICO 2025).
- **Visual PII detection:**
  - Official company and institutional stamps.
  - Handwritten signatures.
  - QR codes and barcodes that may encode sensitive links or identifiers.
- **Open Arabic fine-tuning recipes:** Leverage opt-in `overrides_only` / `full` logs to fine-tune lightweight local Arabic classifiers.
