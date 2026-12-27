"""Ollama Vision-Language Model OCR backend (e.g., qwen2.5vl:7b)."""

from __future__ import annotations

import base64
import io
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

from sitr.ocr.base import OCRBackend
from sitr.ocr.orientation import deskew_image, normalize_image_orientation

logger = logging.getLogger(__name__)

_OCR_PROMPT = (
    "You are a precision document OCR and layout-preservation engine. "
    "Transcribe this document page into clean, faithful GitHub-flavored Markdown.\n"
    "Strict Table & Layout Rules:\n"
    "1. Preserve natural top-to-bottom reading order on this page. Keep totals, "
    "subtotals, and summary boxes immediately where they appear — never relocate "
    "summary blocks to the end of the page or omit them.\n"
    "2. Render every table as a valid GitHub-flavored Markdown pipe table (`| col |`). "
    "Preserve EVERY row, column, and cell in exact order — never drop final line items, "
    "never duplicate column headers, and keep empty cells as blank (`| |`) so column "
    "alignment never shifts.\n"
    "3. Ignore repeating page headers, footers, page numbers, scanner edge marks, "
    "and diagonal/background watermarks even when a watermark crosses over a table row; "
    "still transcribe all underlying table text and numbers accurately.\n"
    "4. Preserve English and Arabic text, numbers, currency amounts, IBANs, codes, "
    "hyphenated dates (e.g., 28-Feb-2027), spaced units (e.g., 1 Day, LOT), and "
    "signatures verbatim without merging words or dropping punctuation.\n"
    "5. Render Arabic tables in logical right-to-left (RTL) word order. "
    "Preserve dates and numbers verbatim in their original order without reversing them "
    "(for example, keep YYYY/MM/DD dates exactly as YYYY/MM/DD).\n"
    "6. Mark genuinely unreadable, blurred, or heavily stamped text as [غير واضح].\n"
    "7. Return ONLY the Markdown content with no commentary or wrapping code fences."
)


