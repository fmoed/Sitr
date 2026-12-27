"""Local Ollama LLM entity detector (e.g., qwen2.5:7b)."""

from __future__ import annotations

import json
from typing import Any

import httpx

from sitr.detectors.base import Detector, RawSpan, deduplicate_spans
from sitr.schemas import Decision, normalize_entity_type

_PROMPT_TEMPLATE = (
    "Extract all sensitive entities from the following contract text (Arabic or English). "
    "Return a JSON array of objects with keys: 'text' (exact substring), "
    "'entity_type' (one of: AMOUNT, VERBAL_AMOUNT, PERCENTAGE, PARTY_NAME, PERSON, "
    "IBAN, BANK_ACCOUNT, PHONE, EMAIL, ID_NUMBER, COMMERCIAL_REG, DATE, ADDRESS, "
    "CONTRACT_ID, SECRET, OTHER), and 'confidence' (0.0 to 1.0). "
    "Return ONLY valid JSON without markdown fences.\n\nTEXT:\n{text}"
)


class OllamaDetector(Detector):
    """Calls a local Ollama LLM to detect contextual sensitive entities.

    When ``review_only=True`` (the fail-closed default), emitted spans are capped
    at confidence ``0.74`` and flagged ``forced_decision=Decision.REVIEW`` so the
    LLM can only *add* candidates for human review and can never overwrite
    higher-confidence regex REDACT spans or auto-KEEP anything.
    """

    name = "ollama_llm"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen2.5:7b",
        timeout: float = 90.0,
        review_only: bool = True,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.review_only = review_only

    def detect(self, text: str) -> list[RawSpan]:
        if not text:
            return []

        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": _PROMPT_TEMPLATE.format(text=text),
            "format": "json",
            "stream": False,
        }
        try:
            response = httpx.post(url, json=payload, timeout=self.timeout)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"Failed to connect to Ollama at {self.base_url} (model '{self.model}'): {exc}"
            ) from exc

        raw_response = str(response.json().get("response", "")).strip()
        items = self._parse_items(raw_response)
        spans: list[RawSpan] = []

        for item in items:
            if not isinstance(item, dict):
                continue
            snippet = str(item.get("text", "")).strip()
            if not snippet:
                continue
            raw_type = str(item.get("entity_type", "OTHER"))
            entity_type = normalize_entity_type(raw_type, strict=False)
            try:
                confidence = min(max(float(item.get("confidence", 0.75)), 0.0), 1.0)
            except (TypeError, ValueError):
                confidence = 0.75

            if self.review_only:
                confidence = min(confidence, 0.74)
                forced_decision: Decision | None = Decision.REVIEW
                reason = f"Ollama LLM ({self.model}) — review-only suggestion"
            else:
                forced_decision = None
                reason = f"Ollama LLM ({self.model})"

            search_from = 0
            while True:
                idx = text.find(snippet, search_from)
                if idx == -1:
                    break
                spans.append(
                    RawSpan(
                        start=idx,
                        end=idx + len(snippet),
                        text=snippet,
                        entity_type=entity_type,
                        source=self.name,
                        confidence=confidence,
                        reason=reason,
                        forced_decision=forced_decision,
                    )
                )
                search_from = idx + len(snippet)

        return deduplicate_spans(spans)

    @staticmethod
    def _parse_items(raw_response: str) -> list[Any]:
        try:
            parsed = json.loads(raw_response)
        except json.JSONDecodeError:
            return []
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            for key in ("entities", "spans", "results", "items"):
                if isinstance(parsed.get(key), list):
                    return parsed[key]
        return []
