"""Passthrough OCR backend for plain-text and Markdown files."""

from __future__ import annotations

from pathlib import Path

from sitr.ocr.base import OCRBackend


class PassthroughOCR(OCRBackend):
    """Reads UTF-8 text or Markdown directly without invoking OCR."""

    name = "passthrough"

    def extract_markdown(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")
