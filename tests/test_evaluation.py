"""Unit tests for the offline evaluation metrics (CER/WER, span P-R-F1, leak rate)."""

from __future__ import annotations

from sitr.evaluation import (
    character_error_rate,
    evaluate_detection,
    evaluate_ocr_text,
    expand_gold_spans,
    merge_reports,
    word_error_rate,
)
from sitr.schemas import CandidateSpan, Decision, EntityType


def test_cer_perfect_and_known_values() -> None:
    assert character_error_rate("hello world", "hello world") == 0.0
    # one substitution in 5 chars -> 0.2
    assert abs(character_error_rate("abcde", "abxde") - 0.2) < 1e-9
    # empty prediction against non-empty gold -> 1.0
    assert character_error_rate("abc", "") == 1.0
    assert character_error_rate("", "") == 0.0


def test_wer_known_values() -> None:
    assert word_error_rate("the cat sat", "the cat sat") == 0.0
    assert abs(word_error_rate("the cat sat", "the dog sat") - (1 / 3)) < 1e-9


def test_evaluate_ocr_text_report() -> None:
    report = evaluate_ocr_text("Contract total 100 dollars", "Contract total 100 dollars")
    assert report["cer"] == 0.0 and report["wer"] == 0.0
    assert report["gold_words"] == 4


def test_expand_gold_repeated_and_substring_cases() -> None:
    text = "Pay 125,000.00 dollars now, then 25,000.00 dollars later. Mail a@b.com, a@b.com."
    gold = expand_gold_spans(
        text,
        [
            {"text": "25,000.00 dollars", "type": "AMOUNT"},
            {"text": "125,000.00 dollars", "type": "AMOUNT"},
            {"text": "a@b.com", "type": "EMAIL"},
        ],
    )
    amounts = [g for g in gold if g.entity_type == "AMOUNT"]
    emails = [g for g in gold if g.entity_type == "EMAIL"]
    # The inner "25,000.00 dollars" inside "125,000.00 dollars" must not
    # double-count; the standalone second amount and both emails resolve.
    assert len(amounts) == 2
    assert len(emails) == 2
    assert all(text[g.start : g.end] == g.text for g in gold)


def _span(start: int, end: int, text: str, et: EntityType, dec: Decision) -> CandidateSpan:
    return CandidateSpan(
        id=f"s{start}",
        start=start,
        end=end,
        text=text,
        entity_type=et,
        source="test",
        confidence=0.9,
        decision=dec,
    )


def test_detection_strict_overlap_and_leak_rate() -> None:
    text = "Mail john@example.com or call 555-0132. Company Acme Ltd paid 500 dollars."
    gold = [
        {"text": "john@example.com", "type": "EMAIL"},
        {"text": "555-0132", "type": "PHONE"},
        {"text": "Acme Ltd", "type": "PARTY_NAME"},
        {"text": "500 dollars", "type": "AMOUNT"},
    ]
    preds = [
        _span(text.index("john@example.com"), text.index("john@example.com") + 16, "john@example.com", EntityType.EMAIL, Decision.REDACT),
        # Partial phone span: overlap TP, strict FP+FN, and a leak (not fully covered).
        _span(text.index("555-0132"), text.index("555-0132") + 4, "555-", EntityType.PHONE, Decision.REDACT),
        _span(text.index("Acme Ltd"), text.index("Acme Ltd") + 8, "Acme Ltd", EntityType.PARTY_NAME, Decision.REVIEW),
    ]
    report = evaluate_detection(text, gold, preds)
    assert report["n_gold"] == 4 and report["n_pred"] == 3
    # Strict matching is decision-agnostic: exact email + exact party name.
    assert report["strict"]["tp"] == 2
    assert report["overlap"]["tp"] == 3  # email, partial phone, party
    assert report["by_type"]["EMAIL"]["recall"] == 1.0
    assert report["by_type"]["AMOUNT"]["recall"] == 0.0
    # Sensitive gold = 4; covered REDACT-exactly: email only -> 3 leaked.
    assert report["n_sensitive_gold"] == 4
    assert report["leak_rate"] == 0.75
    assert {m["type"] for m in report["missed"]} == {"PHONE", "AMOUNT"}
    assert report["review_rate"] == round(1 / 3, 4)


def test_merge_reports_aggregates() -> None:
    text = "a@b.com"
    gold = [{"text": "a@b.com", "type": "EMAIL"}]
    good = _span(0, 7, "a@b.com", EntityType.EMAIL, Decision.REDACT)
    r1 = evaluate_detection(text, gold, [good])
    r2 = evaluate_detection(text, gold, [])
    merged = merge_reports([r1, r2])
    assert merged["n_documents"] == 2
    assert merged["strict"]["tp"] == 1 and merged["strict"]["fn"] == 1
    assert merged["by_type"]["EMAIL"]["recall"] == 0.5
    assert merged["leak_rate"] == 0.5
