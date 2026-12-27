"""Evaluation harness for measuring Sitr entity detection on annotated synthetic datasets."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from sitr.config import SitrSettings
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
