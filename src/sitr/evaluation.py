"""Evaluation metrics for Sitr OCR and PII-detection quality (offline, no models).

This module is the measurement core of the automatic evaluation harness
(see ``docs/STUDY_AND_EVALUATION_PLAN.ar.md`` and ``scripts/run_eval.py``):

* **OCR quality** — Character Error Rate (CER) and Word Error Rate (WER)
  between a gold transcript and a backend's extracted Markdown.
* **Detection quality** — span-level precision / recall / F1 in two flavours:
  *strict* (same type and identical character boundaries, the protocol used
  by the OpenAI Privacy Filter evaluation) and *overlap* (any intersection,
  the lenient protocol used e.g. by PII-TRACE), reported overall and per
  entity type.
* **Security-oriented rates** — ``leak_rate``: share of gold sensitive spans
  not fully covered by a REDACT-effective prediction (a false negative is a
  data leak, so this is the number that matters most), and ``review_rate``:
  share of predictions sent to a human (operational burden).

Gold annotations are text-based (``{"text": ..., "type": ...}``) and are
expanded to character offsets against the document at evaluation time, which
keeps fixtures robust to innocent whitespace edits in the documents.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

# Entity types whose omission from the redacted output constitutes a leak.
SENSITIVE_TYPES: frozenset[str] = frozenset(
    {
        "AMOUNT",
        "VERBAL_AMOUNT",
        "PARTY_NAME",
        "PERSON",
        "IBAN",
        "BANK_ACCOUNT",
        "PHONE",
        "EMAIL",
        "ID_NUMBER",
        "COMMERCIAL_REG",
        "ADDRESS",
        "CONTRACT_ID",
        "SECRET",
        "CUSTOM",
        "OTHER",
    }
)

_WHITESPACE_RE = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# OCR text metrics
# ---------------------------------------------------------------------------

def _levenshtein(a: Sequence[Any], b: Sequence[Any]) -> int:
    """Classic Levenshtein distance with a single rolling DP row."""
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(
                min(
                    previous[j] + 1,               # deletion
                    current[j - 1] + 1,            # insertion
                    previous[j - 1] + (ca != cb),  # substitution / match
                )
            )
        previous = current
    return previous[-1]


def normalize_for_ocr_compare(text: str, *, strip_markdown: bool = False) -> str:
    """Normalize whitespace (and optionally Markdown punctuation) for CER/WER."""
    normalized = unicodedata.normalize("NFC", text or "")
    if strip_markdown:
        normalized = re.sub(r"[#>*`_~|]", " ", normalized)
        normalized = normalized.replace("-", " ")
    return _WHITESPACE_RE.sub(" ", normalized).strip()


def character_error_rate(gold: str, predicted: str, *, strip_markdown: bool = False) -> float:
    """CER = edit distance / gold length. 0.0 is perfect; >1.0 means worse than empty."""
    g = normalize_for_ocr_compare(gold, strip_markdown=strip_markdown)
    p = normalize_for_ocr_compare(predicted, strip_markdown=strip_markdown)
    if not g:
        return 0.0 if not p else 1.0
    return _levenshtein(list(g), list(p)) / len(g)


def word_error_rate(gold: str, predicted: str, *, strip_markdown: bool = False) -> float:
    """WER = word edit distance / gold word count. 0.0 is perfect."""
    g = normalize_for_ocr_compare(gold, strip_markdown=strip_markdown).split()
    p = normalize_for_ocr_compare(predicted, strip_markdown=strip_markdown).split()
    if not g:
        return 0.0 if not p else 1.0
    return _levenshtein(g, p) / len(g)


def evaluate_ocr_text(gold: str, predicted: str) -> dict[str, Any]:
    """Return CER/WER (raw and Markdown-stripped) plus length diagnostics."""
    return {
        "cer": round(character_error_rate(gold, predicted), 4),
        "wer": round(word_error_rate(gold, predicted), 4),
        "cer_stripped": round(character_error_rate(gold, predicted, strip_markdown=True), 4),
        "wer_stripped": round(word_error_rate(gold, predicted, strip_markdown=True), 4),
        "gold_chars": len(normalize_for_ocr_compare(gold)),
        "pred_chars": len(normalize_for_ocr_compare(predicted)),
        "gold_words": len(normalize_for_ocr_compare(gold).split()),
        "pred_words": len(normalize_for_ocr_compare(predicted).split()),
    }


# ---------------------------------------------------------------------------
# Detection (span) metrics
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GoldSpan:
    """A gold entity identified by its exact text and type (offset-free)."""

    text: str
    entity_type: str


@dataclass
class OffsetSpan:
    """An entity resolved to character offsets in a document."""

    start: int
    end: int
    entity_type: str
    text: str = ""
    decision: str = ""  # effective decision for predictions; "" for gold

    @property
    def span_id(self) -> str:
        return f"{self.entity_type}[{self.start}:{self.end}]"


def _coerce_gold(raw: Mapping[str, Any] | GoldSpan | Any) -> GoldSpan:
    if isinstance(raw, GoldSpan):
        return raw
    if isinstance(raw, Mapping):
        return GoldSpan(text=str(raw["text"]), entity_type=str(raw.get("type", raw.get("entity_type", "OTHER"))).upper())
    return GoldSpan(text=str(raw.text), entity_type=str(raw.entity_type).upper())


def expand_gold_spans(text: str, gold: Iterable[Any]) -> list[OffsetSpan]:
    """Resolve every occurrence of each gold text to character offsets.

    Repeated sensitive values (a party name or amount used many times) are
    annotated once in the fixture and expanded to all occurrences here.
    """
    resolved: list[OffsetSpan] = []
    # Longest texts first so that, e.g., "125,000.00 دولار" wins over the
    # substring "25,000.00 دولار" occurring inside it.
    entries = sorted((_coerce_gold(raw) for raw in gold), key=lambda e: -len(e.text))
    for entry in entries:
        if not entry.text:
            continue
        search_from = 0
        while True:
            idx = text.find(entry.text, search_from)
            if idx == -1:
                break
            end = idx + len(entry.text)
            overlaps = any(idx < s.end and end > s.start for s in resolved)
            if not overlaps:
                resolved.append(OffsetSpan(idx, end, entry.entity_type, entry.text))
            search_from = end
    resolved.sort(key=lambda s: (s.start, s.end))
    return resolved


def coerce_predictions(spans: Iterable[Any]) -> list[OffsetSpan]:
    """Adapt pipeline ``CandidateSpan`` objects (or plain dicts) to OffsetSpan."""
    out: list[OffsetSpan] = []
    for span in spans:
        if isinstance(span, Mapping):
            entity = str(span.get("entity_type", "OTHER")).upper()
            decision = str(span.get("decision", "")).upper()
            out.append(OffsetSpan(int(span["start"]), int(span["end"]), entity, str(span.get("text", "")), decision))
            continue
        entity = str(getattr(span, "entity_type", "OTHER")).upper()
        # Enum values stringify as "EntityType.X" in some contexts; normalise.
        entity = entity.rsplit(".", 1)[-1]
        effective = getattr(span, "effective_decision", None)
        decision = str(effective()).upper() if callable(effective) else str(getattr(span, "decision", "")).upper()
        decision = decision.rsplit(".", 1)[-1]
        out.append(
            OffsetSpan(
                int(span.start),
                int(span.end),
                entity,
                str(getattr(span, "text", "")),
                decision,
            )
        )
    return out


def _prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def _match(gold: list[OffsetSpan], pred: list[OffsetSpan], *, mode: str) -> tuple[int, list[OffsetSpan], list[OffsetSpan]]:
    """Greedy bipartite matching; returns (tp, unmatched_gold, unmatched_pred)."""
    candidates: list[tuple[int, int, int]] = []  # (sort_key, gold_idx, pred_idx)
    for gi, g in enumerate(gold):
        for pi, p in enumerate(pred):
            if g.entity_type != p.entity_type:
                continue
            if mode == "strict":
                if g.start == p.start and g.end == p.end:
                    candidates.append((0, gi, pi))
            else:  # overlap
                overlap = min(g.end, p.end) - max(g.start, p.start)
                if overlap > 0:
                    candidates.append((-overlap, gi, pi))
    candidates.sort()
    matched_gold: set[int] = set()
    matched_pred: set[int] = set()
    tp = 0
    for _, gi, pi in candidates:
        if gi in matched_gold or pi in matched_pred:
            continue
        matched_gold.add(gi)
        matched_pred.add(pi)
        tp += 1
    missed = [g for i, g in enumerate(gold) if i not in matched_gold]
    false_pos = [p for i, p in enumerate(pred) if i not in matched_pred]
    return tp, missed, false_pos


def evaluate_detection(
    text: str,
    gold: Iterable[Any],
    predictions: Iterable[Any],
) -> dict[str, Any]:
    """Evaluate predicted spans against text-based gold annotations.

    Returns a JSON-serialisable report with strict/overlap P-R-F1 overall and
    per type, the security ``leak_rate``, human ``review_rate``, and the
    concrete missed/false-positive spans for error analysis.
    """
    gold_spans = expand_gold_spans(text, gold)
    pred_spans = coerce_predictions(predictions)

    report: dict[str, Any] = {
        "n_gold": len(gold_spans),
        "n_pred": len(pred_spans),
    }
    for mode in ("strict", "overlap"):
        tp, missed, false_pos = _match(gold_spans, pred_spans, mode=mode)
        report[mode] = _prf(tp, len(false_pos), len(missed))
        if mode == "strict":
            report["missed"] = [
                {"type": s.entity_type, "text": s.text, "start": s.start} for s in missed
            ]
            report["false_positives"] = [
                {"type": s.entity_type, "text": s.text, "start": s.start} for s in false_pos
            ]
            # Per-type strict metrics (includes types present only in gold).
            by_type: dict[str, Any] = {}
            for entity in sorted({s.entity_type for s in gold_spans} | {s.entity_type for s in pred_spans}):
                g_t = [s for s in gold_spans if s.entity_type == entity]
                p_t = [s for s in pred_spans if s.entity_type == entity]
                tp_t, missed_t, fp_t = _match(g_t, p_t, mode="strict")
                by_type[entity] = _prf(tp_t, len(fp_t), len(missed_t))
            report["by_type"] = by_type

    # Leak rate: gold sensitive spans not fully contained in any REDACT pred.
    redact_preds = [p for p in pred_spans if p.decision == "REDACT"]
    sensitive_gold = [g for g in gold_spans if g.entity_type in SENSITIVE_TYPES]
    leaked = [
        g
        for g in sensitive_gold
        if not any(p.start <= g.start and p.end >= g.end for p in redact_preds)
    ]
    report["leak_rate"] = round(len(leaked) / len(sensitive_gold), 4) if sensitive_gold else 0.0
    report["n_sensitive_gold"] = len(sensitive_gold)
    report["leaked"] = [
        {"type": s.entity_type, "text": s.text, "start": s.start} for s in leaked
    ]

    report["review_rate"] = (
        round(sum(1 for p in pred_spans if p.decision == "REVIEW") / len(pred_spans), 4)
        if pred_spans
        else 0.0
    )
    report["by_decision"] = {
        d: sum(1 for p in pred_spans if p.decision == d)
        for d in ("REDACT", "REVIEW", "KEEP")
    }
    return report


def merge_reports(reports: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate multiple per-document reports into corpus-level metrics."""
    def _sum(mode: str, key: str) -> int:
        return sum(int(r.get(mode, {}).get(key, 0)) for r in reports)

    merged: dict[str, Any] = {
        "n_documents": len(reports),
        "n_gold": sum(int(r.get("n_gold", 0)) for r in reports),
        "n_pred": sum(int(r.get("n_pred", 0)) for r in reports),
        "n_sensitive_gold": sum(int(r.get("n_sensitive_gold", 0)) for r in reports),
    }
    for mode in ("strict", "overlap"):
        merged[mode] = _prf(_sum(mode, "tp"), _sum(mode, "fp"), _sum(mode, "fn"))

    by_type: dict[str, Any] = {}
    types: set[str] = set()
    for r in reports:
        types.update(r.get("by_type", {}).keys())
    for entity in sorted(types):
        tp = sum(int(r.get("by_type", {}).get(entity, {}).get("tp", 0)) for r in reports)
        fp = sum(int(r.get("by_type", {}).get(entity, {}).get("fp", 0)) for r in reports)
        fn = sum(int(r.get("by_type", {}).get(entity, {}).get("fn", 0)) for r in reports)
        by_type[entity] = _prf(tp, fp, fn)
    merged["by_type"] = by_type

    sensitive = merged["n_sensitive_gold"]
    leaked_n = sum(len(r.get("leaked", [])) for r in reports)
    merged["leak_rate"] = round(leaked_n / sensitive, 4) if sensitive else 0.0
    merged["n_leaked"] = leaked_n
    return merged
