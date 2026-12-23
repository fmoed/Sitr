"""Heuristic rule-and-threshold decision engine (zero external ML deps)."""

from __future__ import annotations

import re
import uuid

from sitr.config import SitrSettings
from sitr.decision.base import DecisionEngine
from sitr.decision.policies import PolicyStore
from sitr.detectors.base import RawSpan
from sitr.schemas import CandidateSpan, Decision, EntityType

_AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_WHITESPACE_RE = re.compile(r"\s+")


def _normalize_term(text: str) -> str:
    """Normalize Arabic variants, diacritics, and whitespace for allowlist matching."""
    s = _AR_DIACRITICS_RE.sub("", text)
    s = (
        s.replace("\u0623", "\u0627")  # أ -> ا
        .replace("\u0625", "\u0627")  # إ -> ا
        .replace("\u0622", "\u0627")  # آ -> ا
        .replace("\u0629", "\u0647")  # ة -> ه
        .replace("\u0649", "\u064a")  # ى -> ي
    )
    return _WHITESPACE_RE.sub(" ", s).strip().casefold()

_HIGH_RISK_TYPES: frozenset[EntityType] = frozenset(
    {
        EntityType.IBAN,
        EntityType.EMAIL,
        EntityType.PHONE,
        EntityType.SECRET,
        EntityType.ID_NUMBER,
        EntityType.COMMERCIAL_REG,
        EntityType.AMOUNT,
        EntityType.VERBAL_AMOUNT,
        EntityType.BANK_ACCOUNT,
    }
)

_REVIEW_PRONE_TYPES: frozenset[EntityType] = frozenset(
    {
        EntityType.PERCENTAGE,
        EntityType.DATE,
        EntityType.OTHER,
    }
)


class HeuristicDecisionEngine(DecisionEngine):
    """Triage spans using configured thresholds and entity-type risk policies."""

    name = "heuristic"

    def __init__(self, settings: SitrSettings) -> None:
        self.redact_threshold = settings.redact_threshold
        self.keep_threshold = settings.keep_threshold
        self.policy_store = PolicyStore(settings.policies_path)
        raw_keep_terms = getattr(settings, "custom_keep_terms", ()) or ()
        self._custom_keep_terms: frozenset[str] = frozenset(
            norm
            for term in raw_keep_terms
            if isinstance(term, str) and (norm := _normalize_term(term))
        )

    def _matches_custom_keep_term(self, text: str) -> bool:
        return _normalize_term(text) in self._custom_keep_terms

    def decide(self, text: str, spans: list[RawSpan]) -> list[CandidateSpan]:
        policies = self.policy_store.load_policies()
        results: list[CandidateSpan] = []
        for idx, raw in enumerate(spans, start=1):
            decision, reason = self._classify(raw, policies)
            results.append(
                CandidateSpan(
                    id=f"span_{idx}_{uuid.uuid4().hex[:6]}",
                    start=raw.start,
                    end=raw.end,
                    text=raw.text,
                    entity_type=raw.entity_type,
                    source=raw.source,
                    confidence=raw.confidence,
                    decision=decision,
                    reason=reason,
                    resolved=(decision != Decision.REVIEW),
                )
            )
        return results

    def _classify(
        self,
        raw: RawSpan,
        policies: dict[EntityType, Decision] | None = None,
    ) -> tuple[Decision, str]:
        conf = raw.confidence
        ent = raw.entity_type

        if raw.forced_decision is not None:
            return (
                raw.forced_decision,
                raw.reason or f"Custom rule action -> {raw.forced_decision.value}",
            )

        if policies and ent in policies:
            policy_decision = policies[ent]
            return (
                policy_decision,
                f"Persistent label policy ({ent.value} -> {policy_decision.value})",
            )

        if self._custom_keep_terms and self._matches_custom_keep_term(raw.text):
            return (
                Decision.KEEP,
                "Matched custom keep term allowlist",
            )

        if ent in _HIGH_RISK_TYPES and conf >= self.redact_threshold:
            return (
                Decision.REDACT,
                raw.reason or f"High-risk {ent.value} ({conf:.2f} >= {self.redact_threshold:.2f})",
            )

        if ent in _REVIEW_PRONE_TYPES and conf < self.redact_threshold and conf > self.keep_threshold:
            return (
                Decision.REVIEW,
                raw.reason or f"Ambiguous {ent.value} ({conf:.2f}) requires human review",
            )

        if conf >= self.redact_threshold:
            return (
                Decision.REDACT,
                raw.reason or f"High confidence ({conf:.2f} >= {self.redact_threshold:.2f})",
            )

        if conf <= self.keep_threshold:
            return (
                Decision.KEEP,
                raw.reason or f"Low confidence ({conf:.2f} <= {self.keep_threshold:.2f})",
            )

        return (
            Decision.REVIEW,
            raw.reason
            or (
                f"Uncertain {ent.value} ({conf:.2f} in review band "
                f"[{self.keep_threshold:.2f}, {self.redact_threshold:.2f}])"
            ),
        )
