"""Decision engine factory and exports."""

from __future__ import annotations

from sitr.config import SitrSettings
from sitr.decision.base import DecisionEngine
from sitr.decision.heuristic import HeuristicDecisionEngine
from sitr.decision.laya_engine import LayaDecisionEngine
from sitr.decision.policies import PolicyStore


def build_decision_engine(settings: SitrSettings) -> DecisionEngine:
    """Instantiate the configured decision engine from SitrSettings."""
    backend = settings.decision_backend
    if backend == "heuristic":
        return HeuristicDecisionEngine(settings)
    if backend == "laya":
        return LayaDecisionEngine(settings)
    raise ValueError(f"Unsupported decision backend: {backend}")


__all__ = [
    "DecisionEngine",
    "HeuristicDecisionEngine",
    "LayaDecisionEngine",
    "PolicyStore",
    "build_decision_engine",
]
