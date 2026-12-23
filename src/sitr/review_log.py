"""Toggleable review/correction logger (SQLite or JSONL) for future fine-tuning."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sitr.config import SitrSettings
from sitr.schemas import Decision, EntityType, ReviewEvent, ReviewEventType

_OVERRIDE_AND_ACTION_TYPES: frozenset[str] = frozenset(
    {
        "OVERRIDE_KEEP_TO_REDACT",
        "OVERRIDE_REDACT_TO_KEEP",
        "MANUAL_ADD_MISSED",
        "LABEL_CHANGED",
        "REVIEW_RESOLVED",
    }
)

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS review_events (
    event_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    span_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    model_decision TEXT,
    model_confidence REAL,
    human_decision TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    span_text TEXT,
    context_window TEXT,
    model_config_snapshot TEXT NOT NULL,
    timestamp TEXT NOT NULL
)
"""


def classify_review_event(
    *,
    is_manual_add: bool,
    model_decision: Decision | None,
    human_decision: Decision,
    original_entity_type: EntityType,
    human_entity_type: EntityType | None,
) -> ReviewEventType:
    """Classify a human review action into its fine-tuning event category."""
    if is_manual_add:
        return "MANUAL_ADD_MISSED"
    if model_decision == Decision.KEEP and human_decision == Decision.REDACT:
        return "OVERRIDE_KEEP_TO_REDACT"
    if model_decision == Decision.REDACT and human_decision == Decision.KEEP:
        return "OVERRIDE_REDACT_TO_KEEP"
    if model_decision == Decision.REVIEW:
        return "REVIEW_RESOLVED"
    if human_entity_type is not None and human_entity_type != original_entity_type:
        return "LABEL_CHANGED"
    return "CONFIRMED"


def extract_context_window(text: str, start: int, end: int, radius: int = 80) -> str:
    """Return a clean surrounding context slice around [start:end]."""
    ctx_start = max(0, start - radius)
    ctx_end = min(len(text), end + radius)
    return text[ctx_start:ctx_end]


class ReviewLogger:
    """Persists human review/correction events according to privacy mode settings."""

    def __init__(self, settings: SitrSettings) -> None:
        self.settings = settings
        self.enabled: bool = settings.review_log_enabled and settings.review_log_mode != "off"
        self.mode: str = settings.review_log_mode
        self.format: str = settings.review_log_format
        self.path: Path = Path(settings.review_log_path)

    def log_event(
        self,
        *,
        doc_id: str,
        span_id: str,
        event_type: ReviewEventType,
        model_decision: Decision | None,
        model_confidence: float | None,
        human_decision: Decision,
        entity_type: EntityType,
        span_text: str | None,
        context_window: str | None,
    ) -> ReviewEvent | None:
        """Record a review event if enabled and permitted by the configured mode."""
        if not self.enabled or self.mode == "off":
            return None

        if self.mode == "overrides_only" and event_type not in _OVERRIDE_AND_ACTION_TYPES:
            return None

        if self.mode == "anonymized":
            stored_text = None
            stored_context = None
        else:
            stored_text = span_text
            stored_context = context_window

        event = ReviewEvent(
            event_id=str(uuid.uuid4()),
            doc_id=doc_id,
            span_id=span_id,
            event_type=event_type,
            model_decision=model_decision,
            model_confidence=model_confidence,
            human_decision=human_decision,
            entity_type=entity_type,
            span_text=stored_text,
            context_window=stored_context,
            model_config_snapshot=self.settings.active_model_summary(),
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

        self._persist(event)
        return event

    def _persist(self, event: ReviewEvent) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.format == "jsonl":
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(event.model_dump_json() + "\n")
            return

        # Default: SQLite (create table lazily only on first write)
        with sqlite3.connect(str(self.path)) as conn:
            conn.execute(_CREATE_TABLE_SQL)
            conn.execute(
                """
                INSERT INTO review_events (
                    event_id, doc_id, span_id, event_type,
                    model_decision, model_confidence, human_decision,
                    entity_type, span_text, context_window,
                    model_config_snapshot, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.doc_id,
                    event.span_id,
                    event.event_type,
                    event.model_decision.value if event.model_decision else None,
                    event.model_confidence,
                    event.human_decision.value,
                    event.entity_type.value,
                    event.span_text,
                    event.context_window,
                    json.dumps(event.model_config_snapshot, ensure_ascii=False),
                    event.timestamp,
                ),
            )
            conn.commit()

    def read_events(self) -> list[dict[str, Any]]:
        """Read all stored review events without creating files if none exist."""
        if not self.path.exists():
            return []

        if self.format == "jsonl":
            events: list[dict[str, Any]] = []
            with self.path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    stripped = line.strip()
                    if stripped:
                        events.append(json.loads(stripped))
            return events

        with sqlite3.connect(str(self.path)) as conn:
            conn.row_factory = sqlite3.Row
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "review_events" not in tables:
                return []
            rows = conn.execute(
                "SELECT * FROM review_events ORDER BY timestamp ASC"
            ).fetchall()
            result: list[dict[str, Any]] = []
            for row in rows:
                item = dict(row)
                try:
                    item["model_config_snapshot"] = json.loads(
                        item.get("model_config_snapshot") or "{}"
                    )
                except json.JSONDecodeError:
                    item["model_config_snapshot"] = {}
                result.append(item)
            return result

    def get_stats(self) -> dict[str, Any]:
        """Return aggregate statistics about logged review/correction events."""
        events = self.read_events()
        by_event_type: dict[str, int] = {}
        by_entity_type: dict[str, int] = {}
        for ev in events:
            et = ev.get("event_type", "UNKNOWN")
            by_event_type[et] = by_event_type.get(et, 0) + 1
            ent = ev.get("entity_type", "OTHER")
            by_entity_type[ent] = by_entity_type.get(ent, 0) + 1

        return {
            "enabled": self.enabled,
            "mode": self.mode,
            "format": self.format,
            "path": str(self.path),
            "total_events": len(events),
            "by_event_type": by_event_type,
            "by_entity_type": by_entity_type,
        }

    def export_finetuning_jsonl(self, output_path: Path | None = None) -> str:
        """Export stored events as fine-tuning-ready JSONL text (optionally to disk)."""
        events = self.read_events()
        lines = [json.dumps(ev, ensure_ascii=False) for ev in events]
        jsonl_text = ("\n".join(lines) + "\n") if lines else ""
        if output_path is not None:
            output_path = Path(output_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(jsonl_text, encoding="utf-8")
        return jsonl_text
