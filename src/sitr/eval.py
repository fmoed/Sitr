"""Unified evaluation harness — the single home of `sitr eval`.

Two suites live here (folded together so there is exactly one eval system):

``synthetic``
    Annotated synthetic contracts (``eval/synthetic_contracts.json``):
    exact + IoU-overlap metrics per entity type and any-overlap
    high-risk recall (the CI gate: ``sitr eval --min-high-risk-recall``).
``golden`` + ``ocr``
    Frozen golden sets (``benchmarks/golden/v1|dev|test``) scored with
    exact/partial P/R/F1 per type and per sensitivity tier, plus OCR
    CER/WER on input/reference pairs and baseline report diffs.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from sitr.config import SitrSettings
from sitr.detectors.base import Detector, RawSpan
from sitr.detectors.fusion import fuse_spans
from sitr.pipeline import SitrPipeline
from sitr.schemas import Decision, EntityType, normalize_entity_type

DEFAULT_DATASET_PATH = Path("eval/synthetic_contracts.json")

HIGH_RISK_ENTITY_TYPES: frozenset[EntityType] = frozenset(
    {
        EntityType.IBAN,
        EntityType.ID_NUMBER,
        EntityType.PHONE,
        EntityType.AMOUNT,
        EntityType.VERBAL_AMOUNT,
        EntityType.BANK_ACCOUNT,
        EntityType.COMMERCIAL_REG,
        EntityType.EMAIL,
    }
)


@dataclass(frozen=True)
class GoldSpan:
    """A resolved ground-truth entity span inside a contract."""

    start: int
    end: int
    text: str
    entity_type: EntityType


@dataclass(frozen=True)
class EntityMetrics:
    """Exact-match and overlap-match metrics for a single entity type."""

    entity_type: str
    support: int
    exact_tp: int
    exact_fp: int
    exact_fn: int
    exact_precision: float
    exact_recall: float
    exact_f1: float
    overlap_tp: int
    overlap_recall: float
    missed_any_overlap: int


@dataclass(frozen=True)
class EvalReport:
    """Aggregate evaluation report across a synthetic contract dataset."""

    dataset_path: str
    contract_count: int
    gold_total: int
    pred_total: int
    exact_precision: float
    exact_recall: float
    exact_f1: float
    overlap_recall: float
    high_risk_support: int
    high_risk_detected: int
    high_risk_recall: float
    high_risk_leak_rate: float
    per_entity: list[EntityMetrics] = field(default_factory=list)
    missed_high_risk: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _safe_div(num: float, den: float) -> float:
    return round(num / den, 4) if den > 0 else 0.0


def _char_iou(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    inter = max(0, min(a_end, b_end) - max(a_start, b_start))
    if inter == 0:
        return 0.0
    union = max(a_end, b_end) - min(a_start, b_start)
    return inter / union if union > 0 else 0.0


def _find_occurrence(text: str, needle: str, occurrence: int = 1) -> int:
    if occurrence < 1:
        raise ValueError(f"occurrence must be >= 1, got {occurrence}")
    start_from = 0
    found = -1
    for _ in range(occurrence):
        found = text.find(needle, start_from)
        if found == -1:
            return -1
        start_from = found + 1
    return found


def load_eval_dataset(path: Path) -> list[tuple[str, str, list[GoldSpan]]]:
    """Load and validate an annotated JSON evaluation dataset."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    contracts = raw.get("contracts")
    if not isinstance(contracts, list) or not contracts:
        raise ValueError(f"Dataset '{path}' must contain a non-empty 'contracts' list.")

    loaded: list[tuple[str, str, list[GoldSpan]]] = []
    for entry in contracts:
        cid = str(entry["id"])
        text = str(entry["text"])
        gold_spans: list[GoldSpan] = []
        for item in entry.get("entities", []):
            needle = str(item["text"])
            occ = int(item.get("occurrence", 1))
            etype = normalize_entity_type(str(item["entity_type"]), strict=True)
            idx = _find_occurrence(text, needle, occurrence=occ)
            if idx == -1:
                raise ValueError(
                    f"Contract '{cid}': gold entity '{needle}' (occurrence={occ}) not found in text."
                )
            gold_spans.append(
                GoldSpan(start=idx, end=idx + len(needle), text=needle, entity_type=etype)
            )
        loaded.append((cid, text, gold_spans))
    return loaded


