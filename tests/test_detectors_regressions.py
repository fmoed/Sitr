"""Regression tests for ArabicRegexDetector false-positive fixes and HeuristicDecisionEngine."""

from __future__ import annotations

from sitr.config import SitrSettings
from sitr.decision.heuristic import HeuristicDecisionEngine
from sitr.detectors.arabic_regex import ArabicRegexDetector
from sitr.schemas import CandidateSpan, Decision, EntityType


def _detect(text: str):
    return ArabicRegexDetector().detect(text)


def _decide(text: str, settings: SitrSettings | None = None) -> list[CandidateSpan]:
    cfg = settings or SitrSettings()
    engine = HeuristicDecisionEngine(cfg)
    raw_spans = _detect(text)
    return engine.decide(text, raw_spans)


class TestPartyRegexRegressions:
    def test_al_bank_no_mid_word_match_and_no_swallowed_clause(self) -> None:
        text = "إلى البنك مباشرة ويزود المتعاقد بصورة منه"
        spans = _detect(text)
        parties = [s for s in spans if s.entity_type == EntityType.PARTY_NAME]
        assert parties == []
        # Ensure we never produce a broken "ال[PARTY]" splice if redacted.
        for sp in spans:
            assert "بنك" not in sp.text
            assert "ويزود" not in sp.text

    def test_generic_company_clause_does_not_swallow_following_words(self) -> None:
        text = "أو كان شركة وجرى حلها أو تصفيتها"
        parties = [s for s in _detect(text) if s.entity_type == EntityType.PARTY_NAME]
        assert all("وجرى" not in p.text for p in parties)
        assert all("حلها" not in p.text for p in parties)
        assert all("تصفيتها" not in p.text for p in parties)

    def test_template_placeholders_are_skipped(self) -> None:
        text = (
            "الطرف الأول: [الجهة الحكومية]\n"
            "الطرف الثاني: [المتعاقد]\n"
            "اسم الشركة: [اسم الشركة]\n"
        )
        parties = [s for s in _detect(text) if s.entity_type == EntityType.PARTY_NAME]
        assert parties == []


class TestStatutoryContextAndCustomKeepTerms:
    def test_statutory_reference_date_is_keep_and_not_reversed(self) -> None:
        text = "بموجب المرسوم الملكي رقم (م/128) وتاريخ 1440/11/13هـ بشأن نظام المنافسات."
        decided = _decide(text)
        dates = [s for s in decided if s.entity_type == EntityType.DATE]
        assert len(dates) == 1
        assert dates[0].text == "1440/11/13هـ"
        assert dates[0].decision == Decision.KEEP
        assert dates[0].confidence <= 0.25

    def test_statutory_threshold_is_review_not_auto_redact(self) -> None:
        text = "العقود التي تتجاوز قيمتها التقديرية مئة مليون ريال تخضع لموافقة خاصة."
        decided = _decide(text)
        money_spans = [
            s
            for s in decided
            if s.entity_type in {EntityType.AMOUNT, EntityType.VERBAL_AMOUNT}
        ]
        assert len(money_spans) >= 1
        assert all(s.decision == Decision.REVIEW for s in money_spans)
        assert all(s.decision != Decision.REDACT for s in money_spans)

    def test_custom_keep_terms_honored_by_heuristic_engine(self) -> None:
        settings = SitrSettings(custom_keep_terms=["شركة الأمل الوطنية"])
        text = "الطرف الأول: شركة الأمل الوطنية."
        decided = _decide(text, settings=settings)
        parties = [s for s in decided if s.entity_type == EntityType.PARTY_NAME]
        assert len(parties) == 1
        assert parties[0].decision == Decision.KEEP
