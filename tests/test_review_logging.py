"""Tests for toggleable review/correction logging modes and storage formats."""

from __future__ import annotations

import json
from pathlib import Path

from sitr.config import SitrSettings
from sitr.pipeline import SitrPipeline
from sitr.schemas import CandidateSpan, Decision, DocumentState, EntityType


def _sample_doc() -> DocumentState:
    text = (
        "الطرف الأول: شركة النخبة للتقنية المتقدمة.\n"
        "المبلغ 185,500 ريال سعودي بنسبة 40% بتاريخ 22 ديسمبر 2026.\n"
        "بند عام غير حساس.\n"
    )
    spans = [
        CandidateSpan(
            id="sp_keep",
            start=0,
            end=11,
            text=text[0:11],
            entity_type=EntityType.OTHER,
            source="arabic_regex",
            confidence=0.10,
            decision=Decision.KEEP,
        ),
        CandidateSpan(
            id="sp_redact",
            start=text.index("185,500 ريال سعودي"),
            end=text.index("185,500 ريال سعودي") + len("185,500 ريال سعودي"),
            text="185,500 ريال سعودي",
            entity_type=EntityType.AMOUNT,
            source="arabic_regex",
            confidence=0.95,
            decision=Decision.REDACT,
        ),
        CandidateSpan(
            id="sp_review",
            start=text.index("40%"),
            end=text.index("40%") + len("40%"),
            text="40%",
            entity_type=EntityType.PERCENTAGE,
            source="arabic_regex",
            confidence=0.65,
            decision=Decision.REVIEW,
        ),
        CandidateSpan(
            id="sp_confirm",
            start=text.index("شركة النخبة للتقنية المتقدمة"),
            end=text.index("شركة النخبة للتقنية المتقدمة") + len("شركة النخبة للتقنية المتقدمة"),
            text="شركة النخبة للتقنية المتقدمة",
            entity_type=EntityType.PARTY_NAME,
            source="arabic_regex",
            confidence=0.90,
            decision=Decision.REDACT,
        ),
        CandidateSpan(
            id="sp_relabel",
            start=text.index("22 ديسمبر 2026"),
            end=text.index("22 ديسمبر 2026") + len("22 ديسمبر 2026"),
            text="22 ديسمبر 2026",
            entity_type=EntityType.OTHER,
            source="arabic_regex",
            confidence=0.90,
            decision=Decision.REDACT,
        ),
    ]
    return DocumentState(
        doc_id="doc_test_log",
        filename="test.md",
        raw_markdown=text,
        spans=spans,
        ocr_backend="passthrough",
        detector_backends=["arabic_regex"],
        decision_backend="heuristic",
        created_at="2026-12-22T12:00:00+00:00",
    )


def _settings(
    path: Path,
    tmp_path: Path,
    *,
    enabled: bool = True,
    mode: str = "full",
    fmt: str = "sqlite",
) -> SitrSettings:
    return SitrSettings(
        ocr_backend="passthrough",
        detector_backends=["arabic_regex"],
        decision_backend="heuristic",
        review_log_enabled=enabled,
        review_log_mode=mode,  # type: ignore[arg-type]
        review_log_format=fmt,  # type: ignore[arg-type]
        review_log_path=path,
        data_dir=tmp_path / "data",
    )


def test_review_log_disabled_creates_no_file(tmp_path: Path) -> None:
    log_path = tmp_path / "disabled.sqlite"
    pipeline = SitrPipeline(_settings(log_path, tmp_path, enabled=False, mode="full"))
    doc = _sample_doc()

    doc, ev1 = pipeline.apply_review_action(doc, "sp_review", Decision.REDACT)
    doc, ev2 = pipeline.add_manual_span(doc, 0, 5, EntityType.SECRET)

    assert ev1 is None
    assert ev2 is None
    assert not log_path.exists()
    assert pipeline.review_logger.get_stats()["total_events"] == 0


def test_review_log_mode_off_creates_no_file(tmp_path: Path) -> None:
    log_path = tmp_path / "off.sqlite"
    pipeline = SitrPipeline(_settings(log_path, tmp_path, enabled=True, mode="off"))
    doc = _sample_doc()

    doc, ev = pipeline.apply_review_action(doc, "sp_keep", Decision.REDACT)
    assert ev is None
    assert not log_path.exists()
    assert pipeline.review_logger.get_stats()["total_events"] == 0


