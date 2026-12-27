"""Integration tests for SitrPipeline, PDF ingestion, pseudonymizer, and Security Gate."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from sitr.config import SitrSettings
from sitr.pipeline import SecurityGateError, SitrPipeline
from sitr.schemas import Decision

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_MD = REPO_ROOT / "samples" / "sample_contract_ar.md"
SAMPLE_PDF_SCRIPT = REPO_ROOT / "samples" / "generate_sample_pdf.py"


def _make_settings(tmp_path: Path, **overrides: object) -> SitrSettings:
    defaults: dict[str, object] = {
        "ocr_backend": "pypdfium",
        "detector_backends": ["arabic_regex"],
        "decision_backend": "heuristic",
        "review_log_enabled": True,
        "review_log_mode": "full",
        "review_log_format": "sqlite",
        "review_log_path": tmp_path / "corrections.sqlite",
        "data_dir": tmp_path / "data",
    }
    defaults.update(overrides)
    return SitrSettings(**defaults)  # type: ignore[arg-type]


def _load_pdf_generator():
    spec = importlib.util.spec_from_file_location("generate_sample_pdf", SAMPLE_PDF_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ingest_sample_contract_markdown(tmp_path: Path) -> None:
    pipeline = SitrPipeline(_make_settings(tmp_path))
    doc = pipeline.ingest_file(SAMPLE_MD)

    assert doc.ocr_backend == "passthrough"
    assert doc.filename == SAMPLE_MD.name
    assert len(doc.spans) > 10
    assert any(s.decision == Decision.REDACT for s in doc.spans)
    assert any(s.decision == Decision.REVIEW for s in doc.spans)


def test_pdf_ingestion_with_pypdfium_backend(tmp_path: Path) -> None:
    generator = _load_pdf_generator()
    pdf_path = tmp_path / "sample_contract_ar.pdf"
    generator.generate_pdf(pdf_path)
    assert pdf_path.exists() and pdf_path.stat().st_size > 0

    pipeline = SitrPipeline(_make_settings(tmp_path, ocr_backend="pypdfium"))
    # Rasterized Pillow PDF has no embedded glyph layer: the text-layer-only
    # backend reports the page as unreadable and the export gate fails closed
    # instead of silently producing an empty, gate-passing document.
    doc = pipeline.ingest_file(pdf_path)
    assert doc.unreadable_pages == [1]
    with pytest.raises(SecurityGateError):
        pipeline.export_redacted(doc)


def test_consistent_pseudonymization_for_repeated_entities(tmp_path: Path) -> None:
    text = (
        "الطرف الأول: شركة النخبة للتقنية المتقدمة.\n"
        "تلتزم شركة النخبة للتقنية المتقدمة بدفع مبلغ 25,000.00 دولار.\n"
        "تكرر مبلغ 25,000.00 دولار في البند الثاني.\n"
    )
    pipeline = SitrPipeline(_make_settings(tmp_path))
    doc = pipeline.ingest_markdown(text, filename="repeat.md")

    # Resolve any REVIEW spans first so the security gate passes.
    for span in list(doc.spans):
        if span.decision == Decision.REVIEW and not span.resolved:
            doc, _ = pipeline.apply_review_action(doc, span.id, Decision.REDACT)

    output = pipeline.export_redacted(doc)
    assert output.gate_passed is True
    assert output.leak_warnings == []

    # Same entity gets the exact same token throughout the document.
    party_tokens = [k for k, v in output.mapping.items() if "شركة النخبة للتقنية المتقدمة" in v]
    amount_tokens = [k for k, v in output.mapping.items() if v == "25,000.00 دولار"]
    assert len(party_tokens) == 1
    assert output.redacted_markdown.count(party_tokens[0]) == 2
    assert len(amount_tokens) == 1
    assert output.redacted_markdown.count(amount_tokens[0]) == 2


def test_fail_closed_security_gate_and_canary_leak_check(tmp_path: Path) -> None:
    pipeline = SitrPipeline(_make_settings(tmp_path))
    doc = pipeline.ingest_file(SAMPLE_MD)

    unresolved_before = [s for s in doc.spans if s.decision == Decision.REVIEW and not s.resolved]
    assert len(unresolved_before) > 0

    # Fail-closed: export MUST raise SecurityGateError while unresolved REVIEW spans exist.
    with pytest.raises(SecurityGateError) as exc_info:
        pipeline.export_redacted(doc)
    assert exc_info.value.unresolved_count == len(unresolved_before)

    # Resolve every REVIEW span.
    for span in unresolved_before:
        doc, _ = pipeline.apply_review_action(doc, span.id, Decision.REDACT)

    output = pipeline.export_redacted(doc)
    assert output.unresolved_review_count == 0
    assert output.gate_passed is True
    assert output.leak_warnings == []

    # Canary leak verification: zero canary values remain in redacted_markdown.
    canaries = [
        "شركة النخبة للتقنية المتقدمة",
        "مؤسسة الأفق التجارية",
        "SA4420000001234567891234",
        "123456789012",
        "contracts@nokhba-tech.example",
        "legal@ofoq-trade.example",
        "+966501234567",
        "+967771234567",
        "1010456789",
        "2050987654",
        "1098765432",
        "185,500 ريال سعودي",
        "25,000.00 دولار",
        "٤٥٬٠٠٠ ريال يمني",
        "مائة وخمسة وثمانون ألف وخمسمائة ريال سعودي فقط لا غير",
        "خمسة وعشرون ألف دولار",
    ]
    for canary in canaries:
        assert canary not in output.redacted_markdown, f"Canary leaked: {canary}"
