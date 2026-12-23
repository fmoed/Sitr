"""User-defined custom detection rules backed by a local JSON file (Apache-2.0)."""

from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, Literal

from sitr.detectors.base import Detector, RawSpan
from sitr.schemas import CustomRule

logger = logging.getLogger(__name__)


def _compile_rule_pattern(rule: CustomRule) -> re.Pattern[str]:
    """Compile a CustomRule into a regular expression respecting match_type and casing."""
    flags = 0 if rule.case_sensitive else re.IGNORECASE
    if rule.match_type == "regex":
        return re.compile(rule.pattern, flags)

    escaped = re.escape(rule.pattern)
    if rule.match_type == "exact":
        prefix = r"(?<!\w)" if rule.pattern[0].isalnum() or rule.pattern[0] == "_" else ""
        suffix = r"(?!\w)" if rule.pattern[-1].isalnum() or rule.pattern[-1] == "_" else ""
        return re.compile(f"{prefix}{escaped}{suffix}", flags)

    # Default: "contains"
    return re.compile(escaped, flags)


class CustomRulesStore:
    """Persistent JSON-backed store for user-defined CustomRule entries."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    def load_rules(self) -> list[CustomRule]:
        """Load all rules from disk. Returns an empty list if the file does not exist."""
        with self._lock:
            if not self.path.exists():
                return []
            try:
                raw_data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Failed to read custom rules file '%s': %s", self.path, exc)
                return []

            items = raw_data.get("rules", []) if isinstance(raw_data, dict) else raw_data
            if not isinstance(items, list):
                logger.warning("Custom rules file '%s' has unexpected format.", self.path)
                return []

            rules: list[CustomRule] = []
            for idx, entry in enumerate(items):
                try:
                    rules.append(CustomRule.model_validate(entry))
                except Exception as exc:
                    logger.warning(
                        "Skipping invalid custom rule at index %d in '%s': %s",
                        idx,
                        self.path,
                        exc,
                    )
            return rules

    def save_rules(self, rules: list[CustomRule]) -> list[CustomRule]:
        """Atomically persist the full list of CustomRule entries to disk."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"rules": [rule.model_dump(mode="json") for rule in rules]}
            tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            tmp_path.replace(self.path)
            return list(rules)

    def add_rule(self, rule: CustomRule) -> tuple[CustomRule, list[CustomRule]]:
        """Append a new rule (or replace if ID collides) and persist to disk."""
        with self._lock:
            rules = self.load_rules()
            existing_ids = {r.id for r in rules}
            if rule.id in existing_ids:
                rules = [rule if r.id == rule.id else r for r in rules]
            else:
                rules.append(rule)
            self.save_rules(rules)
            return rule, rules

    def update_rule(
        self, rule_id: str, updates: dict[str, Any]
    ) -> tuple[CustomRule, list[CustomRule]]:
        """Update fields of an existing rule by ID and persist to disk."""
        with self._lock:
            rules = self.load_rules()
            updated_rule: CustomRule | None = None
            new_rules: list[CustomRule] = []
            for existing in rules:
                if existing.id == rule_id:
                    merged = existing.model_dump()
                    merged.update({k: v for k, v in updates.items() if v is not None})
                    merged["id"] = rule_id
                    updated_rule = CustomRule.model_validate(merged)
                    new_rules.append(updated_rule)
                else:
                    new_rules.append(existing)
            if updated_rule is None:
                raise KeyError(f"Custom rule '{rule_id}' not found.")
            self.save_rules(new_rules)
            return updated_rule, new_rules

    def delete_rule(self, rule_id: str) -> list[CustomRule]:
        """Remove a rule by ID and persist to disk. Raises KeyError if not found."""
        with self._lock:
            rules = self.load_rules()
            remaining = [r for r in rules if r.id != rule_id]
            if len(remaining) == len(rules):
                raise KeyError(f"Custom rule '{rule_id}' not found.")
            self.save_rules(remaining)
            return remaining

    def import_rules(
        self,
        raw_items: list[dict[str, Any]] | list[CustomRule],
        *,
        mode: Literal["merge", "replace"] = "merge",
    ) -> tuple[int, list[CustomRule]]:
        """Validate and import rules using 'merge' (upsert by ID) or 'replace' mode."""
        validated: list[CustomRule] = [
            item if isinstance(item, CustomRule) else CustomRule.model_validate(item)
            for item in raw_items
        ]
        with self._lock:
            if mode == "replace":
                saved = self.save_rules(validated)
                return len(validated), saved

            existing = self.load_rules()
            by_id: dict[str, CustomRule] = {r.id: r for r in existing}
            order: list[str] = [r.id for r in existing]
            for rule in validated:
                if rule.id not in by_id:
                    order.append(rule.id)
                by_id[rule.id] = rule
            merged = [by_id[rid] for rid in order]
            saved = self.save_rules(merged)
            return len(validated), saved


class CustomRulesDetector(Detector):
    """Detects user-configured keywords, exact phrases, and regular expressions."""

    name = "custom_rules"

    def __init__(self, store: CustomRulesStore) -> None:
        self.store = store

    def detect(self, text: str) -> list[RawSpan]:
        """Run all enabled custom rules against ``text`` and return RawSpans."""
        if not text:
            return []

        rules = self.store.load_rules()
        spans: list[RawSpan] = []

        for rule in rules:
            if not rule.enabled:
                continue
            try:
                compiled = _compile_rule_pattern(rule)
            except re.error as exc:
                logger.warning("Skipping custom rule '%s' due to regex error: %s", rule.id, exc)
                continue

            entity_type = rule.resolved_entity_type()
            for match in compiled.finditer(text):
                start, end = match.start(), match.end()
                if end <= start:
                    continue
                spans.append(
                    RawSpan(
                        start=start,
                        end=end,
                        text=text[start:end],
                        entity_type=entity_type,
                        source=f"custom_rule:{rule.id}",
                        confidence=1.0,
                        reason=f"Custom rule '{rule.name}' ({rule.match_type}) -> {rule.action.value}",
                        forced_decision=rule.action,
                    )
                )

        return spans