def test_review_log_mode_overrides_only_skips_confirmed(tmp_path: Path) -> None:
    log_path = tmp_path / "overrides.sqlite"
    pipeline = SitrPipeline(_settings(log_path, tmp_path, mode="overrides_only"))
    doc = _sample_doc()

    doc, ev_keep_to_redact = pipeline.apply_review_action(doc, "sp_keep", Decision.REDACT)
    doc, ev_redact_to_keep = pipeline.apply_review_action(doc, "sp_redact", Decision.KEEP)
    doc, ev_review = pipeline.apply_review_action(doc, "sp_review", Decision.REDACT)
    doc, ev_relabel = pipeline.apply_review_action(
        doc, "sp_relabel", Decision.REDACT, human_entity_type=EntityType.DATE
    )
    doc, ev_confirm = pipeline.apply_review_action(doc, "sp_confirm", Decision.REDACT)
    doc, ev_manual = pipeline.add_manual_span(
        doc,
        doc.raw_markdown.index("بند عام"),
        doc.raw_markdown.index("بند عام") + len("بند عام"),
        EntityType.SECRET,
    )

    assert ev_keep_to_redact is not None and ev_keep_to_redact.event_type == "OVERRIDE_KEEP_TO_REDACT"
    assert ev_redact_to_keep is not None and ev_redact_to_keep.event_type == "OVERRIDE_REDACT_TO_KEEP"
    assert ev_review is not None and ev_review.event_type == "REVIEW_RESOLVED"
    assert ev_relabel is not None and ev_relabel.event_type == "LABEL_CHANGED"
    assert ev_manual is not None and ev_manual.event_type == "MANUAL_ADD_MISSED"
    # Routine CONFIRMED action must be skipped in overrides_only mode.
    assert ev_confirm is None

    stats = pipeline.review_logger.get_stats()
    assert stats["total_events"] == 5
    assert "CONFIRMED" not in stats["by_event_type"]
    assert set(stats["by_event_type"].keys()) == {
        "OVERRIDE_KEEP_TO_REDACT",
        "OVERRIDE_REDACT_TO_KEEP",
        "REVIEW_RESOLVED",
        "LABEL_CHANGED",
        "MANUAL_ADD_MISSED",
    }


def test_review_log_mode_anonymized_omits_text_and_context(tmp_path: Path) -> None:
    log_path = tmp_path / "anon.sqlite"
    pipeline = SitrPipeline(_settings(log_path, tmp_path, mode="anonymized"))
    doc = _sample_doc()

    doc, ev = pipeline.apply_review_action(doc, "sp_redact", Decision.KEEP)
    assert ev is not None
    assert ev.span_text is None
    assert ev.context_window is None

    events = pipeline.review_logger.read_events()
    assert len(events) == 1
    assert events[0]["span_text"] is None
    assert events[0]["context_window"] is None
    assert events[0]["event_type"] == "OVERRIDE_REDACT_TO_KEEP"


def test_review_log_mode_full_sqlite_and_jsonl_export(tmp_path: Path) -> None:
    # SQLite backend
    sqlite_path = tmp_path / "full.sqlite"
    sqlite_pipe = SitrPipeline(_settings(sqlite_path, tmp_path, mode="full", fmt="sqlite"))
    doc = _sample_doc()
    doc, ev1 = sqlite_pipe.apply_review_action(doc, "sp_review", Decision.REDACT)
    doc, ev2 = sqlite_pipe.apply_review_action(doc, "sp_confirm", Decision.REDACT)

    assert ev1 is not None and ev1.span_text == "40%" and ev1.context_window
    assert ev2 is not None and ev2.event_type == "CONFIRMED"

    jsonl_out = tmp_path / "export_from_sqlite.jsonl"
    jsonl_text = sqlite_pipe.review_logger.export_finetuning_jsonl(jsonl_out)
    assert jsonl_out.exists()
    lines = [json.loads(line) for line in jsonl_text.splitlines() if line.strip()]
    assert len(lines) == 2
    assert lines[0]["span_text"] == "40%"
    assert lines[0]["context_window"] is not None

    # JSONL backend
    jsonl_path = tmp_path / "full.jsonl"
    jsonl_pipe = SitrPipeline(_settings(jsonl_path, tmp_path, mode="full", fmt="jsonl"))
    doc2 = _sample_doc()
    doc2, ev3 = jsonl_pipe.apply_review_action(doc2, "sp_redact", Decision.KEEP)
    assert ev3 is not None and ev3.span_text == "185,500 ريال سعودي"
    assert ev3.context_window is not None

    exported = jsonl_pipe.review_logger.export_finetuning_jsonl()
    parsed = [json.loads(line) for line in exported.splitlines() if line.strip()]
    assert len(parsed) == 1
    assert parsed[0]["event_type"] == "OVERRIDE_REDACT_TO_KEEP"
    assert parsed[0]["span_text"] == "185,500 ريال سعودي"