class OllamaVLMOCR(OCRBackend):
    """Renders PDF pages / images to PNG and transcribes them via Ollama VLM."""

    name = "ollama_vlm"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen2.5vl:7b",
        timeout: float = 120.0,
        render_scale: float = 3.0,
        max_concurrency: int = 2,
        preprocess_scans: bool = False,
        deskew_scans: bool = False,
        auto_orient: bool = True,
        max_retries: int = 2,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.render_scale = render_scale
        self.max_concurrency = max(1, int(max_concurrency))
        self.preprocess_scans = preprocess_scans
        self.deskew_scans = deskew_scans
        self.auto_orient = auto_orient
        self.max_retries = max(0, int(max_retries))

    def extract_markdown(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".md", ".txt"}:
            return path.read_text(encoding="utf-8")

        images_b64 = self._load_pages_as_base64(path)
        if len(images_b64) > 1 and self.max_concurrency > 1:
            workers = min(self.max_concurrency, len(images_b64))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                pages_md = list(
                    executor.map(
                        lambda item: self._call_ollama_vlm(item[1], page_num=item[0]),
                        enumerate(images_b64, start=1),
                    )
                )
        else:
            pages_md = [
                self._call_ollama_vlm(img_b64, page_num=idx)
                for idx, img_b64 in enumerate(images_b64, start=1)
            ]

        empty_pages = [i + 1 for i, md in enumerate(pages_md) if not md.strip()]
        if pages_md and len(empty_pages) == len(pages_md):
            raise RuntimeError(
                f"Ollama VLM OCR produced no text for '{path.name}' on any "
                f"page (model '{self.model}'); refusing to emit an empty "
                "document that would pass the export gate."
            )
        if empty_pages:
            logger.warning(
                "Ollama VLM OCR returned empty transcription for page(s) %s "
                "of '%s' (blank pages?); continuing with %d transcribed page(s).",
                empty_pages,
                path.name,
                len(pages_md) - len(empty_pages),
            )
            pages_md = [md for md in pages_md if md.strip()]
        if len(pages_md) <= 1:
            return pages_md[0] if pages_md else ""
        return "\n\n---\n\n".join(pages_md)

    def _preprocess_image(self, pil_image: Any) -> Any:
        """Autocontrast + light sharpening for scanned legibility, preserving color.

        VLMs are trained on natural color pages; forced grayscale discards
        cues (stamps, highlights, handwriting color) and aggressive
        sharpening can break thin strokes. Contrast normalization is the
        broadly-safe step; binarization/grayscale are not applied here
        (see docs/COMPARISON_AND_RESEARCH.ar.md §4).
        """
        try:
            from PIL import ImageEnhance  # type: ignore[import-untyped]
        except ImportError:
            return pil_image
        # Derive ONE contrast curve from luminance percentiles and apply the
        # same LUT to every channel: per-channel autocontrast would stretch
        # each channel independently and destroy hues (e.g. red stamps).
        gray = pil_image.convert("L")
        histogram = gray.histogram()
        total = sum(histogram)
        if not total:
            return pil_image.convert("RGB")

        def _percentile(fraction: float) -> int:
            target = fraction * total
            running = 0
            for value, count in enumerate(histogram):
                running += count
                if running >= target:
                    return value
            return 255

        lo, hi = _percentile(0.01), _percentile(0.99)
        rgb = pil_image.convert("RGB")
        if hi > lo:
            lut = [
                max(0, min(255, round((v - lo) * 255 / (hi - lo)))) for v in range(256)
            ]
            rgb = rgb.point(lut * 3)
        return ImageEnhance.Sharpness(rgb).enhance(1.3)

    def _prepare_page_image(self, pil_image: Any, *, apply_exif: bool) -> Any:
        """Normalize orientation (if enabled) and optionally preprocess a page image."""
        img = pil_image
        if self.auto_orient:
            img, _ = normalize_image_orientation(img, apply_exif=apply_exif)
        if self.deskew_scans:
            img, _correction = deskew_image(img)
        if self.preprocess_scans:
            img = self._preprocess_image(img)
        return img

    def _load_pages_as_base64(self, path: Path) -> list[str]:
        suffix = path.suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
            raw_bytes = path.read_bytes()
            if self.auto_orient or self.preprocess_scans or self.deskew_scans:
                try:
                    from PIL import Image  # type: ignore[import-untyped]

                    with Image.open(io.BytesIO(raw_bytes)) as img:
                        processed = self._prepare_page_image(img, apply_exif=True)
                        buf = io.BytesIO()
                        processed.save(buf, format="PNG")
                        raw_bytes = buf.getvalue()
                except Exception:
                    pass
            return [base64.b64encode(raw_bytes).decode("ascii")]

        if suffix == ".pdf":
            try:
                import pypdfium2 as pdfium  # type: ignore[import-untyped]
            except ImportError as exc:
                raise RuntimeError(
                    "pypdfium2 is required to render PDF pages for Ollama VLM OCR. "
                    "Install it with: pip install pypdfium2"
                ) from exc

            pdf = pdfium.PdfDocument(str(path))
            encoded: list[str] = []
            try:
                for idx in range(len(pdf)):
                    page = pdf[idx]
                    bitmap = page.render(scale=self.render_scale)
                    pil_image = bitmap.to_pil()
                    pil_image = self._prepare_page_image(pil_image, apply_exif=False)
                    buf = io.BytesIO()
                    pil_image.save(buf, format="PNG")
                    encoded.append(base64.b64encode(buf.getvalue()).decode("ascii"))
                    page.close()
            finally:
                pdf.close()
            return encoded

        raise ValueError(f"Unsupported file type for OllamaVLMOCR: {suffix}")

    def _call_ollama_vlm(self, image_b64: str, page_num: int) -> str:
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": _OCR_PROMPT,
            "images": [image_b64],
            "stream": False,
            "options": {
                "temperature": 0.0,
                "num_predict": 4096,
            },
        }
        last_exc: httpx.HTTPError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = httpx.post(url, json=payload, timeout=self.timeout)
                response.raise_for_status()
                data = response.json()
                return str(data.get("response", "")).strip()
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(0.5 * (attempt + 1))

        raise RuntimeError(
            f"Failed to reach Ollama VLM at {self.base_url} using model '{self.model}' "
            f"(page {page_num}): {last_exc}"
        ) from last_exc