def evaluate_dataset(
    dataset_path: Path,
    *,
    settings: SitrSettings | None = None,
    iou_threshold: float = 0.5,
) -> EvalReport:
    """Run SitrPipeline over ``dataset_path`` and compute strict + overlap metrics."""
    import tempfile

    contracts = load_eval_dataset(dataset_path)
    with tempfile.TemporaryDirectory(prefix="sitr_eval_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        base_cfg = settings or SitrSettings(review_log_enabled=False)
        cfg = base_cfg.model_copy(
            update={
                "review_log_enabled": False,
                "policies_path": tmp_path / "policies.json",
                "custom_rules_path": tmp_path / "custom_rules.json",
            }
        )
        pipeline = SitrPipeline(cfg)

        stats: dict[EntityType, dict[str, int]] = {}
        gold_total = 0
        pred_total = 0
        exact_tp_total = 0
        exact_fp_total = 0
        exact_fn_total = 0
        overlap_tp_total = 0
        hr_support = 0
        hr_detected = 0
        missed_high_risk: list[dict[str, str]] = []

        def bucket(etype: EntityType) -> dict[str, int]:
            if etype not in stats:
                stats[etype] = {
                    "support": 0,
                    "exact_tp": 0,
                    "exact_fp": 0,
                    "exact_fn": 0,
                    "overlap_tp": 0,
                    "missed_any": 0,
                }
            return stats[etype]

        for cid, text, gold_spans in contracts:
            doc = pipeline.ingest_markdown(text, filename=f"{cid}.md")
            preds = [
                sp
                for sp in doc.spans
                if sp.effective_decision() in {Decision.REDACT, Decision.REVIEW}
            ]
            gold_total += len(gold_spans)
            pred_total += len(preds)

            matched_pred_exact: set[int] = set()
            for g in gold_spans:
                b = bucket(g.entity_type)
                b["support"] += 1

                # Strict exact match (bounds + entity_type)
                exact_idx = next(
                    (
                        i
                        for i, p in enumerate(preds)
                        if i not in matched_pred_exact
                        and p.start == g.start
                        and p.end == g.end
                        and p.effective_entity_type() == g.entity_type
                    ),
                    None,
                )
                if exact_idx is not None:
                    matched_pred_exact.add(exact_idx)
                    b["exact_tp"] += 1
                    exact_tp_total += 1
                else:
                    b["exact_fn"] += 1
                    exact_fn_total += 1

                # Overlap match (any REDACT/REVIEW span with IoU >= threshold)
                has_overlap_iou = any(
                    _char_iou(g.start, g.end, p.start, p.end) >= iou_threshold for p in preds
                )
                if has_overlap_iou:
                    b["overlap_tp"] += 1
                    overlap_tp_total += 1

                # Any overlap at all (leak check for high-risk entities)
                has_any_overlap = any(p.start < g.end and p.end > g.start for p in preds)
                if not has_any_overlap:
                    b["missed_any"] += 1

                if g.entity_type in HIGH_RISK_ENTITY_TYPES:
                    hr_support += 1
                    if has_any_overlap:
                        hr_detected += 1
                    else:
                        missed_high_risk.append(
                            {
                                "contract_id": cid,
                                "entity_type": g.entity_type.value,
                                "text": g.text,
                            }
                        )

            for i, p in enumerate(preds):
                if i not in matched_pred_exact:
                    bucket(p.effective_entity_type())["exact_fp"] += 1
                    exact_fp_total += 1

    per_entity: list[EntityMetrics] = []
    for etype in sorted(stats.keys(), key=lambda e: e.value):
        b = stats[etype]
        prec = _safe_div(b["exact_tp"], b["exact_tp"] + b["exact_fp"])
        rec = _safe_div(b["exact_tp"], b["exact_tp"] + b["exact_fn"])
        f1 = _safe_div(2 * prec * rec, prec + rec)
        ov_rec = _safe_div(b["overlap_tp"], b["support"])
        per_entity.append(
            EntityMetrics(
                entity_type=etype.value,
                support=b["support"],
                exact_tp=b["exact_tp"],
                exact_fp=b["exact_fp"],
                exact_fn=b["exact_fn"],
                exact_precision=prec,
                exact_recall=rec,
                exact_f1=f1,
                overlap_tp=b["overlap_tp"],
                overlap_recall=ov_rec,
                missed_any_overlap=b["missed_any"],
            )
        )

    overall_p = _safe_div(exact_tp_total, exact_tp_total + exact_fp_total)
    overall_r = _safe_div(exact_tp_total, exact_tp_total + exact_fn_total)
    overall_f1 = _safe_div(2 * overall_p * overall_r, overall_p + overall_r)
    overall_ov_r = _safe_div(overlap_tp_total, gold_total)
    hr_recall = _safe_div(hr_detected, hr_support)
    hr_leak_rate = round(1.0 - hr_recall, 4) if hr_support > 0 else 0.0

    return EvalReport(
        dataset_path=str(dataset_path),
        contract_count=len(contracts),
        gold_total=gold_total,
        pred_total=pred_total,
        exact_precision=overall_p,
        exact_recall=overall_r,
        exact_f1=overall_f1,
        overlap_recall=overall_ov_r,
        high_risk_support=hr_support,
        high_risk_detected=hr_detected,
        high_risk_recall=hr_recall,
        high_risk_leak_rate=hr_leak_rate,
        per_entity=per_entity,
        missed_high_risk=missed_high_risk,
    )

# ---------------------------------------------------------------------------
# Golden-set harness (benchmarks/golden/*) + OCR CER/WER suite
# (folded in from the former sitr/evaluation.py — single eval system)
# ---------------------------------------------------------------------------


# Default sensitivity tier per Sitr entity type, used when a golden case does
# not annotate ``sensitivity`` explicitly. HIGH = a single missed span is a
# data-leak incident; MEDIUM = commercially/contextually sensitive.
DEFAULT_SENSITIVITY: dict[str, str] = {
    "IBAN": "high",
    "BANK_ACCOUNT": "high",
    "ID_NUMBER": "high",
    "SECRET": "high",
    "EMAIL": "high",
    "PHONE": "high",
    "PERSON": "high",
    "ADDRESS": "high",
    "AMOUNT": "high",
    "VERBAL_AMOUNT": "high",
    "COMMERCIAL_REG": "high",
    "CONTRACT_ID": "medium",
    "PARTY_NAME": "medium",
    "DATE": "medium",
    "PERCENTAGE": "medium",
    "CUSTOM": "medium",
    "OTHER": "medium",
}


# ---------------------------------------------------------------------------
# Golden dataset loading
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GoldEntity:
    start: int
    end: int
    entity_type: str
    sensitivity: str = "medium"
    form: str = "clear"  # clear | partial | obfuscated
    text: str = ""

    def key(self) -> tuple[int, int, str]:
        return (self.start, self.end, self.entity_type.upper())


@dataclass
class GoldenCase:
    case_id: str
    text: str
    entities: list[GoldEntity] = field(default_factory=list)
    language: str = "en"
    tags: list[str] = field(default_factory=list)
    source: str = ""


def load_golden_cases(dataset_dir: Path | str) -> list[GoldenCase]:
    """Load every ``*.json`` golden case in ``dataset_dir`` (sorted).

    Each case file is ``{"case_id", "language", "tags", "text", "entities":
    [{"start","end","entity_type","sensitivity","form"}]}``. Offsets are
    validated against the embedded text so a stale annotation fails loudly
    instead of silently corrupting metrics.
    """
    root = Path(dataset_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"Golden dataset directory not found: {root}")
    cases: list[GoldenCase] = []
    for path in sorted(root.glob("*.json")):
        if path.name.startswith("_"):
            continue  # reserved for manifest/metadata files
        data = json.loads(path.read_text(encoding="utf-8"))
        text = str(data["text"])
        entities: list[GoldEntity] = []
        for raw in data.get("entities", []):
            start, end = int(raw["start"]), int(raw["end"])
            if not (0 <= start < end <= len(text)):
                raise ValueError(f"{path.name}: invalid span [{start}:{end}] for len={len(text)}")
            etype = str(raw["entity_type"]).upper()
            entities.append(
                GoldEntity(
                    start=start,
                    end=end,
                    entity_type=etype,
                    sensitivity=str(raw.get("sensitivity") or DEFAULT_SENSITIVITY.get(etype, "medium")),
                    form=str(raw.get("form", "clear")),
                    text=text[start:end],
                )
            )
        cases.append(
            GoldenCase(
                case_id=str(data.get("case_id") or path.stem),
                text=text,
                entities=sorted(entities, key=lambda e: (e.start, e.end)),
                language=str(data.get("language", "en")),
                tags=list(data.get("tags", [])),
                source=path.name,
            )
        )
    if not cases:
        raise ValueError(f"No golden cases (*.json) found in {root}")
    return cases


# ---------------------------------------------------------------------------
# OCR text metrics (CER / WER)
# ---------------------------------------------------------------------------


def levenshtein(a: Sequence[Any], b: Sequence[Any]) -> int:
    """Classic edit distance (tokens = chars for CER, words for WER)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i, *([0] * len(b))]
        for j, cb in enumerate(b, start=1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return prev[-1]


def cer(prediction: str, reference: str) -> float:
    """Character Error Rate: edit distance / reference length (0 = perfect)."""
    if not reference:
        return 0.0 if not prediction else 1.0
    return levenshtein(prediction, reference) / len(reference)


def wer(prediction: str, reference: str) -> float:
    """Word Error Rate on whitespace tokens (0 = perfect)."""
    ref_words = reference.split()
    if not ref_words:
        return 0.0 if not prediction.split() else 1.0
    return levenshtein(prediction.split(), ref_words) / len(ref_words)


def ocr_text_metrics(prediction: str, reference: str) -> dict[str, float]:
    return {"cer": round(cer(prediction, reference), 4), "wer": round(wer(prediction, reference), 4)}


# ---------------------------------------------------------------------------
# Span detection metrics
# ---------------------------------------------------------------------------


def _prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def _overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    return max(0, min(a_end, b_end) - max(a_start, b_start))


def _match_spans(
    gold: list[GoldEntity], pred: list[RawSpan]
) -> tuple[list[tuple[GoldEntity, RawSpan]], list[GoldEntity], list[RawSpan]]:
    """Greedy exact-then-partial matching (same type required).

    Exact matches (identical offsets+type) are consumed first; remaining
    gold/pred pairs with IoU>=0.5 and the same type count as partial hits.
    """
    remaining_pred: list[RawSpan] = list(pred)
    exact: list[tuple[GoldEntity, RawSpan]] = []
    unmatched_gold: list[GoldEntity] = []
    for g in gold:
        hit = next(
            (p for p in remaining_pred if (p.start, p.end, p.entity_type.value) == g.key()),
            None,
        )
        if hit is not None:
            exact.append((g, hit))
            remaining_pred.remove(hit)
        else:
            unmatched_gold.append(g)

    partial: list[tuple[GoldEntity, RawSpan]] = []
    still_unmatched: list[GoldEntity] = []
    for g in unmatched_gold:
        candidates = [
            p
            for p in remaining_pred
            if p.entity_type.value == g.entity_type
            and _overlap(g.start, g.end, p.start, p.end)
            / max(1, min(g.end - g.start, p.end - p.start))
            >= 0.5
        ]
        if candidates:
            best = max(candidates, key=lambda p: _overlap(g.start, g.end, p.start, p.end))
            partial.append((g, best))
            remaining_pred.remove(best)
        else:
            still_unmatched.append(g)
    return exact + partial, still_unmatched, remaining_pred


def score_case(
    gold: list[GoldEntity], pred: list[RawSpan]
) -> tuple[list[tuple[GoldEntity, RawSpan]], list[GoldEntity], list[RawSpan]]:
    return _match_spans(gold, pred)


def run_detection_eval(
    cases: Iterable[GoldenCase],
    detectors: Sequence[Detector],
    *,
    suite: str = "detection",
) -> dict[str, Any]:
    """Run detectors over golden cases and aggregate P/R/F1.

    Partial hits count toward the *partial* metrics only; the headline
    numbers are exact-match, because a redactor that finds ``John`` but not
    ``John Smith`` still leaks half a name.
    """
    all_gold: list[GoldEntity] = []
    all_exact_tp = all_partial_tp = fp = 0
    per_type: dict[str, dict[str, int]] = {}
    per_sensitivity_gold: dict[str, int] = {}
    per_sensitivity_exact: dict[str, int] = {}
    per_case: list[dict[str, Any]] = []
    total_seconds = 0.0

    for case in cases:
        t0 = time.perf_counter()
        raw: list[RawSpan] = []
        for detector in detectors:
            raw.extend(detector.detect(case.text))
        pred = fuse_spans(raw)  # mirror production pipeline fusion
        elapsed = time.perf_counter() - t0
        total_seconds += elapsed

        matched, missed, extra = _match_spans(case.entities, pred)
        exact_hits = [
            (g, p) for g, p in matched if (g.start, g.end, g.entity_type) == (p.start, p.end, p.entity_type.value)
        ]
        all_gold.extend(case.entities)
        all_exact_tp += len(exact_hits)
        all_partial_tp += len(matched)
        fp += len(extra)

        for g in case.entities:
            per_type.setdefault(g.entity_type, {"tp": 0, "fp": 0, "fn": 0})
            per_sensitivity_gold[g.sensitivity] = per_sensitivity_gold.get(g.sensitivity, 0) + 1
        for g, _p in exact_hits:
            per_type[g.entity_type]["tp"] += 1
            per_sensitivity_exact[g.sensitivity] = per_sensitivity_exact.get(g.sensitivity, 0) + 1
        for g in missed:
            per_type[g.entity_type]["fn"] += 1
        for p in extra:
            per_type.setdefault(p.entity_type.value, {"tp": 0, "fp": 0, "fn": 0})["fp"] += 1

        per_case.append(
            {
                "case_id": case.case_id,
                "language": case.language,
                "gold": len(case.entities),
                "pred": len(pred),
                "exact_tp": len(exact_hits),
                "partial_tp": len(matched),
                "fp": len(extra),
                "fn": len(missed),
                "seconds": round(elapsed, 4),
                "missed": [
                    {"type": g.entity_type, "sensitivity": g.sensitivity, "text": g.text}
                    for g in missed
                ],
                "false_positives": [
                    {"type": p.entity_type.value, "text": p.text, "source": p.source} for p in extra
                ],
            }
        )

    fn_exact = len(all_gold) - all_exact_tp
    fn_partial = len(all_gold) - all_partial_tp
    report: dict[str, Any] = {
        "suite": suite,
        "detectors": [d.name for d in detectors],
        "num_cases": len(per_case),
        "num_gold_entities": len(all_gold),
        "seconds_total": round(total_seconds, 3),
        "exact": _prf(all_exact_tp, fp, fn_exact),
        "partial": _prf(all_partial_tp, fp, fn_partial),
        "per_type": {k: _prf(v["tp"], v["fp"], v["fn"]) for k, v in sorted(per_type.items())},
        "recall_by_sensitivity_exact": {
            tier: round(per_sensitivity_exact.get(tier, 0) / count, 4) if count else None
            for tier, count in sorted(per_sensitivity_gold.items())
        },
        "cases": per_case,
    }
    return report


def run_ocr_eval(
    pairs: Sequence[tuple[str, str, str]], ocr_backend: Any
) -> dict[str, Any]:
    """Score an OCR backend on ``(case_id, input_path, reference_text)`` triples."""
    per_case: list[dict[str, Any]] = []
    total_seconds = 0.0
    for case_id, input_path, reference in pairs:
        t0 = time.perf_counter()
        try:
            prediction = ocr_backend.extract_markdown(Path(input_path))
            error = None
        except Exception as exc:  # keep scoring the remaining cases
            prediction, error = "", str(exc)
        elapsed = time.perf_counter() - t0
        total_seconds += elapsed
        metrics = ocr_text_metrics(prediction, reference)
        per_case.append(
            {
                "case_id": case_id,
                "input": input_path,
                "empty": not prediction.strip(),
                "error": error,
                "seconds": round(elapsed, 4),
                **metrics,
            }
        )
    n = max(1, len(per_case))
    return {
        "suite": "ocr",
        "ocr_backend": getattr(ocr_backend, "name", "unknown"),
        "ocr_model": getattr(ocr_backend, "model", None),
        "num_cases": len(per_case),
        "mean_cer": round(sum(c["cer"] for c in per_case) / n, 4),
        "mean_wer": round(sum(c["wer"] for c in per_case) / n, 4),
        "empty_rate": round(sum(1 for c in per_case if c["empty"]) / n, 4),
        "seconds_total": round(total_seconds, 3),
        "cases": per_case,
    }


def discover_ocr_pairs(ocr_dir: Path | str) -> list[tuple[str, str, str]]:
    """Find ``<name>.ref.md`` + ``<name>.input.<ext>`` pairs in a directory."""
    root = Path(ocr_dir)
    pairs: list[tuple[str, str, str]] = []
    for ref in sorted(root.glob("*.ref.md")):
        stem = ref.name[: -len(".ref.md")]
        inputs = sorted(root.glob(f"{stem}.input.*"))
        if not inputs:
            raise FileNotFoundError(f"OCR case '{stem}': reference without input file in {root}")
        pairs.append((stem, str(inputs[0]), ref.read_text(encoding="utf-8")))
    if not pairs:
        raise ValueError(f"No OCR pairs (*.ref.md / *.input.*) found in {root}")
    return pairs


def compare_reports(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Numeric diff of the headline metrics of two detection reports."""
    diff: dict[str, Any] = {}
    for section in ("exact", "partial"):
        base, cand = baseline.get(section, {}), candidate.get(section, {})
        diff[section] = {
            metric: round(float(cand.get(metric, 0)) - float(base.get(metric, 0)), 4)
            for metric in ("precision", "recall", "f1")
        }
    base_tier = baseline.get("recall_by_sensitivity_exact", {})
    cand_tier = candidate.get("recall_by_sensitivity_exact", {})
    diff["recall_by_sensitivity_exact"] = {
        tier: round((cand_tier.get(tier) or 0) - (base_tier.get(tier) or 0), 4)
        for tier in sorted(set(base_tier) | set(cand_tier))
    }
    diff["baseline_detectors"] = baseline.get("detectors")
    diff["candidate_detectors"] = candidate.get("detectors")
    return diff


def write_report(report: dict[str, Any], out_path: Path | str) -> Path:
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
