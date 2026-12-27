"""Lightweight PDF text extraction backend using pypdfium2 (Apache-2.0/BSD-3)."""

from __future__ import annotations

import logging
from pathlib import Path

from sitr.ocr.base import OCRBackend

logger = logging.getLogger(__name__)


class PyPdfiumOCR(OCRBackend):
    """Extracts text pages from PDF files via pypdfium2."""

    name = "pypdfium"

    def extract_markdown(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".md", ".txt"}:
            return path.read_text(encoding="utf-8")

        try:
            import pypdfium2 as pdfium  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RuntimeError(
                "pypdfium2 is required for the 'pypdfium' OCR backend. "
                "Install it with: pip install pypdfium2"
            ) from exc

        pdf = pdfium.PdfDocument(str(path))
        pages: list[str] = []
        try:
            for idx in range(len(pdf)):
                page = pdf[idx]
                textpage = page.get_textpage()
                text = textpage.get_text_range()
                if text and text.strip():
                    pages.append(text.strip())
                textpage.close()
                page.close()
        finally:
            pdf.close()

        if not pages:
            # Fail visibly (not silently empty): a scanned/image-only PDF has
            # no embedded text layer for this backend to read.
            logger.warning(
                "pypdfium extracted no text from '%s': the PDF appears to be "
                "scanned/image-only. Enable the 'docling' or 'ollama_vlm' OCR "
                "backend (SITR_OCR_BACKEND) to transcribe it.",
                path.name,
            )
            return ""
        if len(pages) == 1:
            return pages[0]
        return "\n\n---\n\n".join(pages)
