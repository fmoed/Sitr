"""Abstract base class and shared RawSpan dataclass for Sitr detectors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from sitr.schemas import Decision, EntityType


@dataclass(frozen=True)
class RawSpan:
    """Intermediate detection result before decision-engine triage."""

    start: int
    end: int
    text: str
    entity_type: EntityType
    source: str
    confidence: float
    reason: str = ""
    forced_decision: Decision | None = None


def deduplicate_spans(spans: list[RawSpan]) -> list[RawSpan]:
    """Resolve overlapping RawSpans by preferring higher confidence, then longer text."""
    if not spans:
        return []

    ordered = sorted(
        spans,
        key=lambda s: (-s.confidence, -(s.end - s.start), s.start),
    )
    accepted: list[RawSpan] = []
    for candidate in ordered:
        if candidate.end <= candidate.start:
            continue
        overlaps = any(
            candidate.start < existing.end and candidate.end > existing.start
            for existing in accepted
        )
        if not overlaps:
            accepted.append(candidate)

    accepted.sort(key=lambda s: (s.start, s.end))
    return accepted


class Detector(ABC):
    """Base interface for all PII / sensitive-data detectors."""

    name: str = "base"

    @abstractmethod
    def detect(self, text: str) -> list[RawSpan]:
        """Return candidate RawSpans detected in ``text``."""
