# Security Policy

Sitr is a privacy-focused document redaction engine. We take security, data-leakage bugs, and XSS/injection issues seriously.

---

## Supported Versions

| Version | Supported |
|---|---|
| `0.1.x` (current `main`) | Yes |

---

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues.**

Instead, please report them privately using one of the following methods:

1. **GitHub Security Advisories (Preferred):** Use the **"Report a vulnerability"** button in the repository's **Security** tab to submit a private advisory.
2. **Direct Maintainer Contact:** If private advisories are unavailable, contact the repository maintainers directly via the contact email listed on the repository owner's GitHub profile.

Please include:
- A clear description of the vulnerability and its potential impact (e.g., PII leak bypass, XSS in the review viewer, path traversal, or security gate bypass).
- Step-by-step reproduction instructions using **100% synthetic data** (never send real personal data or real contracts).
- Your Python version, OS, and relevant `SITR_*` configuration settings.

### Response Timeline

- **Acknowledgement:** Within 72 hours.
- **Triage & Assessment:** Within 7 days.
- **Fix & Coordinated Disclosure:** We will work with you to validate a fix and coordinate public disclosure once a patched release is available.

---

## Security Model & Guarantees

Sitr is designed around the following core security properties:

1. **Local-First Execution:** Document parsing, PII detection, pseudonymization, and `mapping.json` generation happen locally on your machine. Sitr does not include telemetry or default cloud API calls.
2. **Fail-Closed Security Gate:** Exporting redacted Markdown is blocked (`HTTP 409 Conflict` / `SecurityGateError`) whenever any `REVIEW` span remains unresolved (unless explicitly overridden via `--force` in CLI mode).
3. **Post-Redaction Leak Check:** After consistent pseudonymization, Sitr scans the exported text to flag residual occurrences of redacted strings (`leak_warnings`).
4. **Elimination of PDF Glyph-Position Leaks:** Phase 1 exports clean reconstructed Markdown rather than modifying PDF text layers in place, avoiding `TJ` glyph-position inference attacks (PoPETs 2023).
5. **XSS-Safe Review UI:** Untrusted document text and Markdown are escaped/sanitized before rendering in the browser preview.

---

## Known Limitations & Out-of-Scope Threats (Phase 1)

- **Visual PII in Images/Scans:** Handwritten signatures, official stamps, logos, and QR codes embedded in scanned PDFs/images are not automatically masked in Phase 1 (planned for Phase 2).
- **Explicit `--force` Override:** Using `sitr redact --force` intentionally bypasses the human review gate and should not be used for high-assurance disclosures without subsequent human review.
- **External Model Endpoints:** If you point `SITR_OLLAMA_BASE_URL` at a remote server rather than `http://localhost:11434`, document text will be transmitted to that endpoint.
- **Local Host Security:** Sitr binds to `127.0.0.1` by default and assumes a trusted local workstation. Do not expose `sitr serve` directly to the public internet without authentication and TLS termination.

---

## Operator Hardening Tips

- **Protect local artifacts:** Treat exported `mapping.json` files and `data/corrections.sqlite` logs as sensitive data, as they contain original unredacted text when `SITR_REVIEW_LOG_MODE=full` or `overrides_only`.
- **Zero-retention logging:** For strict compliance environments, set `SITR_REVIEW_LOG_MODE=anonymized` (drops `span_text` and `context_window`) or `SITR_REVIEW_LOG_ENABLED=false` (disables logging completely).
- **Verify `leak_warnings`:** Always inspect `leak_warnings` in the UI or CLI output before sharing exported Markdown with external LLMs or third parties.
