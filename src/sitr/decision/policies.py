"""Persistent label/category redaction policies backed by a local JSON file."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from sitr.schemas import Decision, EntityType, normalize_entity_type

logger = logging.getLogger(__name__)


class PolicyStore:
    """Loads and persists entity-type redaction policies (e.g., DATE -> KEEP)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    def load_policies(self) -> dict[EntityType, Decision]:
        """Load saved label policies from disk. Returns {} if the file does not exist."""
        with self._lock:
            if not self.path.exists():
                return {}
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Failed to read policies file '%s': %s", self.path, exc)
                return {}

            mapping = raw.get("policies", raw) if isinstance(raw, dict) else {}
            if not isinstance(mapping, dict):
                return {}

            policies: dict[EntityType, Decision] = {}
            for raw_label, raw_decision in mapping.items():
                try:
                    entity_type = normalize_entity_type(str(raw_label), strict=True)
                    decision = Decision(str(raw_decision).strip().upper())
                    policies[entity_type] = decision
                except ValueError as exc:
                    logger.warning(
                        "Skipping invalid policy entry '%s': '%s' (%s)",
                        raw_label,
                        raw_decision,
                        exc,
                    )
            return policies

    def load_policies_dict(self) -> dict[str, str]:
        """Return saved policies as a JSON-friendly ``{label_str: decision_str}`` dict."""
        return {ent.value: dec.value for ent, dec in self.load_policies().items()}

    def save_policies(self, policies: dict[EntityType, Decision]) -> dict[EntityType, Decision]:
        """Atomically persist all label policies to disk."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            serialized = {
                "policies": {ent.value: dec.value for ent, dec in sorted(policies.items(), key=lambda i: i[0].value)}
            }
            tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp_path.write_text(
                json.dumps(serialized, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            tmp_path.replace(self.path)
            return dict(policies)

    def set_policy(self, label: str | EntityType, decision: Decision) -> dict[EntityType, Decision]:
        """Set or update a single label policy and persist to disk."""
        entity_type = (
            label if isinstance(label, EntityType) else normalize_entity_type(label, strict=True)
        )
        with self._lock:
            policies = self.load_policies()
            policies[entity_type] = decision
            return self.save_policies(policies)

    def replace_policies(self, raw_policies: dict[str, str | Decision]) -> dict[EntityType, Decision]:
        """Validate and replace the entire policy map on disk."""
        validated: dict[EntityType, Decision] = {}
        for raw_label, raw_decision in raw_policies.items():
            entity_type = normalize_entity_type(str(raw_label), strict=True)
            decision = (
                raw_decision
                if isinstance(raw_decision, Decision)
                else Decision(str(raw_decision).strip().upper())
            )
            validated[entity_type] = decision
        return self.save_policies(validated)

    def delete_policy(self, label: str | EntityType) -> dict[EntityType, Decision]:
        """Delete a single label policy if present and persist to disk."""
        entity_type = (
            label if isinstance(label, EntityType) else normalize_entity_type(label, strict=True)
        )
        with self._lock:
            policies = self.load_policies()
            policies.pop(entity_type, None)
            return self.save_policies(policies)

    def clear_policies(self) -> dict[EntityType, Decision]:
        """Remove all saved label policies."""
        return self.save_policies({})
