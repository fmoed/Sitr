"""Detector backend factory and exports."""

from __future__ import annotations

from sitr.config import SitrSettings
from sitr.detectors.arabic_regex import ArabicRegexDetector
from sitr.detectors.base import Detector, RawSpan, deduplicate_spans
from sitr.detectors.custom_rules import CustomRulesDetector, CustomRulesStore
from sitr.detectors.english_regex import EnglishRegexDetector
from sitr.detectors.ollama_detector import OllamaDetector
from sitr.detectors.presidio_detector import PresidioDetector
from sitr.detectors.privacy_filter import PrivacyFilterDetector


def build_detectors(settings: SitrSettings) -> list[Detector]:
    """Instantiate all configured detector backends from SitrSettings."""
    detectors: list[Detector] = []
    for name in settings.detector_backends:
        key = name.strip().lower()
        if key == "arabic_regex":
            detectors.append(ArabicRegexDetector())
        elif key in {"english_regex", "en_regex"}:
            detectors.append(EnglishRegexDetector())
        elif key == "custom_rules":
            detectors.append(CustomRulesDetector(CustomRulesStore(settings.custom_rules_path)))
        elif key == "privacy_filter":
            detectors.append(PrivacyFilterDetector(model_name=settings.privacy_filter_model))
        elif key in {"ollama_llm", "ollama"}:
            detectors.append(
                OllamaDetector(
                    base_url=settings.ollama_base_url,
                    model=settings.ollama_model,
                    review_only=settings.ollama_review_only,
                )
            )
        elif key == "presidio":
            detectors.append(PresidioDetector())
        else:
            raise ValueError(f"Unsupported detector backend: {name}")
    return detectors


__all__ = [
    "ArabicRegexDetector",
    "CustomRulesDetector",
    "EnglishRegexDetector",
    "CustomRulesStore",
    "Detector",
    "OllamaDetector",
    "PresidioDetector",
    "PrivacyFilterDetector",
    "RawSpan",
    "build_detectors",
    "deduplicate_spans",
]
