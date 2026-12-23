"""Tests for page orientation detection, normalization, and Docling integration."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image, ImageDraw

from sitr.ocr.docling_ocr import DoclingOCR
from sitr.ocr.orientation import (
    apply_rotation_cw,
    build_upright_pdf_if_needed,
    detect_page_orientation,
    detect_pdf_page_rotations,
    normalize_image_orientation,
)


def _make_text_page_image(
    width: int = 420,
    height: int = 600,
    *,
    num_lines: int = 18,
    include_table: bool = False,
) -> Image.Image:
    """Create a synthetic upright portrait document page with crisp horizontal text lines."""
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)

    y = 40
    for idx in range(num_lines):
        # Simulate words along a horizontal baseline with realistic inter-word spaces.
        x = 36
        line_end = width - 40 if idx % 4 != 3 else int(width * 0.65)
        while x + 28 < line_end:
            word_w = 24 + ((idx * 13 + x) % 30)
            draw.rectangle([x, y, min(x + word_w, line_end), y + 8], fill=(20, 20, 20))
            x += word_w + 10
        y += 24
        if y > height - 60:
            break

    if include_table:
        top = 260
        bottom = 480
        draw.rectangle([32, top, width - 32, bottom], outline=(30, 30, 30), width=2)
        for col_x in (140, 260):
            draw.line([(col_x, top), (col_x, bottom)], fill=(40, 40, 40), width=1)
        for row_y in range(top + 36, bottom, 36):
            draw.line([(32, row_y), (width - 32, row_y)], fill=(40, 40, 40), width=1)

    return img


class TestOrientationDetection:
    def test_upright_portrait_page_detected_as_zero_rotation(self) -> None:
        img = _make_text_page_image()
        res = detect_page_orientation(img)
        assert res.rotation_cw == 0
        assert res.horizontal_score > res.vertical_score
        assert res.reason == "upright_horizontal_text_lines"

    def test_sideways_scanned_page_detected_and_normalized_upright(self) -> None:
        upright = _make_text_page_image()
        # Simulate a portrait page scanned sideways (90 deg CW -> landscape).
        sideways = apply_rotation_cw(upright, 90)
        assert sideways.size[0] > sideways.size[1]

        res = detect_page_orientation(sideways)
        assert res.rotation_cw == 270
        assert res.vertical_score > res.horizontal_score
        assert res.reason == "sideways_vertical_text_lines"

        fixed, norm_res = normalize_image_orientation(sideways, apply_exif=False)
        assert norm_res.rotation_cw == 270
        assert fixed.size[1] > fixed.size[0]
        # Re-running detection on the fixed page must report upright (0).
        recheck = detect_page_orientation(fixed)
        assert recheck.rotation_cw == 0

    def test_table_page_upright_vs_sideways(self) -> None:
        upright_table = _make_text_page_image(include_table=True)
        assert detect_page_orientation(upright_table).rotation_cw == 0

        sideways_table = apply_rotation_cw(upright_table, 90)
        assert detect_page_orientation(sideways_table).rotation_cw == 270

    def test_blank_and_tiny_images_are_not_rotated(self) -> None:
        blank = Image.new("RGB", (400, 600), color=(255, 255, 255))
        res_blank = detect_page_orientation(blank)
        assert res_blank.rotation_cw == 0
        assert res_blank.reason == "insufficient_or_saturated_ink"

        tiny = Image.new("RGB", (10, 10), color=(0, 0, 0))
        res_tiny = detect_page_orientation(tiny)
        assert res_tiny.rotation_cw == 0
        assert res_tiny.reason == "image_too_small"

    def test_apply_rotation_cw_validates_degrees(self) -> None:
        img = Image.new("RGB", (100, 200), color=(255, 255, 255))
        assert apply_rotation_cw(img, 0).size == (100, 200)
        assert apply_rotation_cw(img, 90).size == (200, 100)
        assert apply_rotation_cw(img, 180).size == (100, 200)
        assert apply_rotation_cw(img, 270).size == (200, 100)
        with pytest.raises(ValueError, match="rotation_cw"):
            apply_rotation_cw(img, 45)

    def test_exif_transpose_applied_before_heuristic(self) -> None:
        upright = _make_text_page_image()
        # Store sideways pixels with EXIF Orientation=8 (270 CW / 90 CCW needed).
        sideways = apply_rotation_cw(upright, 90)
        exif = sideways.getexif()
        exif[274] = 8  # Orientation tag: rotate 90 CCW to display upright.

        import io

        buf = io.BytesIO()
        sideways.save(buf, format="JPEG", exif=exif.tobytes())
        buf.seek(0)
        with Image.open(buf) as loaded:
            normalized, res = normalize_image_orientation(loaded, apply_exif=True)
            assert normalized.size[1] > normalized.size[0]
            assert res.rotation_cw == 0


class TestPdfOrientationNormalization:
    def test_upright_pdf_returns_none_without_rewriting(self, tmp_path: Path) -> None:
        p1 = _make_text_page_image()
        p2 = _make_text_page_image(include_table=True)
        pdf_path = tmp_path / "upright.pdf"
        p1.save(str(pdf_path), format="PDF", save_all=True, append_images=[p2])

        tmp_pdf, results = build_upright_pdf_if_needed(pdf_path)
        assert tmp_pdf is None
        assert len(results) == 2
        assert all(r.rotation_cw == 0 for r in results)

    def test_sideways_pdf_creates_upright_temp_pdf(self, tmp_path: Path) -> None:
        p1 = apply_rotation_cw(_make_text_page_image(), 90)
        p2 = apply_rotation_cw(_make_text_page_image(include_table=True), 90)
        pdf_path = tmp_path / "sideways.pdf"
        p1.save(str(pdf_path), format="PDF", save_all=True, append_images=[p2])

        tmp_pdf, results = build_upright_pdf_if_needed(pdf_path, render_scale=1.5)
        try:
            assert tmp_pdf is not None
            assert tmp_pdf.exists()
            assert [r.rotation_cw for r in results] == [270, 270]

            rechecked = detect_pdf_page_rotations(tmp_pdf)
            assert [r.rotation_cw for r in rechecked] == [0, 0]
        finally:
            if tmp_pdf is not None:
                tmp_pdf.unlink(missing_ok=True)


class TestDoclingOCRIntegration:
    def test_docling_extract_auto_orients_sideways_pdf_and_cleans_temp(
        self, tmp_path: Path
    ) -> None:
        sideways_img = apply_rotation_cw(_make_text_page_image(), 90)
        pdf_path = tmp_path / "sideways_scan.pdf"
        sideways_img.save(str(pdf_path), format="PDF")

        converted_paths: list[Path] = []
        fake_result = MagicMock()
        fake_result.document.export_to_markdown.return_value = "# Extracted"

        fake_converter = MagicMock()

        def fake_convert(path_str: str):
            p = Path(path_str)
            converted_paths.append(p)
            assert p.exists()
            return fake_result

        fake_converter.convert.side_effect = fake_convert

        backend = DoclingOCR(auto_orient=True, images_scale=1.5)
        with patch.object(backend, "_get_converter", return_value=fake_converter):
            md = backend.extract_markdown(pdf_path)

        assert md == "# Extracted"
        assert len(converted_paths) == 1
        assert converted_paths[0] != pdf_path
        # Temp file must be deleted after conversion.
        assert not converted_paths[0].exists()

    def test_docling_extract_skips_auto_orient_when_disabled(self, tmp_path: Path) -> None:
        sideways_img = apply_rotation_cw(_make_text_page_image(), 90)
        pdf_path = tmp_path / "sideways_scan.pdf"
        sideways_img.save(str(pdf_path), format="PDF")

        fake_result = MagicMock()
        fake_result.document.export_to_markdown.return_value = "# Raw"
        fake_converter = MagicMock()
        fake_converter.convert.return_value = fake_result

        backend = DoclingOCR(auto_orient=False)
        with patch.object(backend, "_get_converter", return_value=fake_converter):
            md = backend.extract_markdown(pdf_path)

        assert md == "# Raw"
        fake_converter.convert.assert_called_once_with(str(pdf_path))
