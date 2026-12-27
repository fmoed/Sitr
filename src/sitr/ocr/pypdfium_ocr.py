"""Lightweight PDF text extraction backend using pypdfium2 (Apache-2.0/BSD-3)."""

from __future__ import annotations

import logging
from pathlib import Path

from sitr.ocr.base import OCRBackend

logger = logging.getLogger(__name__)


class PyPdfiumOCR(OCRBackend):
    """Extracts text pages from PDF files via pypdfium2.

    Fail-closed contract: this backend reads *embedded text layers only*.
    A scanned/image-only PDF has no text layer, so extracting ``""`` would
    silently produce an empty document downstream. Instead:

    - zero-page PDFs and PDFs where **no** page has a text layer raise
      ``RuntimeError`` directing the caller to a real OCR/VLM backend;
    - individual pages without a text layer (blank or scanned pages in a
      mixed document) are skipped with a loud warning naming the page, so
      the gap is visible in logs instead of silently dropping content.
    """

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
        empty_pages: list[int] = []
        try:
            total_pages = len(pdf)
            for idx in range(total_pages):
                page = pdf[idx]
                try:
                    textpage = page.get_textpage()
                    try:
                        text = textpage.get_text_range()
                    finally:
                        textpage.close()
                finally:
                    page.close()
                if text and text.strip():
                    pages.append(text.strip())
                else:
                    empty_pages.append(idx + 1)
        finally:
            pdf.close()

        if total_pages == 0:
            raise RuntimeError(
                f"PyPdfiumOCR: '{path.name}' contains no pages; nothing to extract."
            )
        if empty_pages:
            logger.warning(
                "PyPdfiumOCR: %d/%d page(s) of '%s' have no embedded text layer "
                "and were skipped (blank or scanned/image-only pages): %s. "
                "Use SITR_OCR_BACKEND=docling or ollama_vlm to OCR scanned pages.",
                len(empty_pages),
                total_pages,
                path.name,
                empty_pages,
            )
        if not pages:
            raise RuntimeError(
                f"PyPdfiumOCR extracted no text from '{path.name}': the PDF has "
                "no embedded text layer on any page (scanned/image-only PDF). "
                "This backend cannot OCR scans — set "
                "SITR_OCR_BACKEND=docling or SITR_OCR_BACKEND=ollama_vlm."
            )
        if len(pages) == 1:
            return pages[0]
        return "\n\n---\n\n".join(pages)
