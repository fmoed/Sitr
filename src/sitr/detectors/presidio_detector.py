"""Microsoft Presidio detector adapter (MIT license, lazy-loaded)."""

from __future__ import annotations

from typing import Any

from sitr.detectors.base import Detector, RawSpan, deduplicate_spans
from sitr.schemas import EntityType

_PRESIDIO_MAP: dict[str, EntityType] = {
    "PERSON": EntityType.PERSON,
    "EMAIL_ADDRESS": EntityType.EMAIL,
    "PHONE_NUMBER": EntityType.PHONE,
    "IBAN_CODE": EntityType.IBAN,
    "CREDIT_CARD": EntityType.BANK_ACCOUNT,
    "US_BANK_NUMBER": EntityType.BANK_ACCOUNT,
    "US_SSN": EntityType.ID_NUMBER,
    "LOCATION": EntityType.ADDRESS,
    "DATE_TIME": EntityType.DATE,
    "ORGANIZATION": EntityType.PARTY_NAME,
}


class PresidioDetector(Detector):
    """Wraps Microsoft Presidio AnalyzerEngine when installed."""

    name = "presidio"

    def __init__(self, language: str = "en") -> None:
        self.language = language
        self._engine: Any = None

    def _get_engine(self) -> Any:
        if self._engine is None:
            try:
                from presidio_analyzer import AnalyzerEngine  # type: ignore[import-not-found]
            except ImportError as exc:
                raise RuntimeError(
                    "presidio-analyzer is not installed. "
                    'Install it with: pip install -e ".[presidio]"'
                ) from exc
            self._engine = AnalyzerEngine()
        return self._engine

    def detect(self, text: str) -> list[RawSpan]:
        if not text:
            return []

        engine = self._get_engine()
        results = engine.analyze(text=text, language=self.language)
        spans: list[RawSpan] = []
        for res in results:
            entity_type = _PRESIDIO_MAP.get(res.entity_type, EntityType.OTHER)
            spans.append(
                RawSpan(
                    start=res.start,
                    end=res.end,
                    text=text[res.start : res.end],
                    entity_type=entity_type,
                    source=self.name,
                    confidence=min(max(float(res.score), 0.0), 1.0),
                    reason=f"Presidio ({res.entity_type})",
                )
            )
        return deduplicate_spans(spans)
