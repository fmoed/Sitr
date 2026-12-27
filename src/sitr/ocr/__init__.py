"""OCR backend factory and exports."""

from __future__ import annotations

from sitr.config import SitrSettings
from sitr.ocr.base import OCRBackend
from sitr.ocr.docling_ocr import DoclingOCR
from sitr.ocr.ollama_vlm import OllamaVLMOCR
from sitr.ocr.orientation import (
    OrientationResult,
    detect_page_orientation,
    normalize_image_orientation,
)
from sitr.ocr.passthrough import PassthroughOCR
from sitr.ocr.pypdfium_ocr import PyPdfiumOCR


def build_ocr_backend(settings: SitrSettings) -> OCRBackend:
    """Instantiate the configured OCR backend from SitrSettings."""
    backend = settings.ocr_backend
    auto_orient = bool(getattr(settings, "ocr_auto_orient", True))
    if backend == "passthrough":
        return PassthroughOCR()
    if backend == "pypdfium":
        return PyPdfiumOCR()
    if backend == "docling":
        return DoclingOCR(auto_orient=auto_orient)
    if backend == "ollama_vlm":
        return OllamaVLMOCR(
            base_url=settings.ollama_base_url,
            model=settings.ocr_model,
            render_scale=settings.ocr_render_scale,
            max_concurrency=settings.ocr_max_concurrency,
            preprocess_scans=settings.ocr_preprocess_scans,
            deskew_scans=bool(getattr(settings, "ocr_deskew_scans", False)),
            auto_orient=auto_orient,
        )
    raise ValueError(f"Unsupported OCR backend: {backend}")


__all__ = [
    "DoclingOCR",
    "OCRBackend",
    "OllamaVLMOCR",
    "OrientationResult",
    "PassthroughOCR",
    "PyPdfiumOCR",
    "build_ocr_backend",
    "detect_page_orientation",
    "normalize_image_orientation",
]
