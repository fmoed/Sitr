"""Abstract base class for Sitr triage / decision engines."""

from __future__ import annotations

from abc import ABC, abstractmethod

from sitr.detectors.base import RawSpan
from sitr.schemas import CandidateSpan


class DecisionEngine(ABC):
    """Assigns REDACT / KEEP / REVIEW decisions to candidate RawSpans."""

    name: str = "base"

    @abstractmethod
    def decide(self, text: str, spans: list[RawSpan]) -> list[CandidateSpan]:
        """Classify each RawSpan in ``spans`` into a CandidateSpan with a Decision."""
