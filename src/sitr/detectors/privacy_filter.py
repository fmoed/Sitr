"""OpenAI Privacy Filter detector adapter (Apache-2.0, lazy-loaded)."""

from __future__ import annotations

from typing import Any

from sitr.detectors.base import Detector, RawSpan, deduplicate_spans
from sitr.schemas import EntityType

_LABEL_MAP: dict[str, EntityType] = {
    # Native OpenAI Privacy Filter taxonomy (private_* / account_number).
    # Without these keys every real model label fell through to OTHER, which
    # the heuristic engine treats as review-prone instead of a typed span.
    "PRIVATE_PERSON": EntityType.PERSON,
    "PRIVATE_EMAIL": EntityType.EMAIL,
    "PRIVATE_PHONE": EntityType.PHONE,
    "PRIVATE_ADDRESS": EntityType.ADDRESS,
    "PRIVATE_URL": EntityType.OTHER,
    "PRIVATE_DATE": EntityType.DATE,
    "ACCOUNT_NUMBER": EntityType.BANK_ACCOUNT,
    # Generic aliases (other checkpoints / BIO variants).
    "PERSON": EntityType.PERSON,
    "NAME": EntityType.PERSON,
    "PER": EntityType.PERSON,
    "ORG": EntityType.PARTY_NAME,
    "ORGANIZATION": EntityType.PARTY_NAME,
    "EMAIL": EntityType.EMAIL,
    "EMAIL_ADDRESS": EntityType.EMAIL,
    "PHONE": EntityType.PHONE,
    "PHONE_NUMBER": EntityType.PHONE,
    "ADDRESS": EntityType.ADDRESS,
    "LOCATION": EntityType.ADDRESS,
    "LOC": EntityType.ADDRESS,
    "ID": EntityType.ID_NUMBER,
    "GOV_ID": EntityType.ID_NUMBER,
    "SSN": EntityType.ID_NUMBER,
    "CREDIT_CARD": EntityType.BANK_ACCOUNT,
    "BANK_ACCOUNT": EntityType.BANK_ACCOUNT,
    "IBAN": EntityType.IBAN,
    "FINANCIAL": EntityType.AMOUNT,
    "SECRET": EntityType.SECRET,
    "PASSWORD": EntityType.SECRET,
    "API_KEY": EntityType.SECRET,
    "DATE": EntityType.DATE,
}


def entity_type_for_label(label: str) -> EntityType:
    """Map a raw privacy-filter label (any casing / BIO prefix) to EntityType."""
    cleaned = str(label).strip().upper()
    for prefix in ("B-", "I-", "B_", "I_"):
        cleaned = cleaned.removeprefix(prefix)
    return _LABEL_MAP.get(cleaned, EntityType.OTHER)


class PrivacyFilterDetector(Detector):
    """Token-classification detector backed by ``openai/privacy-filter``."""

    name = "privacy_filter"

    def __init__(self, model_name: str = "openai/privacy-filter") -> None:
        self.model_name = model_name
        self._pipeline: Any = None

    def _get_pipeline(self) -> Any:
        if self._pipeline is None:
            try:
                from transformers import pipeline  # type: ignore[import-not-found]
            except ImportError as exc:
                raise RuntimeError(
                    "transformers/torch are required for the 'privacy_filter' detector. "
                    'Install them with: pip install -e ".[privacy-filter]"'
                ) from exc
            self._pipeline = pipeline(
                "token-classification",
                model=self.model_name,
                aggregation_strategy="simple",
            )
        return self._pipeline

    def detect(self, text: str) -> list[RawSpan]:
        if not text:
            return []

        pipe = self._get_pipeline()
        outputs = pipe(text)
        spans: list[RawSpan] = []
        for item in outputs:
            start = int(item.get("start", 0))
            end = int(item.get("end", 0))
            if end <= start or end > len(text):
                continue
            label = str(item.get("entity_group", item.get("entity", "OTHER"))).upper()
            entity_type = entity_type_for_label(label)
            score = float(item.get("score", 0.5))
            spans.append(
                RawSpan(
                    start=start,
                    end=end,
                    text=text[start:end],
                    entity_type=entity_type,
                    source=self.name,
                    confidence=min(max(score, 0.0), 1.0),
                    reason=f"privacy-filter ({label})",
                )
            )
        return deduplicate_spans(spans)
