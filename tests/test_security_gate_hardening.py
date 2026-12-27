"""Fail-Closed hardening proofs:

1. ``force=True`` can no longer bypass the export gate — neither unresolved
   REVIEW spans nor post-redaction leak warnings (pipeline, API, and CLI).
2. Empty / scanned inputs cannot fail-open: empty text ingestion, empty
   export, a text-layer-less PDF through ``pypdfium``, and an empty Docling
   result are all rejected; a born-digital PDF with a text layer still works.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from sitr.api import create_app
from sitr.config import SitrSettings
from sitr.ocr.docling_ocr import DoclingOCR
from sitr.ocr.passthrough import PassthroughOCR
from sitr.ocr.pypdfium_ocr import PyPdfiumOCR
from sitr.pipeline import SecurityGateError, SitrPipeline
from sitr.schemas import CandidateSpan, Decision, DocumentState, EntityType

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_MD = REPO_ROOT / "samples" / "sample_contract_ar.md"
SAMPLE_PDF_SCRIPT = REPO_ROOT / "samples" / "generate_sample_pdf.py"


def _make_settings(tmp_path: Path, **overrides: object) -> SitrSettings:
    defaults: dict[str, object] = {
        "ocr_backend": "passthrough",
        "detector_backends": ["arabic_regex"],
        "decision_backend": "heuristic",
        "review_log_enabled": True,
        "review_log_mode": "full",
        "review_log_format": "sqlite",
        "review_log_path": tmp_path / "corrections.sqlite",
        "data_dir": tmp_path / "data",
        "policies_path": tmp_path / "policies.json",
        "custom_rules_path": tmp_path / "custom_rules.json",
    }
    defaults.update(overrides)
    return SitrSettings(**defaults)  # type: ignore[arg-type]


def _resolve_sitr_cmd() -> list[str]:
    exe_name = "sitr.exe" if sys.platform == "win32" else "sitr"
    candidate = Path(sys.executable).parent / exe_name
    if candidate.is_file():
        return [str(candidate)]
    found = shutil.which("sitr")
    if found:
        return [found]
    return [sys.executable, "-m", "sitr.cli"]


def _load_pdf_generator():
    spec = importlib.util.spec_from_file_location("generate_sample_pdf", SAMPLE_PDF_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_text_layer_pdf(path: Path, text: str) -> Path:
    """Write a minimal 1-page born-digital PDF with an embedded text layer."""
    stream = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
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


def _unresolved_reviews(doc: DocumentState) -> int:
    return sum(
        1
        for s in doc.spans
        if s.effective_decision() == Decision.REVIEW and not s.resolved
    )


class TestForceCannotBypassReviewGate:
    def test_pipeline_force_true_still_rejects_unresolved_review(self, tmp_path: Path) -> None:
        pipeline = SitrPipeline(_make_settings(tmp_path))
        doc = pipeline.ingest_file(SAMPLE_MD)
        unresolved = _unresolved_reviews(doc)
        assert unresolved > 0

        with pytest.raises(SecurityGateError) as exc_info:
            pipeline.export_redacted(doc, force=True)
        assert exc_info.value.unresolved_count == unresolved
        assert exc_info.value.reason == "review"
        assert exc_info.value.leak_warnings == []

    def test_pipeline_force_true_still_rejects_leak_warnings(self, tmp_path: Path) -> None:
        pipeline = SitrPipeline(_make_settings(tmp_path))
        text = "Contact john@example.com and again john@example.com for safety."
        start = text.index("john@example.com")
        leaking_span = CandidateSpan(
            id="span_leak_1",
            start=start,
            end=start + len("john@example.com"),
            text="john@example.com",
            entity_type=EntityType.EMAIL,
            source="manual_test",
            confidence=0.99,
            decision=Decision.REDACT,
            resolved=True,
        )
        doc = DocumentState(
            doc_id="doc_leak",
            filename="leak.md",
            raw_markdown=text,
            spans=[leaking_span],  # second occurrence intentionally unspanned
            ocr_backend="passthrough",
            detector_backends=["manual_test"],
            decision_backend="heuristic",
            created_at="2026-12-27T00:00:00+00:00",
        )
        with pytest.raises(SecurityGateError) as exc_info:
            pipeline.export_redacted(doc, force=True)
        assert exc_info.value.reason == "leak"
        assert exc_info.value.unresolved_count == 0
        assert exc_info.value.leak_warnings, "expected at least one leak warning"

    def test_force_true_clean_document_still_exports(self, tmp_path: Path) -> None:
        pipeline = SitrPipeline(_make_settings(tmp_path))
        doc = pipeline.ingest_markdown(
            "Contact john@example.com about the 25,000.00 USD payment.\n"
        )
        assert _unresolved_reviews(doc) == 0
        output = pipeline.export_redacted(doc, force=True)
        assert output.gate_passed is True
        assert output.unresolved_review_count == 0
        assert output.leak_warnings == []
        assert "john@example.com" not in output.redacted_markdown

    def test_api_export_with_force_true_still_returns_409(self, tmp_path: Path) -> None:
        client = TestClient(create_app(_make_settings(tmp_path)))
        sample_text = SAMPLE_MD.read_text(encoding="utf-8")
        created = client.post(
            "/api/documents", json={"text": sample_text, "filename": "contract.md"}
        )
        assert created.status_code == 200
        doc_id = created.json()["doc_id"]

        resp = client.post(f"/api/documents/{doc_id}/export", json={"force": True})
        assert resp.status_code == 409
        body = resp.json()
        assert body["gate_passed"] is False
        assert body["reason"] == "review"
        assert body["unresolved_review_count"] > 0
        assert body["leak_warnings"] == []

    def test_cli_force_true_writes_no_output_on_gate_rejection(self, tmp_path: Path) -> None:
        sitr_cmd = _resolve_sitr_cmd()
        out_md = tmp_path / "should_not_exist.md"
        map_json = tmp_path / "should_not_exist.json"
        res = subprocess.run(
            [
                *sitr_cmd,
                "redact",
                str(SAMPLE_MD),
                "--out",
                str(out_md),
                "--mapping-out",
                str(map_json),
                "--force",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 2
        assert not out_md.exists()
        assert not map_json.exists()


class TestEmptyAndScannedFailClosed:
    def test_ingest_blank_markdown_text_rejected(self, tmp_path: Path) -> None:
        pipeline = SitrPipeline(_make_settings(tmp_path))
        with pytest.raises(ValueError, match="no text"):
            pipeline.ingest_markdown("   \n\t  \n")

    def test_ingest_empty_text_file_rejected(self, tmp_path: Path) -> None:
        pipeline = SitrPipeline(_make_settings(tmp_path))
        empty_path = tmp_path / "empty.md"
        empty_path.write_text("   \n", encoding="utf-8")
        with pytest.raises(ValueError, match="no text"):
            pipeline.ingest_file(empty_path)

    def test_passthrough_backend_rejects_empty_file(self, tmp_path: Path) -> None:
        empty_path = tmp_path / "blank.txt"
        empty_path.write_text("", encoding="utf-8")
        with pytest.raises(ValueError, match="empty"):
            PassthroughOCR().extract_markdown(empty_path)

    def test_export_of_empty_document_rejected_even_with_force(self, tmp_path: Path) -> None:
        pipeline = SitrPipeline(_make_settings(tmp_path))
        doc = DocumentState(
            doc_id="doc_empty",
            filename="empty.md",
            raw_markdown="",
            spans=[],
            ocr_backend="passthrough",
            detector_backends=["arabic_regex"],
            decision_backend="heuristic",
            created_at="2026-12-27T00:00:00+00:00",
        )
        with pytest.raises(SecurityGateError) as exc_info:
            pipeline.export_redacted(doc, force=True)
        assert exc_info.value.reason == "empty"

    def test_pypdfium_backend_flags_scanned_pdf_without_text_layer(
        self, tmp_path: Path
    ) -> None:
        generator = _load_pdf_generator()
        pdf_path = tmp_path / "scanned.pdf"
        generator.generate_pdf(pdf_path)  # rasterized: no glyph/text layer
        # Diagnostics design (adopted from main): the backend reports the
        # unreadable page instead of raising; the export gate then blocks.
        result = PyPdfiumOCR().extract_with_diagnostics(pdf_path)
        assert result.unreadable_pages == [1]
        assert result.markdown == ""
        assert PyPdfiumOCR().extract_markdown(pdf_path) == ""

    def test_pipeline_blocks_scanned_pdf_export_with_pypdfium_backend(self, tmp_path: Path) -> None:
        generator = _load_pdf_generator()
        pdf_path = tmp_path / "scanned.pdf"
        generator.generate_pdf(pdf_path)
        pipeline = SitrPipeline(_make_settings(tmp_path, ocr_backend="pypdfium"))
        doc = pipeline.ingest_file(pdf_path)
        assert doc.unreadable_pages == [1]
        assert doc.ocr_warnings
        with pytest.raises(SecurityGateError) as exc_info:
            pipeline.export_redacted(doc)
        assert exc_info.value.reason == "unreadable"
        assert exc_info.value.unreadable_pages == [1]
        with pytest.raises(SecurityGateError):
            pipeline.export_redacted(doc, force=True)

    def test_pypdfium_extracts_born_digital_text_layer_pdf(self, tmp_path: Path) -> None:
        pdf_path = _write_text_layer_pdf(tmp_path / "digital.pdf", "john@example.com")
        extracted = PyPdfiumOCR().extract_markdown(pdf_path)
        assert "john@example.com" in extracted

        pipeline = SitrPipeline(_make_settings(tmp_path, ocr_backend="pypdfium"))
        doc = pipeline.ingest_file(pdf_path)
        assert "john@example.com" in doc.raw_markdown
        assert any(s.entity_type == EntityType.EMAIL for s in doc.spans)

    def test_docling_empty_result_rejected(self, tmp_path: Path) -> None:
        pdf_path = tmp_path / "blank.pdf"
        pdf_path.write_bytes(b"%PDF-fake")
        fake_result = MagicMock()
        fake_result.document.export_to_markdown.return_value = "   "
        fake_converter = MagicMock()
        fake_converter.convert.return_value = fake_result

        backend = DoclingOCR(auto_orient=False)
        with patch.object(backend, "_get_converter", return_value=fake_converter):
            with pytest.raises(RuntimeError, match="produced no text"):
                backend.extract_markdown(pdf_path)

    def test_cli_empty_input_writes_no_output(self, tmp_path: Path) -> None:
        sitr_cmd = _resolve_sitr_cmd()
        empty_md = tmp_path / "empty.md"
        empty_md.write_text("", encoding="utf-8")
        out_md = tmp_path / "out.md"
        res = subprocess.run(
            [*sitr_cmd, "redact", str(empty_md), "--out", str(out_md)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 2
        assert not out_md.exists()
