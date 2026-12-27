"""Lightweight page orientation detection and normalization for OCR backends.

Uses pure Pillow (HPND/MIT-compatible) projection-profile heuristics so sideways
scanned PDFs and camera-rotated images are normalized upright before OCR/VLM
extraction with zero heavy dependencies.
"""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_VALID_ROTATIONS = {0, 90, 180, 270}


@dataclass(frozen=True)
class OrientationResult:
    """Result of heuristic orientation analysis for a single document page."""

    rotation_cw: int
    horizontal_score: float
    vertical_score: float
    confidence: float
    reason: str


def apply_rotation_cw(pil_image: Any, rotation_cw: int) -> Any:
    """Rotate a Pillow image clockwise by 0, 90, 180, or 270 degrees losslessly."""
    degrees = int(rotation_cw) % 360
    if degrees not in _VALID_ROTATIONS:
        raise ValueError(f"rotation_cw must be one of 0, 90, 180, 270 (got {rotation_cw})")
    if degrees == 0:
        return pil_image

    from PIL import Image  # type: ignore[import-untyped]

    if degrees == 90:
        return pil_image.transpose(Image.Transpose.ROTATE_270)
    if degrees == 180:
        return pil_image.transpose(Image.Transpose.ROTATE_180)
    # 270 degrees clockwise == 90 degrees counter-clockwise.
    return pil_image.transpose(Image.Transpose.ROTATE_90)


def _profile_oscillation_score(profile: list[float]) -> float:
    """Measure normalized line-vs-gap oscillation energy of a 1D ink density profile.

    Text lines separated by whitespace gaps create high adjacent-step variation
    and high variance along the axis perpendicular to the text baseline.
    """
    n = len(profile)
    if n < 4:
        return 0.0
    mean_val = sum(profile) / n
    if mean_val <= 1e-6:
        return 0.0
    variance = sum((v - mean_val) ** 2 for v in profile) / n
    diff_energy = sum((profile[i + 1] - profile[i]) ** 2 for i in range(n - 1)) / (n - 1)
    # Combine variance and step-transition energy, normalized by mean^2 so
    # overall ink darkness does not bias horizontal vs. vertical comparison.
    return (variance + 2.0 * diff_energy) / (mean_val * mean_val + 1e-6)


def detect_page_orientation(
    pil_image: Any,
    *,
    max_probe_dim: int = 360,
    landscape_ratio_threshold: float = 1.15,
    portrait_ratio_threshold: float = 1.50,
    default_sideways_cw: int = 270,
) -> OrientationResult:
    """Detect whether a document page image is upright (0) or sideways (90/270).

    Compares horizontal vs. vertical ink-density projection oscillation on a
    downscaled grayscale copy:
    - Upright text has horizontal baselines -> high row-to-row oscillation.
    - Sideways text (rotated 90/270 deg) has vertical baselines -> high
      column-to-column oscillation.

    When sideways text is detected, returns ``default_sideways_cw`` (270 deg CW,
    i.e. 90 deg counter-clockwise, the standard correction for landscape-fed
    office scanner PDFs).
    """
    if default_sideways_cw not in {90, 270}:
        raise ValueError("default_sideways_cw must be 90 or 270")

    width, height = pil_image.size
    if width < 16 or height < 16:
        return OrientationResult(0, 0.0, 0.0, 0.0, "image_too_small")

    gray = pil_image.convert("L")
    scale = min(1.0, float(max_probe_dim) / float(max(width, height)))
    probe_w = max(16, int(round(width * scale)))
    probe_h = max(16, int(round(height * scale)))
    if (probe_w, probe_h) != (width, height):
        from PIL import Image  # type: ignore[import-untyped]

        gray = gray.resize((probe_w, probe_h), Image.Resampling.BILINEAR)

    pixels = gray.tobytes()
    total_pixels = probe_w * probe_h
    if total_pixels == 0:
        return OrientationResult(0, 0.0, 0.0, 0.0, "empty_image")

    # Estimate background brightness from the 85th percentile to handle both
    # bright white scans and slightly shaded gray copier scans.
    sorted_vals = sorted(pixels)
    bg_level = sorted_vals[int(total_pixels * 0.85)]
    threshold = min(215, max(80, int(bg_level * 0.82)))

    row_counts = [0] * probe_h
    col_counts = [0] * probe_w
    ink_total = 0

    for y in range(probe_h):
        row_offset = y * probe_w
        row_ink = 0
        for x in range(probe_w):
            if pixels[row_offset + x] < threshold:
                row_ink += 1
                col_counts[x] += 1
        row_counts[y] = row_ink
        ink_total += row_ink

    ink_ratio = ink_total / total_pixels
    if ink_ratio < 0.004 or ink_ratio > 0.85:
        return OrientationResult(0, 0.0, 0.0, 0.0, "insufficient_or_saturated_ink")

    row_density = [c / probe_w for c in row_counts]
    col_density = [c / probe_h for c in col_counts]

    h_score = _profile_oscillation_score(row_density)
    v_score = _profile_oscillation_score(col_density)

    if h_score <= 1e-9 and v_score <= 1e-9:
        return OrientationResult(0, h_score, v_score, 0.0, "flat_profiles")

    is_landscape = width > height
    threshold_ratio = landscape_ratio_threshold if is_landscape else portrait_ratio_threshold

    if v_score > h_score * threshold_ratio:
        ratio = v_score / max(h_score, 1e-9)
        confidence = min(1.0, (ratio - 1.0) / (ratio + 1.0))
        return OrientationResult(
            rotation_cw=default_sideways_cw,
            horizontal_score=h_score,
            vertical_score=v_score,
            confidence=confidence,
            reason="sideways_vertical_text_lines",
        )

    ratio = h_score / max(v_score, 1e-9)
    confidence = min(1.0, max(0.0, (ratio - 1.0) / (ratio + 1.0)))
    return OrientationResult(
        rotation_cw=0,
        horizontal_score=h_score,
        vertical_score=v_score,
        confidence=confidence,
        reason="upright_horizontal_text_lines",
    )


