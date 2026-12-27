"""Regression test: Privacy Filter's real labels must map to Sitr entity types.

``openai/privacy-filter`` emits ``private_person``, ``private_email``,
``private_phone``, ``private_address``, ``private_url``, ``private_date``,
``account_number`` and ``secret``. The detector map previously lacked these,
so every prediction silently degraded to ``EntityType.OTHER`` (then routed
to REVIEW by the heuristic engine) instead of its true type.
"""

from __future__ import annotations

from sitr.detectors.privacy_filter import PrivacyFilterDetector
from sitr.schemas import EntityType


class _FakePipeline:
    def __init__(self, text: str) -> None:
        self._text = text

    def __call__(self, text: str):  # noqa: ANN001 - fake HF pipeline
        self._text = text
        return [
            {"entity_group": "private_person", "start": 0, "end": 11, "score": 0.91},
            {"entity_group": "private_email", "start": 12, "end": 28, "score": 0.97},
            {"entity_group": "account_number", "start": 29, "end": 37, "score": 0.88},
            {"entity_group": "secret", "start": 38, "end": 44, "score": 0.80},
            {"entity_group": "private_date", "start": 45, "end": 55, "score": 0.70},
            {"entity_group": "private_address", "start": 56, "end": 66, "score": 0.75},
            {"entity_group": "private_phone", "start": 67, "end": 76, "score": 0.93},
            {"entity_group": "private_url", "start": 77, "end": 90, "score": 0.66},
        ]


def test_privacy_filter_real_labels_map_to_entity_types() -> None:
    text = "x" * 95
    detector = PrivacyFilterDetector()
    detector._pipeline = _FakePipeline(text)  # bypass lazy HF load
    spans = detector.detect(text)
    by_type = {s.entity_type.value for s in spans}
    assert EntityType.PERSON.value in by_type
    assert EntityType.EMAIL.value in by_type
    assert EntityType.PHONE.value in by_type
    assert EntityType.ADDRESS.value in by_type
    assert EntityType.DATE.value in by_type
    assert EntityType.BANK_ACCOUNT.value in by_type
    assert EntityType.SECRET.value in by_type
    # private_url intentionally maps to OTHER; nothing else may collapse there.
    assert sum(1 for s in spans if s.entity_type == EntityType.OTHER) == 1
