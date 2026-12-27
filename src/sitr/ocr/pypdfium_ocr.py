"""Lightweight PDF text extraction backend using pypdfium2 (Apache-2.0/BSD-3)."""

from __future__ import annotations

from pathlib import Path

from sitr.ocr.base import OCRBackend, OCRExtractionResult

_MIN_TEXT_NON_WS_CHARS = 30
_MIN_IMAGE_COVERAGE_RATIO = 0.25


def _page_image_coverage(page: object, pdfium_raw: object | None) -> float:
    """Estimate fraction of page area covered by embedded raster image objects."""
    try:
        page_w, page_h = page.get_size()  # type: ignore[attr-defined]
        page_area = float(page_w) * float(page_h)
        if page_area <= 0.0:
            return 0.0
    except Exception:
        return 0.0

    filter_arg = None
    if pdfium_raw is not None:
        image_type = getattr(pdfium_raw, "FPDF_PAGEOBJ_IMAGE", None)
        if image_type is not None:
            filter_arg = [image_type]

    try:
        objects = list(page.get_objects(filter=filter_arg))  # type: ignore[attr-defined]
    except Exception:
        return 0.0

    if not objects:
        return 0.0

    total_img_area = 0.0
    for obj in objects:
        try:
            left, bottom, right, top = obj.get_bounds()
            area = max(0.0, float(right) - float(left)) * max(0.0, float(top) - float(bottom))
            total_img_area += area
        except Exception:
            # Conservative fallback: if an image exists but bounds fail, treat as significant.
            return 1.0

    return min(1.0, total_img_area / page_area)


class PyPdfiumOCR(OCRBackend):
    """Extracts embedded text pages from PDF files via pypdfium2.

    Detects scanned / image-only pages (low embedded text + large raster image
    coverage) and returns them in ``OCRExtractionResult.unreadable_pages`` so
    the security gate can fail closed instead of silently passing blank output.
    """

    name = "pypdfium"

    def extract_markdown(self, path: Path) -> str:
        return self.extract_with_diagnostics(path).markdown

    def extract_with_diagnostics(self, path: Path) -> OCRExtractionResult:
        suffix = path.suffix.lower()
        if suffix in {".md", ".txt"}:
            return OCRExtractionResult(markdown=path.read_text(encoding="utf-8"))

        try:
            import pypdfium2 as pdfium  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RuntimeError(
                "pypdfium2 is required for the 'pypdfium' OCR backend. "
                "Install it with: pip install pypdfium2"
            ) from exc

        try:
            import pypdfium2.raw as pdfium_raw  # type: ignore[import-untyped]
        except Exception:
            pdfium_raw = None

        pdf = pdfium.PdfDocument(str(path))
        pages: list[str] = []
        unreadable_pages: list[int] = []
        total_non_ws = 0
        page_count = len(pdf)

        try:
            for idx in range(page_count):
                page_num = idx + 1
                page = pdf[idx]
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_range() or ""
                    non_ws_chars = len("".join(text.split()))
                    total_non_ws += non_ws_chars

                    if non_ws_chars < _MIN_TEXT_NON_WS_CHARS:
                        coverage = _page_image_coverage(page, pdfium_raw)
                        if coverage >= _MIN_IMAGE_COVERAGE_RATIO:
                            unreadable_pages.append(page_num)

                    if text.strip():
                        pages.append(text.strip())
                finally:
                    textpage.close()
                    page.close()
        finally:
            pdf.close()

        # Fail closed if the entire PDF yielded zero extractable characters.
        if page_count > 0 and total_non_ws == 0 and not unreadable_pages:
            unreadable_pages = list(range(1, page_count + 1))

        warnings: list[str] = []
        if unreadable_pages:
            pages_str = ", ".join(str(p) for p in unreadable_pages)
            warnings.append(
                f"PyPdfium found {len(unreadable_pages)} page(s) with missing or scanned-only "
                f"text layer (pages: {pages_str}). Enable --ocr docling or --ocr ollama_vlm "
                "to extract them."
            )

        markdown = pages[0] if len(pages) == 1 else ("\n\n---\n\n".join(pages) if pages else "")
        return OCRExtractionResult(
            markdown=markdown,
            unreadable_pages=unreadable_pages,
            warnings=warnings,
        )
