# Contributing to Sitr (سِتر)

Thank you for your interest in contributing to **Sitr**. Whether you are improving Arabic or English PII detection, strengthening OCR layout fidelity, refining the review UI, or fixing documentation, your contributions are welcome.

---

## Development Setup

Sitr targets **Python 3.11+** (**Python 3.12** recommended) and uses [`uv`](https://github.com/astral-sh/uv) for fast virtual environment and dependency management.

```bash
# 1. Clone the repository
git clone https://github.com/<org>/sitr.git
cd sitr

# 2. Create and activate a virtual environment
uv venv --python 3.12
source .venv/bin/activate

# 3. Install core and development dependencies in editable mode
uv pip install -e ".[dev]"

# 4. Copy the example environment file
cp .env.example .env

# 5. Run the test suite
.venv/bin/pytest -v
```

### Optional Extras

Install only the optional extras relevant to the backend you are working on:

```bash
uv pip install -e ".[ocr-docling]"     # Docling PDF/image parsing (MIT)
uv pip install -e ".[privacy-filter]"  # OpenAI Privacy Filter (Apache-2.0)
uv pip install -e ".[laya]"            # Laya decision engine (Apache-2.0)
uv pip install -e ".[presidio]"        # Microsoft Presidio (MIT)
```

---

## Project Layout

```text
src/sitr/
├── api.py              # FastAPI endpoints for analysis, review, policies, rules, and export
├── cli.py              # Typer CLI (serve, redact, check-env, export-corrections)
├── cleaning.py         # Post-OCR Markdown normalization and scanner/watermark artifact cleanup
├── config.py           # Pydantic settings (SITR_* environment variables)
├── pipeline.py         # End-to-end orchestration, overlap resolution, and fail-closed export gate
├── pseudonymizer.py    # Consistent placeholder substitution and post-redaction leak check
├── review_log.py       # Toggleable SQLite/JSONL human correction logger
├── schemas.py          # Core Pydantic data models
├── ocr/                # Pluggable OCR/parsing backends (pypdfium, docling, ollama_vlm, passthrough, orientation.py)
├── detectors/          # Pluggable PII detectors (arabic_regex, custom_rules, privacy_filter, ollama_llm, presidio)
├── decision/           # Decision engines (heuristic, laya) and persistent policies (policies.py)
└── static/             # Local Web UI (HTML/JS/CSS with rendered Markdown preview, policies, and custom rules)

tests/                  # Pytest unit and integration tests (100% synthetic fixtures)
samples/                # Synthetic sample contracts for local testing
docs/                   # Technical architecture and license matrix
```

---

## Contribution Guidelines

### 1. Strict Permissive License Policy (Apache-2.0 Core)

Sitr is licensed under **Apache-2.0**. To keep Sitr commercially usable and legally straightforward to embed:

- **Do not** add GPL, AGPL, LGPL, or revenue-gated RAIL-M dependencies (such as `PyMuPDF` / `fitz`, `marker-pdf`, or `surya-ocr`) to `pyproject.toml` core dependencies or default extras.
- Only introduce dependencies with permissive licenses (**Apache-2.0**, **MIT**, **BSD-2/3-Clause**, **ISC**, or **PSF**).
- If you add a new dependency or optional extra, document its license and role in [`docs/LICENSES.md`](docs/LICENSES.md).

### 2. Synthetic Data Only (Zero Real PII)

- **Never commit real contracts, scanned IDs, client documents, or production review logs.**
- All fixtures in `samples/` and `tests/` must be **100% synthetic** using clearly fictional names, IBANs, phone numbers, and monetary amounts.

### 3. Preserve Security Guarantees

- Do not weaken the **Fail-Closed Security Gate** (`SecurityGateError` / `HTTP 409 Conflict` when unresolved `REVIEW` spans remain).
- Keep all frontend Markdown/span rendering strictly **XSS-safe** (escape untrusted HTML before rendering).
- Keep Sitr **local-first**: never introduce external network calls, telemetry, or remote document uploads in the default pipeline.

### 4. Code Style & Testing

- Follow standard Python type annotations (`from __future__ import annotations`) and clean Pydantic v2 models.
- Add or update unit tests in `tests/` for every new detector rule, OCR improvement, API endpoint, or bug fix.
- Ensure `.venv/bin/pytest -v` passes completely before opening a pull request.
- When updating user-facing features or `.env` settings in `README.md`, please update `README.ar.md` as well (or note in your PR if you need help with the Arabic translation).

### 5. Commit & Pull Request Conventions

We recommend concise [Conventional Commits](https://www.conventionalcommits.org/):

- `feat(detectors): add support for custom regex rules`
- `fix(ocr): normalize 90-degree rotated scanned PDF pages`
- `docs(readme): document persistent label policies`
- `test(api): verify 409 conflict on unresolved review spans`

In your pull request description, include:
1. **What changed and why** (link to an issue if applicable).
2. **How you tested it** (pytest output and any manual UI/CLI verification).
3. **License check** confirming any new dependency is permissive.

---

## Reporting Security Issues

Please do **not** report security vulnerabilities in public GitHub issues. Follow the responsible disclosure process in [`SECURITY.md`](SECURITY.md).
