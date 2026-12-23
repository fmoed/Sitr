"""Sitr (سِتر) — Local-first Arabic-first contract & document redaction engine."""

from sitr.config import SitrSettings, get_settings
from sitr.pipeline import SecurityGateError, SitrPipeline
from sitr.schemas import (
    CandidateSpan,
    Decision,
    DocumentState,
    EntityType,
    RedactionOutput,
    ReviewEvent,
)

__version__ = "0.1.0"

__all__ = [
    "CandidateSpan",
    "Decision",
    "DocumentState",
    "EntityType",
    "RedactionOutput",
    "ReviewEvent",
    "SecurityGateError",
    "SitrPipeline",
    "SitrSettings",
    "__version__",
    "get_settings",
]
