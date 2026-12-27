"""Tests for cross-detector span fusion (agreement, nesting, conflicts)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sitr.config import SitrSettings
from sitr.detectors.base import RawSpan
from sitr.detectors.fusion import fuse_spans, source_priority
from sitr.pipeline import SitrPipeline
from sitr.schemas import Decision, EntityType


def _span(start, end, entity_type, source, confidence, reason="", forced=None):
    return RawSpan(
        start=start,
        end=end,
        text="x" * (end - start),
        entity_type=entity_type,
        source=source,
        confidence=confidence,
        reason=reason,
        forced_decision=forced,
    )


class TestSameTypeAgreement:
    def test_exact_duplicates_merge_with_boost_and_provenance(self) -> None:
        fused = fuse_spans(
            [
                _span(0, 8, EntityType.EMAIL, "arabic_regex", 0.98),
                _span(0, 8, EntityType.EMAIL, "english_regex", 0.98),
            ]
        )
        assert len(fused) == 1
        assert fused[0].confidence == pytest.approx(0.99)  # 0.98 + 0.05 boost, capped
        assert set(fused[0].source.split("+")) == {"arabic_regex", "english_regex"}
        assert fused[0].forced_decision is None

    def test_nested_same_type_keeps_longest(self) -> None:
        fused = fuse_spans(
            [
                _span(0, 4, EntityType.PERSON, "gliner", 0.90),
                _span(0, 10, EntityType.PERSON, "privacy_filter", 0.80),
            ]
        )
        assert len(fused) == 1
        assert (fused[0].start, fused[0].end) == (0, 10)
        assert fused[0].confidence == pytest.approx(0.85)  # longest conf + agreement boost

    def test_partial_overlap_same_type_keeps_longest(self) -> None:
        fused = fuse_spans(
            [
                _span(0, 10, EntityType.PARTY_NAME, "english_regex", 0.84),
                _span(6, 20, EntityType.PARTY_NAME, "gliner", 0.70),
            ]
        )
        assert len(fused) == 1
        assert (fused[0].start, fused[0].end) == (6, 20)


class TestTypeConflicts:
    def test_conflicting_types_force_review_on_winner(self) -> None:
        fused = fuse_spans(
            [
                _span(0, 10, EntityType.PERSON, "privacy_filter", 0.80),
                _span(0, 10, EntityType.PARTY_NAME, "english_regex", 0.84),
            ]
        )
        assert len(fused) == 1
        winner = fused[0]
        # Structured source outranks neural at equal-ish confidence.
        assert winner.entity_type == EntityType.PARTY_NAME
        assert winner.forced_decision == Decision.REVIEW
        assert "fusion conflict" in winner.reason
        assert "PERSON" in winner.reason

    def test_custom_rule_forced_decision_wins_without_review(self) -> None:
        fused = fuse_spans(
            [
                _span(0, 10, EntityType.PERSON, "gliner", 0.95),
                _span(
                    0,
                    10,
                    EntityType.PARTY_NAME,
                    "custom_rule:rule_1",
                    1.0,
                    forced=Decision.KEEP,
                ),
            ]
        )
        assert len(fused) == 1
        assert fused[0].entity_type == EntityType.PARTY_NAME
        assert fused[0].forced_decision == Decision.KEEP


class TestBasics:
    def test_non_overlapping_spans_pass_through_sorted(self) -> None:
        fused = fuse_spans(
            [
                _span(20, 25, EntityType.EMAIL, "english_regex", 0.98),
                _span(0, 5, EntityType.PHONE, "english_regex", 0.93),
            ]
        )
        assert [(s.start, s.end) for s in fused] == [(0, 5), (20, 25)]

    def test_empty_input(self) -> None:
        assert fuse_spans([]) == []

    def test_source_priority_order(self) -> None:
        assert source_priority("custom_rule:abc") > source_priority("english_regex")
        assert source_priority("english_regex") > source_priority("privacy_filter")
        assert source_priority("privacy_filter") > source_priority("ollama_llm")


class TestPipelineIntegration:
    def test_pipeline_fuses_duplicate_email_from_two_detectors(self, tmp_path: Path) -> None:
        settings = SitrSettings(
            ocr_backend="passthrough",
            detector_backends=["arabic_regex", "english_regex"],
            decision_backend="heuristic",
            review_log_path=tmp_path / "c.sqlite",
            data_dir=tmp_path / "data",
            policies_path=tmp_path / "policies.json",
            custom_rules_path=tmp_path / "custom_rules.json",
        )
        pipeline = SitrPipeline(settings)
        doc = pipeline.ingest_markdown("Email john@example.com about invoice.\n")
        emails = [s for s in doc.spans if s.entity_type == EntityType.EMAIL]
        assert len(emails) == 1
        assert set(emails[0].source.split("+")) >= {"arabic_regex", "english_regex"}
        assert emails[0].effective_decision() == Decision.REDACT
