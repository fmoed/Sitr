"""Laya non-autoregressive System-1 decision engine (Apache-2.0, lazy-loaded)."""

from __future__ import annotations

import uuid
from typing import Any

from sitr.config import SitrSettings
from sitr.decision.base import DecisionEngine
from sitr.decision.policies import PolicyStore
from sitr.detectors.base import RawSpan
from sitr.review_log import extract_context_window
from sitr.schemas import CandidateSpan, Decision


class LayaDecisionEngine(DecisionEngine):
    """Classifies each candidate span with context via ``laya`` (calibrated probabilities)."""

    name = "laya"

    def __init__(self, settings: SitrSettings) -> None:
        self.model_name = settings.laya_model
        self.redact_threshold = settings.redact_threshold
        self.keep_threshold = settings.keep_threshold
        self.policy_store = PolicyStore(settings.policies_path)
        self._engine: Any = None

    def _get_engine(self) -> Any:
        if self._engine is None:
            try:
                import laya  # type: ignore[import-not-found]
            except ImportError as exc:
                raise RuntimeError(
                    "Laya is not installed. Install optional Laya decision support with:\n"
                    '  pip install -e ".[laya]"\n'
                    "Or set SITR_DECISION_BACKEND=heuristic."
                ) from exc
            self._engine = laya.load(self.model_name) if hasattr(laya, "load") else laya
        return self._engine

    def decide(self, text: str, spans: list[RawSpan]) -> list[CandidateSpan]:
        if not spans:
            return []

        policies = self.policy_store.load_policies()
        engine: Any = None
        results: list[CandidateSpan] = []

        for idx, raw in enumerate(spans, start=1):
            if raw.forced_decision is not None:
                decision = raw.forced_decision
                confidence = raw.confidence
                reason = raw.reason or f"Custom rule action -> {decision.value}"
            elif raw.entity_type in policies:
                decision = policies[raw.entity_type]
                confidence = raw.confidence
                reason = f"Persistent label policy ({raw.entity_type.value} -> {decision.value})"
            else:
                if engine is None:
                    engine = self._get_engine()
                context = extract_context_window(text, raw.start, raw.end, radius=100)
                prompt = (
                    f"Entity type: {raw.entity_type.value}. "
                    f"Span: '{raw.text}'. "
                    f"Context: {context}. "
                    "Should this span be REDACT or KEEP or REVIEW?"
                )
                decision, confidence, reason = self._predict_one(engine, prompt, raw)
            results.append(
                CandidateSpan(
                    id=f"span_{idx}_{uuid.uuid4().hex[:6]}",
                    start=raw.start,
                    end=raw.end,
                    text=raw.text,
                    entity_type=raw.entity_type,
                    source=raw.source,
                    confidence=confidence,
                    decision=decision,
                    reason=reason,
                    resolved=(decision != Decision.REVIEW),
                )
            )
        return results

    def _predict_one(
        self, engine: Any, prompt: str, raw: RawSpan
    ) -> tuple[Decision, float, str]:
        if hasattr(engine, "classify"):
            pred = engine.classify(prompt, labels=["REDACT", "KEEP", "REVIEW"])
        elif hasattr(engine, "predict"):
            pred = engine.predict(prompt)
        elif callable(engine):
            pred = engine(prompt)
        else:
            raise RuntimeError("Loaded Laya engine does not expose a supported classify/predict API.")

        if isinstance(pred, dict):
            score = float(pred.get("score", pred.get("confidence", raw.confidence)))
            label = str(pred.get("label", "")).upper()
        else:
            score = raw.confidence
            label = str(pred).upper()

        if label in {"REDACT", "KEEP", "REVIEW"}:
            decision = Decision(label)
        elif score >= self.redact_threshold:
            decision = Decision.REDACT
        elif score <= self.keep_threshold:
            decision = Decision.KEEP
        else:
            decision = Decision.REVIEW

        return decision, min(max(score, 0.0), 1.0), f"Laya ({self.model_name}): {decision.value}"
