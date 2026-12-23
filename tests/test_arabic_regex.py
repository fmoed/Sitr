"""Tests for Arabic & English contract regex detector."""

from __future__ import annotations

from sitr.detectors.arabic_regex import ArabicRegexDetector
from sitr.detectors.base import RawSpan, deduplicate_spans
from sitr.schemas import EntityType


def _detect(text: str) -> list[RawSpan]:
    return ArabicRegexDetector().detect(text)


def _by_type(spans: list[RawSpan], entity_type: EntityType) -> list[RawSpan]:
    return [s for s in spans if s.entity_type == entity_type]


class TestAmountsAndTafqeet:
    def test_western_digits_with_currency(self) -> None:
        text = "القيمة الأولى 25,000.00 USD والقيمة الثانية 185,500 ريال سعودي فقط."
        amounts = _by_type(_detect(text), EntityType.AMOUNT)
        texts = {s.text for s in amounts}
        assert "25,000.00 USD" in texts
        assert "185,500 ريال سعودي" in texts

    def test_eastern_arabic_digits_with_currency(self) -> None:
        text = "رسوم النقل المحلي تبلغ ٤٥٬٠٠٠ ريال يمني لا غير."
        amounts = _by_type(_detect(text), EntityType.AMOUNT)
        assert any("٤٥٬٠٠٠ ريال يمني" in s.text for s in amounts)

    def test_arabic_tafqeet_verbal_amounts(self) -> None:
        text = (
            "مبلغ (مائة وخمسة وثمانون ألف وخمسمائة ريال سعودي فقط لا غير) "
            "إضافة إلى مبلغ (خمسة وعشرون ألف دولار) نظير التركيب."
        )
        verbals = _by_type(_detect(text), EntityType.VERBAL_AMOUNT)
        texts = [s.text for s in verbals]
        assert any(
            "مائة وخمسة وثمانون ألف وخمسمائة ريال سعودي فقط لا غير" in t
            for t in texts
        )
        assert any("خمسة وعشرون ألف دولار" in t for t in texts)


class TestStructuredIdentifiersAndParties:
    def test_iban_and_bank_account(self) -> None:
        text = (
            "- رقم الحساب: 123456789012\n"
            "- رقم الآيبان (IBAN): SA4420000001234567891234\n"
        )
        spans = _detect(text)
        ibans = _by_type(spans, EntityType.IBAN)
        accounts = _by_type(spans, EntityType.BANK_ACCOUNT)
        assert [s.text for s in ibans] == ["SA4420000001234567891234"]
        assert [s.text for s in accounts] == ["123456789012"]

    def test_saudi_and_yemeni_phones_and_emails(self) -> None:
        text = (
            "هاتف السعودية: +966501234567 وهاتف اليمن: +967771234567 "
            "وجوال محلي 0512345678 أو 771234567. "
            "البريد الإلكتروني: contracts@nokhba-tech.example و legal@ofoq-trade.example"
        )
        spans = _detect(text)
        phones = {s.text for s in _by_type(spans, EntityType.PHONE)}
        emails = {s.text for s in _by_type(spans, EntityType.EMAIL)}
        assert "+966501234567" in phones
        assert "+967771234567" in phones
        assert "0512345678" in phones
        assert "771234567" in phones
        assert emails == {"contracts@nokhba-tech.example", "legal@ofoq-trade.example"}

    def test_commercial_reg_and_id_number(self) -> None:
        text = (
            "السجل التجاري: 1010456789\n"
            "رقم الهوية الوطنية: 1098765432\n"
            "CR No: 2050987654\n"
            "National ID: 1022334455\n"
        )
        spans = _detect(text)
        crs = {s.text for s in _by_type(spans, EntityType.COMMERCIAL_REG)}
        ids = {s.text for s in _by_type(spans, EntityType.ID_NUMBER)}
        assert crs == {"1010456789", "2050987654"}
        assert ids == {"1098765432", "1022334455"}

    def test_party_names(self) -> None:
        text = (
            "الطرف الأول: شركة النخبة للتقنية المتقدمة، المشار إليها بـ المورّد.\n"
            "الطرف الثاني: مؤسسة الأفق التجارية، المشار إليها بـ العميل.\n"
        )
        parties = {s.text for s in _by_type(_detect(text), EntityType.PARTY_NAME)}
        assert any("شركة النخبة للتقنية المتقدمة" in p for p in parties)
        assert any("مؤسسة الأفق التجارية" in p for p in parties)

    def test_percentages_and_dates_have_review_confidence(self) -> None:
        text = "دفعة بنسبة 40% بتاريخ 22 ديسمبر 2026 الموافق 15 رمضان 1447هـ و2026-12-22."
        spans = _detect(text)
        pcts = _by_type(spans, EntityType.PERCENTAGE)
        dates = _by_type(spans, EntityType.DATE)
        assert len(pcts) == 1
        assert pcts[0].text == "40%"
        assert 0.25 <= pcts[0].confidence < 0.85
        assert len(dates) == 3
        assert all(0.25 <= d.confidence < 0.85 for d in dates)


class TestFalsePositiveGuardsAndDedup:
    def test_non_sensitive_numbers_not_flagged_as_amount(self) -> None:
        text = (
            "## المادة 5: مدة العقد\n"
            "يلتزم الطرفان بتسليم 50 جهازًا خلال 30 يومًا.\n"
            "المادة (12): يسري العقد لمدة 12 شهرًا ميلاديًا.\n"
        )
        amounts = _by_type(_detect(text), EntityType.AMOUNT)
        verbals = _by_type(_detect(text), EntityType.VERBAL_AMOUNT)
        assert amounts == []
        assert verbals == []

    def test_overlapping_span_deduplication_prefers_higher_confidence_then_longer(self) -> None:
        text = "شركة النخبة للتقنية المتقدمة"
        low_short = RawSpan(
            start=0,
            end=11,
            text=text[:11],
            entity_type=EntityType.PARTY_NAME,
            source="rule_a",
            confidence=0.70,
        )
        high_longer = RawSpan(
            start=0,
            end=len(text),
            text=text,
            entity_type=EntityType.PARTY_NAME,
            source="rule_b",
            confidence=0.88,
        )
        equal_conf_shorter = RawSpan(
            start=0,
            end=15,
            text=text[:15],
            entity_type=EntityType.PARTY_NAME,
            source="rule_c",
            confidence=0.88,
        )
        result = deduplicate_spans([low_short, high_longer, equal_conf_shorter])
        assert len(result) == 1
        assert result[0].text == text
        assert result[0].confidence == 0.88
        assert result[0].source == "rule_b"
