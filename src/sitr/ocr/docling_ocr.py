"""Docling OCR backend (MIT license) with lazy import."""

from __future__ import annotations

import logging
import tempfile
import time
from pathlib import Path
from typing import Any

from sitr.ocr.base import OCRBackend
from sitr.ocr.orientation import (
    build_upright_pdf_if_needed,
    normalize_image_orientation,
)

logger = logging.getLogger(__name__)


class DoclingOCR(OCRBackend):
    """Converts PDFs and images to structured Markdown using Docling."""

    name = "docling"

    def __init__(
        self,
        *,
        auto_orient: bool = True,
        images_scale: float = 2.0,
    ) -> None:
        self._converter: Any = None
        self.auto_orient = auto_orient
        self.images_scale = float(images_scale)

    def _build_converter(self) -> Any:
        try:
            from docling.document_converter import DocumentConverter  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Docling is not installed. Install optional OCR support with:\n"
                '  pip install -e ".[ocr-docling]"\n'
                "Or set SITR_OCR_BACKEND=pypdfium or SITR_OCR_BACKEND=ollama_vlm."
            ) from exc

        try:
            from docling.datamodel.base_models import InputFormat  # type: ignore[import-not-found]
            from docling.datamodel.pipeline_options import (  # type: ignore[import-not-found]
                PdfPipelineOptions,
                TableFormerMode,
                TableStructureOptions,
            )
            from docling.document_converter import PdfFormatOption  # type: ignore[import-not-found]

            pipeline_options = PdfPipelineOptions(
                do_ocr=True,
                do_table_structure=True,
                images_scale=self.images_scale,
                table_structure_options=TableStructureOptions(
                    mode=TableFormerMode.ACCURATE,
                    do_cell_matching=True,
                ),
            )
            return DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
                }
            )
        except Exception as exc:
            logger.warning(
                "Falling back to default Docling DocumentConverter options: %s", exc
            )
            return DocumentConverter()

    def _get_converter(self) -> Any:
        if self._converter is None:
            logger.info(
                "Initializing Docling DocumentConverter — on first run, Hugging Face "
                "model weights (~1-2 GB) may be downloaded and cached locally."
            )
            init_start = time.perf_counter()
            self._converter = self._build_converter()
            logger.info(
                "Docling DocumentConverter ready in %.2fs.",
                time.perf_counter() - init_start,
            )
        return self._converter

    def _prepare_oriented_input(self, path: Path) -> tuple[Path, Path | None]:
        """Return (path_to_convert, optional_temp_file_to_cleanup)."""
        if not self.auto_orient:
            return path, None

        suffix = path.suffix.lower()
        if suffix == ".pdf":
            try:
                tmp_pdf, _ = build_upright_pdf_if_needed(
                    path, render_scale=self.images_scale
                )
                if tmp_pdf is not None:
                    return tmp_pdf, tmp_pdf
            except Exception as exc:
                logger.warning("PDF auto-orientation skipped for '%s': %s", path.name, exc)
            return path, None

        if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
            try:
                from PIL import Image  # type: ignore[import-untyped]

                with Image.open(path) as img:
                    normalized, orientation = normalize_image_orientation(
                        img, apply_exif=True
                    )
                    if orientation.rotation_cw != 0 or normalized is not img:
                        tmp = tempfile.NamedTemporaryFile(
                            prefix="sitr_upright_",
                            suffix=".png",
                            delete=False,
                        )
                        tmp_path = Path(tmp.name)
                        tmp.close()
                        normalized.save(tmp_path, format="PNG")
                        return tmp_path, tmp_path
            except Exception as exc:
                logger.warning(
                    "Image auto-orientation skipped for '%s': %s", path.name, exc
                )

        return path, None

    def extract_markdown(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".md", ".txt"}:
            return path.read_text(encoding="utf-8")

        converter = self._get_converter()
        logger.info("Docling OCR started for '%s'.", path.name)
        start = time.perf_counter()
        target_path, temp_path = self._prepare_oriented_input(path)
        try:
            result = converter.convert(str(target_path))
            try:
                markdown = result.document.export_to_markdown(image_placeholder="")
            except TypeError:
                markdown = result.document.export_to_markdown()
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
        if not markdown or not markdown.strip():
            raise RuntimeError(
                f"Docling OCR produced no text for '{path.name}' (empty result). "
                "The file may be blank or undecodable; refusing to emit an "
                "empty document that would pass the export gate."
            )
        logger.info(
            "Docling OCR finished for '%s' in %.2fs (%d chars).",
            path.name,
            time.perf_counter() - start,
            len(markdown),
        )
        return markdown
