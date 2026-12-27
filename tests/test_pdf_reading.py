"""Batch-5 PDF-reading proofs: mixed scanned pages fail closed, small-angle
deskew estimation, and color-preserving VLM preprocessing."""

from __future__ import annotations

import zlib
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw

from sitr.ocr.ollama_vlm import OllamaVLMOCR
from sitr.ocr.orientation import deskew_image, estimate_skew_correction_degrees
from sitr.config import SitrSettings
from sitr.ocr.pypdfium_ocr import PyPdfiumOCR
from sitr.pipeline import SecurityGateError, SitrPipeline


def _text_lines_image(width: int = 800, height: int = 1000, angle: float = 0.0) -> Image.Image:
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    for y in range(60, height - 60, 36):
        x = 60
        while x < width - 60:
            draw.rectangle([x, y, x + 46, y + 13], fill=(20, 20, 20))
            x += 70
    if angle:
        img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=(255, 255, 255))
    return img


def _write_pdf(path: Path, objects: list[bytes]) -> Path:
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{num} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_start}\n%%EOF\n"
    ).encode()
    path.write_bytes(bytes(out))
    return path


def _write_mixed_pdf(path: Path) -> Path:
    """Page 1: born-digital text layer. Page 2: raster image only (scanned)."""
    text_stream = b"BT /F1 24 Tf 72 720 Td (john@example.com) Tj ET"
    # 100x100 DeviceGray raster: white with black bars (visible ink).
    pixels = bytearray()
    for y in range(100):
        row = bytearray([255] * 100)
        if 10 <= y < 20 or 40 <= y < 50:
            row[10:90] = bytes([0] * 80)
        pixels += row
    compressed = zlib.compress(bytes(pixels))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 7 0 R >> >> >>",
        b"<< /Length " + str(len(text_stream)).encode() + b" >>\nstream\n" + text_stream + b"\nendstream",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R "
        b"/Resources << /XObject << /Im1 8 0 R >> >> >>",
        b"<< /Length 34 >>\nstream\nq 612 0 0 792 0 0 cm /Im1 Do Q\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /XObject /Subtype /Image /Width 100 /Height 100 "
        b"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /Length "
        + str(len(compressed)).encode() + b" >>\nstream\n" + compressed + b"\nendstream",
    ]
    return _write_pdf(path, objects)


class TestScannedPageDiagnostics:
    """Unreadable (scanned) pages surface via OCRExtractionResult diagnostics
    and block the export gate — never silently dropped. (Adopted from main;
    supersedes the earlier ink-render exception approach.)"""

    def test_mixed_pdf_flags_only_scanned_page(self, tmp_path: Path) -> None:
        pdf_path = _write_mixed_pdf(tmp_path / "mixed.pdf")
        result = PyPdfiumOCR().extract_with_diagnostics(pdf_path)
        assert result.unreadable_pages == [2]
        assert "john@example.com" in result.markdown
        assert result.warnings

    def test_blank_raster_pdf_all_pages_unreadable(self, tmp_path: Path) -> None:
        pdf_path = tmp_path / "blank.pdf"
        Image.new("RGB", (400, 500), "white").save(str(pdf_path), format="PDF", resolution=72.0)
        result = PyPdfiumOCR().extract_with_diagnostics(pdf_path)
        assert result.unreadable_pages == [1]
        assert result.markdown == ""

    def test_mixed_pdf_export_blocked_even_with_force(self, tmp_path: Path) -> None:
        pdf_path = _write_mixed_pdf(tmp_path / "mixed.pdf")
        settings = SitrSettings(
            ocr_backend="pypdfium",
            detector_backends=["arabic_regex"],
            review_log_enabled=False,
            data_dir=tmp_path / "data",
            policies_path=tmp_path / "policies.json",
            custom_rules_path=tmp_path / "custom_rules.json",
        )
        pipeline = SitrPipeline(settings)
        doc = pipeline.ingest_file(pdf_path)
        assert doc.unreadable_pages == [2]
        with pytest.raises(SecurityGateError) as exc_info:
            pipeline.export_redacted(doc)
        assert exc_info.value.unreadable_pages == [2]
        assert exc_info.value.reason == "unreadable"
        with pytest.raises(SecurityGateError):
            pipeline.export_redacted(doc, force=True)


class TestDeskew:
    def test_upright_page_needs_no_correction(self) -> None:
        correction = estimate_skew_correction_degrees(_text_lines_image(angle=0))
        assert abs(correction) <= 0.5

    def test_clockwise_tilt_detected(self) -> None:
        correction = estimate_skew_correction_degrees(_text_lines_image(angle=3))
        assert -3.6 <= correction <= -2.4

    def test_counterclockwise_tilt_detected(self) -> None:
        correction = estimate_skew_correction_degrees(_text_lines_image(angle=-2))
        assert 1.4 <= correction <= 2.6

    def test_deskew_image_applies_only_above_threshold(self) -> None:
        tilted = _text_lines_image(angle=3)
        _, applied = deskew_image(tilted)
        assert applied != 0.0
        straight = _text_lines_image(angle=0)
        img, applied_straight = deskew_image(straight)
        assert applied_straight == 0.0
        assert img is straight

    def test_blank_image_has_no_skew(self) -> None:
        assert estimate_skew_correction_degrees(Image.new("RGB", (200, 200), "white")) == 0.0


class TestVlmPreprocessing:
    def test_preprocess_preserves_color(self) -> None:
        img = Image.new("RGB", (100, 100), "white")
        draw = ImageDraw.Draw(img)
        draw.rectangle([10, 10, 60, 60], fill=(220, 20, 20))  # strongly red block
        processed = OllamaVLMOCR()._preprocess_image(img)
        assert processed.mode == "RGB"
        red, green, blue = processed.getpixel((35, 35))
        assert red > green + 50 and red > blue + 50

    def test_deskew_wired_into_prepare_when_enabled(self) -> None:
        ocr = OllamaVLMOCR(auto_orient=False, deskew_scans=True)
        img = _text_lines_image()
        with patch("sitr.ocr.ollama_vlm.deskew_image", return_value=(img, -3.0)) as mock:
            out = ocr._prepare_page_image(img, apply_exif=False)
        mock.assert_called_once()
        assert out is img
