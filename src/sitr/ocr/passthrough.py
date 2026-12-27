"""Passthrough OCR backend for plain-text and Markdown files."""

from __future__ import annotations

from pathlib import Path

from sitr.ocr.base import OCRBackend


class PassthroughOCR(OCRBackend):
    """Reads UTF-8 text or Markdown directly without invoking OCR.

    Fail-closed: an empty/whitespace-only file raises ``ValueError``
    instead of flowing downstream as a zero-span, gate-passing document.
    """

    name = "passthrough"

    def extract_markdown(self, path: Path) -> str:
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            raise ValueError(
                f"PassthroughOCR: input file '{path.name}' is empty or "
                "whitespace-only; refusing to ingest an empty document."
            )
        return text
