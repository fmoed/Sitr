"""Pydantic data models shared across the Sitr pipeline, API, CLI, and logs."""

from __future__ import annotations

import re
import uuid
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class Decision(str, Enum):
    """Redaction decision for a candidate span."""

    REDACT = "REDACT"
    KEEP = "KEEP"
    REVIEW = "REVIEW"


class EntityType(str, Enum):
    """Supported sensitive entity types for Arabic & English documents."""

    AMOUNT = "AMOUNT"
    VERBAL_AMOUNT = "VERBAL_AMOUNT"
    PERCENTAGE = "PERCENTAGE"
    PARTY_NAME = "PARTY_NAME"
    PERSON = "PERSON"
    IBAN = "IBAN"
    BANK_ACCOUNT = "BANK_ACCOUNT"
    PHONE = "PHONE"
    EMAIL = "EMAIL"
    ID_NUMBER = "ID_NUMBER"
    COMMERCIAL_REG = "COMMERCIAL_REG"
    DATE = "DATE"
    ADDRESS = "ADDRESS"
    CONTRACT_ID = "CONTRACT_ID"
    SECRET = "SECRET"
    CUSTOM = "CUSTOM"
    OTHER = "OTHER"


_ENTITY_TYPE_ALIASES: dict[str, EntityType] = {
    "PARTY": EntityType.PARTY_NAME,
    "COMPANY": EntityType.PARTY_NAME,
    "ORG": EntityType.PARTY_NAME,
    "ORGANIZATION": EntityType.PARTY_NAME,
    "NAME": EntityType.PERSON,
    "MONEY": EntityType.AMOUNT,
    "CURRENCY": EntityType.AMOUNT,
    "PERCENT": EntityType.PERCENTAGE,
    "CR": EntityType.COMMERCIAL_REG,
    "ID": EntityType.ID_NUMBER,
}


def normalize_entity_type(label: str, *, strict: bool = False) -> EntityType:
    """Resolve a label string (exact EntityType or friendly alias) to an EntityType.

    When ``strict`` is True, unrecognized labels raise ``ValueError``.
    When ``strict`` is False, unrecognized labels fall back to ``EntityType.CUSTOM``.
    """
    cleaned = label.strip().upper().replace("-", "_").replace(" ", "_")
    if not cleaned:
        if strict:
            raise ValueError("Entity label cannot be empty.")
        return EntityType.CUSTOM
    try:
        return EntityType(cleaned)
    except ValueError:
        pass
    if cleaned in _ENTITY_TYPE_ALIASES:
        return _ENTITY_TYPE_ALIASES[cleaned]
    if strict:
        valid = ", ".join(e.value for e in EntityType)
        raise ValueError(f"Unsupported entity label '{label}'. Supported labels: {valid}")
    return EntityType.CUSTOM


CustomRuleMatchType = Literal["exact", "contains", "regex"]


class CustomRule(BaseModel):
    """User-defined detection rule for keywords, names, or regular expressions."""

    id: str = Field(default_factory=lambda: f"rule_{uuid.uuid4().hex[:8]}")
    name: str = Field(min_length=1, max_length=200)
    pattern: str = Field(min_length=1)
    match_type: CustomRuleMatchType = "contains"
    label: str = "CUSTOM"
    action: Decision = Decision.REDACT
    case_sensitive: bool = False
    enabled: bool = True

    @field_validator("id", mode="before")
    @classmethod
    def _ensure_id(cls, value: Any) -> str:
        if value is None or not str(value).strip():
            return f"rule_{uuid.uuid4().hex[:8]}"
        return str(value).strip()

    @field_validator("name", "pattern")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be empty or whitespace-only.")
        return stripped

    @field_validator("label")
    @classmethod
    def _normalize_label_str(cls, value: str) -> str:
        cleaned = value.strip().upper().replace("-", "_").replace(" ", "_")
        return cleaned or EntityType.CUSTOM.value

    @model_validator(mode="after")
    def _validate_regex_pattern(self) -> CustomRule:
        if self.match_type == "regex":
            try:
                flags = 0 if self.case_sensitive else re.IGNORECASE
                re.compile(self.pattern, flags)
            except re.error as exc:
                raise ValueError(f"Invalid regular expression '{self.pattern}': {exc}") from exc
        return self

    def resolved_entity_type(self) -> EntityType:
        """Map this rule's label to a canonical EntityType."""
        return normalize_entity_type(self.label, strict=False)


class CandidateSpan(BaseModel):
    """A detected or manually added span inside a document's raw Markdown."""

    id: str
    start: int
    end: int
    text: str
    entity_type: EntityType
    source: str
    confidence: float = Field(ge=0.0, le=1.0)
    decision: Decision
    reason: str = ""
    human_decision: Decision | None = None
    human_entity_type: EntityType | None = None
    resolved: bool = False

    def effective_decision(self) -> Decision:
        """Return the human decision if provided, otherwise the model decision."""
        return self.human_decision if self.human_decision is not None else self.decision

    def effective_entity_type(self) -> EntityType:
        """Return the human entity label if overridden, otherwise the original label."""
        return self.human_entity_type if self.human_entity_type is not None else self.entity_type


class DocumentState(BaseModel):
    """Complete state of an ingested document awaiting review or export."""

    doc_id: str
    filename: str
    raw_markdown: str
    spans: list[CandidateSpan] = Field(default_factory=list)
    ocr_backend: str
    detector_backends: list[str]
    decision_backend: str
    created_at: str
    unreadable_pages: list[int] = Field(default_factory=list)
    ocr_warnings: list[str] = Field(default_factory=list)


ReviewEventType = Literal[
    "REVIEW_RESOLVED",
    "OVERRIDE_KEEP_TO_REDACT",
    "OVERRIDE_REDACT_TO_KEEP",
    "MANUAL_ADD_MISSED",
    "LABEL_CHANGED",
    "CONFIRMED",
]


class ReviewEvent(BaseModel):
    """A logged human-in-the-loop review or correction event."""

    event_id: str
    doc_id: str
    span_id: str
    event_type: ReviewEventType
    model_decision: Decision | None
    model_confidence: float | None
    human_decision: Decision
    entity_type: EntityType
    span_text: str | None
    context_window: str | None
    model_config_snapshot: dict[str, Any] = Field(default_factory=dict)
    timestamp: str


class RedactionOutput(BaseModel):
    """Final output returned after pseudonymization and post-redaction leak scan."""

    doc_id: str
    redacted_markdown: str
    mapping: dict[str, str] = Field(default_factory=dict)
    unresolved_review_count: int = 0
    gate_passed: bool = True
    leak_warnings: list[str] = Field(default_factory=list)
    unreadable_pages: list[int] = Field(default_factory=list)
    ocr_warnings: list[str] = Field(default_factory=list)
