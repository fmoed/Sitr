# Licenses & Tooling Matrix — Sitr

**Sitr** itself is licensed under the permissive **[Apache-2.0](../LICENSE)** license. Its default stack is designed to remain completely free of strong copyleft (GPL/AGPL) obligations and revenue- or funding-gated commercial restrictions, so the project can be embedded, customized, and deployed locally or commercially with legal clarity.

---

## 1. Default Permissive Stack

Every default and recommended optional component in `pyproject.toml` uses a permissive license (**Apache-2.0 / MIT / BSD-3-Clause**):

| Tool / Library | Role in Sitr | License | Commercial Use | Notes |
|---|---|---|---|---|
| **Sitr** | Core engine, Web UI, and CLI | **Apache-2.0** | Allowed | Permissive license with patent grant and notice requirement. |
| **Docling** (`ocr-docling`) | PDF/image-to-Markdown conversion | **MIT** | Allowed | Default high-quality, commercially flexible OCR/parsing backend. |
| **PaddleOCR / PaddleOCR-VL** | Multilingual OCR engine (optional/external) | **Apache-2.0** | Allowed | Permissive and suitable for commercial deployment with license notice. |
| **pypdfium2** | PDF reading and rendering (safe replacement for PyMuPDF) | **Apache-2.0 / BSD-3-Clause** | Allowed | Wraps Google's permissively licensed PDFium engine. |
| **FastAPI** | HTTP API and local server | **MIT** | Allowed | Permissive and lightweight. |
| **OpenAI Privacy Filter** (`privacy-filter`) | Bidirectional PII detection (1.5B/50M active, 128K context) | **Apache-2.0** | Allowed | Open weights; optional extra installed via `[privacy-filter]`. |
| **Laya** (`NandhaKishorM/laya`) | Non-autoregressive System 1 decision engine with calibrated probabilities | **Apache-2.0** | Allowed | Optional extra installed via `[laya]`. |
| **Microsoft Presidio** (`presidio`) | Additional PII detection/redaction | **MIT** | Allowed | Optional extra installed via `[presidio]`. |
| **Ollama** | Local LLM / VLM runtime | **MIT** | Allowed | Called over local HTTP (`localhost:11434`). |

---

## 2. Restricted Alternatives (Excluded from the Default Stack)

> **Note:** The following tools are **not** included in Sitr's default dependencies or `pyproject.toml` extras. They are documented here to explain why they were excluded and to help teams make informed legal decisions.

| Tool / Project | License | Restriction Summary | Why Excluded by Default |
|---|---|---|---|
| **Marker / Surya** (`datalab-to/marker`) | Code: **GPL-3.0**<br>Weights: **Modified AI Pubs Open RAIL-M** | GPL-3.0 enforces copyleft on distribution. The model weights are free only for research, personal use, and startups **under $5M in funding and under $5M in prior-year annual revenue** (a commercial license is required above those thresholds or when competing with Datalab's hosted service). | Conflicts with our goal of keeping a fully permissive **Apache-2.0 / MIT** stack usable by any organization without revenue caps. |
| **PyMuPDF** (`fitz`) | **AGPL-3.0** (dual commercial license) | **Network copyleft:** Any web app, API, or SaaS integrating PyMuPDF and serving users over a network must open-source its entire backend under AGPL-3.0 unless a commercial license is purchased from Artifex. | Risk of license contamination for FastAPI-based services; Sitr uses **`pypdfium2` (Apache-2.0 / BSD-3)** instead. |

---

## 3. When a Commercial or Restricted Tool May Be Justified

An organization may still choose to purchase a commercial license (such as an **Artifex PyMuPDF** license or a **Datalab Commercial License**) or adopt a specialized paid tool in cases such as:

1. **Complex Arabic PDF-to-Markdown accuracy:** Internal benchmarks on real contracts (following the `KITAB-Bench` methodology) show that `Docling` or `Ollama VLM` do not meet accuracy requirements for nested tables or legacy fonts.
2. **High-throughput enterprise SLAs:** Requirements for formal vendor support or very high batch-conversion throughput.
3. **Internal-only deployment or explicit commercial licensing:** The organization deploys strictly internally or purchases a commercial license that explicitly removes AGPL/RAIL-M restrictions.

In all cases, **no GPL/AGPL package should be merged into Sitr's core codebase** without explicit legal review.