def normalize_image_orientation(
    pil_image: Any,
    *,
    apply_exif: bool = True,
    default_sideways_cw: int = 270,
) -> tuple[Any, OrientationResult]:
    """Normalize a Pillow image upright using EXIF metadata + projection heuristics."""
    img = pil_image
    if apply_exif:
        try:
            from PIL import ImageOps  # type: ignore[import-untyped]

            img = ImageOps.exif_transpose(img)
        except Exception:
            pass

    result = detect_page_orientation(img, default_sideways_cw=default_sideways_cw)
    if result.rotation_cw != 0:
        img = apply_rotation_cw(img, result.rotation_cw)
    return img, result


def _row_oscillation_score(gray_probe: Any) -> float:
    """Row-profile oscillation of a small grayscale probe (horizontal text = high)."""
    width, height = gray_probe.size
    data = gray_probe.tobytes()
    rows: list[float] = []
    for y in range(height):
        base = y * width
        ink = 0
        for x in range(width):
            if data[base + x] < 200:
                ink += 1
        rows.append(ink / width if width else 0.0)
    return _profile_oscillation_score(rows)


def estimate_skew_correction_degrees(
    pil_image: Any,
    *,
    max_angle_degrees: float = 5.0,
    step_degrees: float = 0.5,
    max_probe_dim: int = 240,
) -> float:
    """Estimate the small-angle rotation (PIL CCW degrees) that makes text horizontal.

    Searches ±``max_angle_degrees`` on a downscaled probe, scoring each
    candidate by row-profile oscillation (maximal when text lines are
    horizontal). Returns 0.0 for blank/saturated images and when the best
    correction is negligible. Research basis: skew above ~0.5–1° measurably
    degrades OCR line segmentation, and rotating it back recovers most of
    the loss (see docs/COMPARISON_AND_RESEARCH.ar.md §4).
    """
    if max_angle_degrees <= 0 or step_degrees <= 0:
        raise ValueError("max_angle_degrees and step_degrees must be positive")
    width, height = pil_image.size
    if width < 16 or height < 16:
        return 0.0
    from PIL import Image

    gray = pil_image.convert("L")
    scale = min(1.0, float(max_probe_dim) / float(max(width, height)))
    if scale < 1.0:
        gray = gray.resize(
            (max(16, int(round(width * scale))), max(16, int(round(height * scale)))),
            Image.Resampling.BILINEAR,
        )
    histogram = gray.histogram()
    total = sum(histogram)
    if not total:
        return 0.0
    ink_ratio = sum(histogram[:200]) / total
    if ink_ratio < 0.004 or ink_ratio > 0.85:
        return 0.0

    best_correction, best_score = 0.0, -1.0
    steps = int(round(max_angle_degrees / step_degrees))
    for k in range(-steps, steps + 1):
        candidate = k * step_degrees
        probe = (
            gray
            if candidate == 0
            else gray.rotate(candidate, resample=Image.Resampling.BILINEAR, fillcolor=255)
        )
        score = _row_oscillation_score(probe)
        if score > best_score:
            best_correction, best_score = candidate, score
    return float(best_correction)


