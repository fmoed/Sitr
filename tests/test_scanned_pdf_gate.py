"""Tests for fail-closed scanned / image-only PDF detection and security gating."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from typer.testing import CliRunner

from sitr.api import create_app
from sitr.cli import cli
from sitr.config import SitrSettings
from sitr.pipeline import SecurityGateError, SitrPipeline
from sitr.schemas import Decision


def _make_settings(tmp_path: Path, **overrides: object) -> SitrSettings:
    defaults: dict[str, object] = {
        "ocr_backend": "pypdfium",
        "detector_backends": ["arabic_regex"],
        "decision_backend": "heuristic",
        "review_log_enabled": False,
        "data_dir": tmp_path / "data",
        "policies_path": tmp_path / "policies.json",
        "custom_rules_path": tmp_path / "custom_rules.json",
    }
    defaults.update(overrides)
    return SitrSettings(**defaults)  # type: ignore[arg-type]


def _build_pdf(pages: list[dict[str, object]], out_path: Path) -> Path:
    """Build a minimal valid PDF with selectable text, raster image, or blank pages.

    Each entry in ``pages`` is a dict supporting:
      - ``text`` (str | None): ASCII text to draw via Helvetica content stream.
      - ``image`` (bool): whether to embed a full-page raster JPEG XObject.
    """
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")  # placeholder 1
    pages_id = add_obj(b"")    # placeholder 2
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    page_w, page_h = 595, 842

    for spec in pages:
        text = spec.get("text")
        has_image = bool(spec.get("image", False))
        resources: list[bytes] = [f"/Font << /F1 {font_id} 0 R >>".encode("ascii")]
        stream_parts: list[str] = []

        if has_image:
            img = Image.new("RGB", (100, 140), color=(240, 240, 240))
            buf = BytesIO()
            img.save(buf, format="JPEG", quality=80)
            jpeg_bytes = buf.getvalue()
            img_obj = (
                f"<< /Type /XObject /Subtype /Image /Width 100 /Height 140 "
                f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
                f"/Length {len(jpeg_bytes)} >>\nstream\n"
            ).encode("ascii") + jpeg_bytes + b"\nendstream"
            img_id = add_obj(img_obj)
            resources.append(f"/XObject << /Im0 {img_id} 0 R >>".encode("ascii"))
            stream_parts.append(f"q {page_w} 0 0 {page_h} 0 0 cm /Im0 Do Q")

        if isinstance(text, str) and text:
            safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream_parts.append(f"BT /F1 12 Tf 40 780 Td ({safe_text}) Tj ET")

        content_bytes = "\n".join(stream_parts).encode("latin-1")
        content_id = add_obj(
            f"<< /Length {len(content_bytes)} >>\nstream\n".encode("ascii")
            + content_bytes
            + b"\nendstream"
        )
        res_dict = b"<< " + b" ".join(resources) + b" >>"
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R "
            f"/MediaBox [0 0 {page_w} {page_h}] "
            f"/Resources ".encode("ascii")
            + res_dict
            + f" /Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    )

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    out_path.write_bytes(bytes(out))
    return out_path


def test_pure_scanned_pdf_blocks_export(tmp_path: Path) -> None:
    pdf_path = _build_pdf([{"image": True}], tmp_path / "scanned.pdf")
    pipeline = SitrPipeline(_make_settings(tmp_path))
    doc = pipeline.ingest_file(pdf_path)

    assert doc.unreadable_pages == [1]
    assert doc.ocr_warnings
    assert "docling" in doc.ocr_warnings[0] or "ollama_vlm" in doc.ocr_warnings[0]

    with pytest.raises(SecurityGateError) as exc_info:
        pipeline.export_redacted(doc)
    assert exc_info.value.unreadable_pages == [1]
    assert "1" in str(exc_info.value)

    # Fail-Closed reconciliation: `force` is deprecated and can never bypass
    # the gate — not for unreadable pages, not for REVIEW, not for leaks.
    with pytest.raises(SecurityGateError) as forced_exc:
        pipeline.export_redacted(doc, force=True)
    assert forced_exc.value.unreadable_pages == [1]
    assert forced_exc.value.reason == "unreadable"


def test_mixed_pdf_flags_only_scanned_page_with_watermark(tmp_path: Path) -> None:
    pdf_path = _build_pdf(
        [
            {"text": "This synthetic service agreement contains selectable contract text for page one."},
            {"image": True, "text": "Page 2"},
        ],
        tmp_path / "mixed.pdf",
    )
    pipeline = SitrPipeline(_make_settings(tmp_path))
    doc = pipeline.ingest_file(pdf_path)

    assert doc.unreadable_pages == [2]
    assert doc.ocr_warnings

    with pytest.raises(SecurityGateError) as exc_info:
        pipeline.export_redacted(doc)
    assert exc_info.value.unreadable_pages == [2]
    assert "2" in str(exc_info.value)


def test_clean_text_pdf_passes_gate(tmp_path: Path) -> None:
    pdf_path = _build_pdf(
        [
            {"text": "Agreement signed between Falcon Trading LLC and Meridian Logistics Ltd. in 2025."},
        ],
        tmp_path / "clean_text.pdf",
    )
    pipeline = SitrPipeline(_make_settings(tmp_path))
    doc = pipeline.ingest_file(pdf_path)

    assert doc.unreadable_pages == []
    assert doc.ocr_warnings == []

    for sp in list(doc.spans):
        if sp.effective_decision() == Decision.REVIEW and not sp.resolved:
            doc, _ = pipeline.apply_review_action(doc, sp.id, Decision.REDACT)

    output = pipeline.export_redacted(doc)
    assert output.gate_passed is True
    assert output.unreadable_pages == []


def test_blank_separator_page_is_not_flagged_as_scanned(tmp_path: Path) -> None:
    pdf_path = _build_pdf(
        [
            {"text": "This synthetic contract begins on page one with enough embedded text to pass."},
            {},  # blank separator page: no text, no image
            {"text": "This synthetic contract continues on page three with sufficient embedded text."},
        ],
        tmp_path / "with_blank_sep.pdf",
    )
    pipeline = SitrPipeline(_make_settings(tmp_path))
    doc = pipeline.ingest_file(pdf_path)

    assert doc.unreadable_pages == []
    assert doc.ocr_warnings == []


def test_cli_and_api_block_scanned_pdf_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf_path = _build_pdf([{"image": True}], tmp_path / "scanned_gate.pdf")
    out_md = tmp_path / "out.md"

    monkeypatch.setenv("SITR_OCR_BACKEND", "pypdfium")
    monkeypatch.setenv("SITR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SITR_REVIEW_LOG_ENABLED", "false")
    from sitr.config import get_settings

    get_settings.cache_clear()
    try:
        runner = CliRunner()
        res = runner.invoke(cli, ["redact", str(pdf_path), "--out", str(out_md)])
        assert res.exit_code == 2
        assert not out_md.exists()

        app = create_app(_make_settings(tmp_path))
        client = TestClient(app)
        with pdf_path.open("rb") as f:
            ingest_resp = client.post(
                "/api/documents",
                files={"file": ("scanned_gate.pdf", f, "application/pdf")},
            )
        assert ingest_resp.status_code == 200
        doc_json = ingest_resp.json()
        assert doc_json["unreadable_pages"] == [1]

        export_resp = client.post(f"/api/documents/{doc_json['doc_id']}/export", json={"force": False})
        assert export_resp.status_code == 409
        body = export_resp.json()
        assert body["gate_passed"] is False
        assert body["unreadable_pages"] == [1]
        assert body["ocr_warnings"]
    finally:
        get_settings.cache_clear()
