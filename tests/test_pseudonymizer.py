"""Tests for Arabic normalization consistency in pseudonymizer and leak scanner."""

from __future__ import annotations

from sitr.pseudonymizer import pseudonymize, run_leak_scan
from sitr.schemas import CandidateSpan, Decision, EntityType


class TestPseudonymizerNormalization:
    def test_hamza_variants_map_to_single_token(self) -> None:
        text = "الطرف الأول: شركة الأمل\nيلتزم شركة الامل بالتنفيذ."
        first_start = text.index("شركة الأمل")
        second_start = text.index("شركة الامل")
        spans = [
            CandidateSpan(
                id="s1",
                start=first_start,
                end=first_start + len("شركة الأمل"),
                text="شركة الأمل",
                entity_type=EntityType.PARTY_NAME,
                source="test",
                confidence=0.95,
                decision=Decision.REDACT,
            ),
            CandidateSpan(
                id="s2",
                start=second_start,
                end=second_start + len("شركة الامل"),
                text="شركة الامل",
                entity_type=EntityType.PARTY_NAME,
                source="test",
                confidence=0.95,
                decision=Decision.REDACT,
            ),
        ]

        redacted, mapping, warnings = pseudonymize(text, spans)
        assert warnings == []
        assert len(mapping) == 1
        token = next(iter(mapping))
        assert token == "[PARTY_1]"
        assert redacted.count("[PARTY_1]") == 2

    def test_leak_scan_catches_diacritic_and_hamza_variants(self) -> None:
        mapping = {"[PARTY_1]": "شركة الأمل"}
        leaked_doc = "تم إرسال نسخة إلى شِرْكَةُ الامل للتأكيد."
        warnings = run_leak_scan(leaked_doc, mapping)
        assert len(warnings) == 1
        assert "[PARTY_1]" in warnings[0]