def deskew_image(
    pil_image: Any,
    *,
    min_correction_degrees: float = 0.5,
    max_angle_degrees: float = 5.0,
) -> tuple[Any, float]:
    """Rotate ``pil_image`` by the estimated small skew correction, if worthwhile.

    Returns ``(image, applied_correction_degrees)``; the original image is
    returned unchanged (correction 0.0) when |correction| is below threshold.
    """
    correction = estimate_skew_correction_degrees(pil_image, max_angle_degrees=max_angle_degrees)
    if abs(correction) < min_correction_degrees:
        return pil_image, 0.0
    from PIL import Image

    fill = 255 if pil_image.mode == "L" else (255, 255, 255)
    return (
        pil_image.rotate(correction, resample=Image.Resampling.BICUBIC, fillcolor=fill),
        correction,
    )


def detect_pdf_page_rotations(
    pdf_path: Path,
    *,
    sample_scale: float = 1.0,
) -> list[OrientationResult]:
    """Inspect every page of a PDF at low resolution and return OrientationResults."""
    import pypdfium2 as pdfium  # type: ignore[import-untyped]

    pdf = pdfium.PdfDocument(str(pdf_path))
    results: list[OrientationResult] = []
    try:
        for idx in range(len(pdf)):
            page = pdf[idx]
            try:
                bitmap = page.render(scale=sample_scale)
                pil_image = bitmap.to_pil()
                results.append(detect_page_orientation(pil_image))
            finally:
                page.close()
    finally:
        pdf.close()
    return results


def build_upright_pdf_if_needed(
    pdf_path: Path,
    *,
    render_scale: float = 2.0,
    sample_scale: float = 1.0,
) -> tuple[Path | None, list[OrientationResult]]:
    """Create a temporary upright PDF if any page is detected as sideways.

    Returns ``(None, results)`` when all pages are already upright so callers can
    pass the original PDF path directly with zero rewriting overhead.
    """
    results = detect_pdf_page_rotations(pdf_path, sample_scale=sample_scale)
    if not results or all(r.rotation_cw == 0 for r in results):
        return None, results

    import pypdfium2 as pdfium  # type: ignore[import-untyped]

    pdf = pdfium.PdfDocument(str(pdf_path))
    rendered_pages: list[Any] = []
    try:
        for idx, orientation in enumerate(results):
            page = pdf[idx]
            try:
                bitmap = page.render(scale=render_scale)
                pil_image = bitmap.to_pil().convert("RGB")
                if orientation.rotation_cw != 0:
                    pil_image = apply_rotation_cw(pil_image, orientation.rotation_cw)
                rendered_pages.append(pil_image)
            finally:
                page.close()
    finally:
        pdf.close()

    if not rendered_pages:
        return None, results

    tmp = tempfile.NamedTemporaryFile(
        prefix="sitr_upright_",
        suffix=".pdf",
        delete=False,
    )
    tmp_path = Path(tmp.name)
    tmp.close()

    dpi = float(round(72.0 * render_scale))
    rendered_pages[0].save(
        str(tmp_path),
        format="PDF",
        resolution=dpi,
        save_all=True,
        append_images=rendered_pages[1:],
    )
    rotated_pages = [i + 1 for i, r in enumerate(results) if r.rotation_cw != 0]
    logger.info(
        "Auto-oriented %d sideways page(s) (%s) in '%s' into temporary PDF '%s'.",
        len(rotated_pages),
        rotated_pages,
        pdf_path.name,
        tmp_path.name,
    )
    return tmp_path, results
