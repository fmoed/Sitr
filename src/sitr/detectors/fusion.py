"""Cross-detector span fusion: agreement boosts, type conflicts go to REVIEW.

Replaces the naive "highest confidence wins, losers vanish" deduplication
*between* detectors (``deduplicate_spans`` still runs inside each detector).
Design (see docs/COMPARISON_AND_RESEARCH.ar.md §2):

1. Exact-bound duplicates from several sources with the same type merge into
   one span — confidence rises modestly per agreeing source (capped), and
   provenance (sources/reasons) is preserved instead of discarded.
2. Overlapping spans of the *same* type keep the longest candidate (nested
   mentions like "John" vs "John Smith") with the same agreement boost.
3. Overlapping spans of *different* types are a genuine conflict: the
   higher-priority candidate is kept but forced to ``REVIEW`` with both
   types named in the reason — a human decides, software does not guess.
4. An explicit user rule (``forced_decision`` from a custom rule) always
   wins its overlap cluster without a REVIEW — the user's rule is policy.

Priority order: forced user rules > structured validators
(arabic/english regex) > neural NER (privacy_filter/presidio/gliner) >
LLM detectors (ollama). Complexity is O(n log n) via a priority-ordered
greedy pass over sorted candidates (no pairwise O(n²) scan).
"""

from __future__ import annotations

from dataclasses import replace

from sitr.detectors.base import RawSpan
from sitr.schemas import Decision

_STRUCTURED_SOURCES = {"arabic_regex", "english_regex"}
_NEURAL_SOURCES = {"privacy_filter", "presidio", "gliner"}
_LLM_SOURCES = {"ollama_llm", "ollama"}


def source_priority(source: str) -> int:
    """Trust rank of a detector source for fusion tie-breaking (higher wins)."""
    base = source.split("+")[0]
    if base.startswith("custom_rule"):
        return 4
    if base in _STRUCTURED_SOURCES:
        return 3
    if base in _NEURAL_SOURCES:
        return 2
    if base in _LLM_SOURCES:
        return 1
    return 2


def _priority_key(span: RawSpan) -> tuple[int, int, float, int]:
    return (
        1 if span.forced_decision is not None else 0,
        source_priority(span.source),
        span.confidence,
        span.end - span.start,
    )


def _distinct_sources(spans: list[RawSpan]) -> list[str]:
    seen: list[str] = []
    for span in spans:
        for part in span.source.split("+"):
            if part and part not in seen:
                seen.append(part)
    return seen


def _merged_same_type(spans: list[RawSpan], *, agreement_boost: float, max_confidence: float) -> RawSpan:
    """Merge same-type overlapping/exact spans: longest wins, agreement boosts."""
    winner = max(spans, key=lambda s: ((s.end - s.start), s.confidence, source_priority(s.source)))
    sources = _distinct_sources(spans)
    agreeing = max(0, len(sources) - 1)
    confidence = min(max_confidence, winner.confidence + agreement_boost * agreeing)
    reasons: list[str] = []
    for span in spans:
        if span.reason and span.reason not in reasons:
            reasons.append(span.reason)
    # Forced-decision propagation: explicit custom rules (top tier) always
    # win their cluster. Otherwise only the winner's forced decision carries
    # over — an advisory forced REVIEW from a weaker source (e.g. a
    # review-only Ollama span capped at 0.74) must never demote a stronger
    # structured span that won the merge.
    custom_forced = [
        s
        for s in spans
        if s.forced_decision is not None and source_priority(s.source) == 4
    ]
    if custom_forced:
        forced = max(custom_forced, key=lambda s: s.confidence).forced_decision
    else:
        forced = winner.forced_decision
    return replace(
        winner,
        confidence=confidence,
        source="+".join(sorted(sources)),
        forced_decision=forced,
        reason=" | also: ".join(reasons) if len(reasons) > 1 else winner.reason,
    )


def _overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def fuse_spans(
    spans: list[RawSpan],
    *,
    agreement_boost: float = 0.05,
    max_confidence: float = 0.99,
) -> list[RawSpan]:
    """Fuse candidate spans from multiple detectors (see module docstring)."""
    candidates = [s for s in spans if s.end > s.start]
    if not candidates:
        return []

    # Step 1: group exact-bound duplicates; same-type ones merge immediately,
    # different-type exact duplicates stay as competing groups for step 2.
    by_bounds: dict[tuple[int, int], list[RawSpan]] = {}
    for span in candidates:
        by_bounds.setdefault((span.start, span.end), []).append(span)
    groups: list[RawSpan] = []
    for same_bounds in by_bounds.values():
        by_type: dict[str, list[RawSpan]] = {}
        for span in same_bounds:
            by_type.setdefault(span.entity_type.value, []).append(span)
        for type_spans in by_type.values():
            if len(type_spans) == 1:
                groups.append(type_spans[0])
            else:
                groups.append(
                    _merged_same_type(
                        type_spans, agreement_boost=agreement_boost, max_confidence=max_confidence
                    )
                )

    # Step 2: greedy acceptance in priority order; resolve overlaps against
    # already-accepted spans (same-type merge / forced-win / conflict-REVIEW).
    groups.sort(key=_priority_key, reverse=True)
    accepted: list[RawSpan] = []
    for group in groups:
        overlapping_idx = [
            i
            for i, kept in enumerate(accepted)
            if _overlaps(group.start, group.end, kept.start, kept.end)
        ]
        if not overlapping_idx:
            accepted.append(group)
            continue

        # A forced user decision in the cluster wins silently (no REVIEW),
        # regardless of which side of the overlap carries it.
        cluster = [accepted[i] for i in overlapping_idx]
        if group.forced_decision is not None and all(k.forced_decision is None for k in cluster):
            for i in sorted(overlapping_idx, reverse=True):
                accepted.pop(i)
            accepted.append(group)
            continue
        if any(k.forced_decision is not None for k in cluster):
            continue  # accepted forced span(s) win; drop the challenger

        same_type = [k for k in cluster if k.entity_type == group.entity_type]
        conflict = [k for k in cluster if k.entity_type != group.entity_type]
        if same_type and not conflict:
            merged = _merged_same_type(
                [*same_type, group], agreement_boost=agreement_boost, max_confidence=max_confidence
            )
            for i in sorted(overlapping_idx, reverse=True):
                accepted.pop(i)
            accepted.append(merged)
            continue

        # Type conflict (possibly alongside same-type hits): keep the
        # already-accepted higher-priority span(s), force REVIEW on the
        # winner(s) involved, and name the losing type(s) in the reason.
        loser_types = sorted({group.entity_type.value} | {k.entity_type.value for k in conflict if k not in same_type})
        winner_types = sorted({k.entity_type.value for k in cluster})
        for i in overlapping_idx:
            kept = accepted[i]
            if kept.entity_type.value in winner_types:
                accepted[i] = replace(
                    kept,
                    forced_decision=Decision.REVIEW,
                    reason=(
                        f"{kept.reason} | fusion conflict ({', '.join(winner_types)} vs "
                        f"{', '.join(loser_types)}): human review required"
                    ).strip(" |"),
                )
    accepted.sort(key=lambda s: (s.start, s.end))
    return accepted
