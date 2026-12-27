"""Lightweight PDF text extraction backend using pypdfium2 (Apache-2.0/BSD-3)."""

from __future__ import annotations

import logging
from pathlib import Path

from sitr.ocr.base import OCRBackend

logger = logging.getLogger(__name__)

# Ink coverage above this fraction of a rendered page means the page has
# visible content (mirrors the orientation module's insufficient-ink bound).
_VISIBLE_CONTENT_INK_RATIO = 0.004


def _ink_ratio(pil_image) -> float:
    """Fraction of dark (<200 gray) pixels in a rendered page image."""
    gray = pil_image.convert("L")
    histogram = gray.histogram()
    total = sum(histogram)
    return sum(histogram[:200]) / total if total else 0.0


def _rendered_page_has_visible_content(page, *, scale: float = 1.0) -> bool:
    """True iff rendering this (text-less) page shows visible ink."""
    bitmap = page.render(scale=scale)
    try:
        return _ink_ratio(bitmap.to_pil()) > _VISIBLE_CONTENT_INK_RATIO
    except Exception:  # pragma: no cover - render failures are treated as unknown/blank
        return False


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
        blank_pages: list[int] = []
        scanned_pages: list[int] = []
        try:
            total_pages = len(pdf)
            for idx in range(total_pages):
                page = pdf[idx]
                text = ""
                has_visible_content = False
                try:
                    textpage = page.get_textpage()
                    try:
                        text = textpage.get_text_range() or ""
                    finally:
                        textpage.close()
                    if not text.strip():
                        # Distinguish a genuinely blank page from a scanned
                        # content page: the latter must NOT be skipped.
                        has_visible_content = _rendered_page_has_visible_content(page)
                finally:
                    page.close()
                if text.strip():
                    pages.append(text.strip())
                elif has_visible_content:
                    scanned_pages.append(idx + 1)
                else:
                    blank_pages.append(idx + 1)
        finally:
            pdf.close()

        if total_pages == 0:
            raise RuntimeError(
                f"PyPdfiumOCR: '{path.name}' contains no pages; nothing to extract."
            )
        if scanned_pages:
            raise RuntimeError(
                f"PyPdfiumOCR: page(s) {scanned_pages} of '{path.name}' have visible "
                "content but no embedded text layer (scanned/image-only pages). "
                "Extracting only the text-layer pages would silently lose that "
                "content — re-run with SITR_OCR_BACKEND=docling or "
                "SITR_OCR_BACKEND=ollama_vlm so every page is OCR'd."
            )
        if blank_pages:
            logger.warning(
                "PyPdfiumOCR: %d/%d page(s) of '%s' are blank (no text layer, "
                "no visible content) and were skipped: %s.",
                len(blank_pages),
                total_pages,
                path.name,
                blank_pages,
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
