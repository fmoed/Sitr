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


class TestEasternDigitsEnglishCompaniesAndAliases:
    def test_eastern_arabic_yemeni_and_gcc_phones_detected(self) -> None:
        text = (
            "جوال 1: ٧٧١٢٣٤٥٦٧\n"
            "جوال 2: +٩٦٧ ٧٣١-٢٣٤-٥٦٧\n"
            "جوال 3: ٠٥٥١٢٣٤٥٦٧\n"
            "Phone 4: +967 77 123 4567\n"
            "Phone 5: 00967-711234567\n"
        )
        phones = [s.text for s in _detect(text) if s.entity_type == EntityType.PHONE]
        assert "٧٧١٢٣٤٥٦٧" in phones
        assert "+٩٦٧ ٧٣١-٢٣٤-٥٦٧" in phones
        assert "٠٥٥١٢٣٤٥٦٧" in phones
        assert "+967 77 123 4567" in phones
        assert "00967-711234567" in phones

    def test_phone_guards_skip_cr_and_amounts(self) -> None:
        text = "السجل التجاري: 771234567\nقيمة التجهيز: 771234567 ريال يمني\n"
        spans = _detect(text)
        phones = [s for s in spans if s.entity_type == EntityType.PHONE]
        assert phones == []

    def test_english_company_names_detected_and_prose_skipped(self) -> None:
        text = (
            "Client: Falcon Trading LLC\n"
            "Vendor: Meridian Logistics Ltd.\n"
            "Partner: Atlas Systems Inc.\n"
            "Parent: Al-Noor Holdings Group\n"
            "Banker: Saba Commercial Bank\n"
            "Note: the company and any co. or inc. shall comply.\n"
        )
        parties = [s.text for s in _detect(text) if s.entity_type == EntityType.PARTY_NAME]
        assert "Falcon Trading LLC" in parties
        assert "Meridian Logistics Ltd." in parties
        assert "Atlas Systems Inc." in parties
        assert "Al-Noor Holdings Group" in parties
        assert "Saba Commercial Bank" in parties
        assert all(p.lower() not in {"the company", "co.", "inc."} for p in parties)

    def test_explicit_defined_alias_propagation(self) -> None:
        text = (
            'أبرم هذا العقد بين شركة النور للتجارة (ويشار إليها بـ "النور").\n'
            "تلتزم النور بتسليم المعدات في الموعد.\n"
            'Also with Falcon Trading LLC (hereinafter referred to as "Falcon").\n'
            "Falcon shall deliver monthly reports.\n"
        )
        spans = _detect(text)
        parties = [s for s in spans if s.entity_type == EntityType.PARTY_NAME]
        ar_alias_hits = [s for s in parties if s.text == "النور"]
        en_alias_hits = [s for s in parties if s.text == "Falcon"]
        assert len(ar_alias_hits) >= 1
        assert len(en_alias_hits) >= 1
        # Alias propagations should enter REVIEW (confidence < 0.85) unless explicitly higher.
        assert all(s.confidence < 0.85 for s in ar_alias_hits)
        assert all(s.confidence < 0.85 for s in en_alias_hits)

    def test_markdown_table_bank_account_and_cr_and_eastern_digits(self) -> None:
        text = (
            "| رقم الحساب | 998877665544 |\n"
            "| السجل التجاري | 2050987654 |\n"
            "رقم الحساب: ٧٧٢٠١٠٣٤٥٦٧٨\n"
            "السجل التجاري للطرف الأول: 1010456789\n"
        )
        spans = _detect(text)
        banks = [s.text for s in spans if s.entity_type == EntityType.BANK_ACCOUNT]
        crs = [s.text for s in spans if s.entity_type == EntityType.COMMERCIAL_REG]
        assert "998877665544" in banks
        assert "٧٧٢٠١٠٣٤٥٦٧٨" in banks
        assert "2050987654" in crs
        assert "1010456789" in crs


class TestOllamaReviewOnlyMode:
    def test_ollama_review_only_adds_review_without_overwriting_regex_redact(
        self, monkeypatch
    ) -> None:
        import json
        from unittest.mock import MagicMock

        from sitr.detectors.ollama_detector import OllamaDetector
        from sitr.pipeline import SecurityGateError, SitrPipeline

        text = "حضر أحمد صالح العمودي وتواصل عبر contracts@example.com."

        fake_resp = MagicMock()
        fake_resp.raise_for_status.return_value = None
        fake_resp.json.return_value = {
            "response": json.dumps(
                [
                    {"text": "أحمد صالح العمودي", "entity_type": "NAME", "confidence": 0.99},
                    {"text": "contracts@example.com", "entity_type": "EMAIL", "confidence": 0.99},
                ],
                ensure_ascii=False,
            )
        }
        monkeypatch.setattr("sitr.detectors.ollama_detector.httpx.post", lambda *a, **k: fake_resp)

        det = OllamaDetector(review_only=True)
        raw = det.detect(text)
        assert len(raw) == 2
        assert all(s.forced_decision == Decision.REVIEW for s in raw)
        assert all(s.confidence <= 0.74 for s in raw)
        person = next(s for s in raw if s.text == "أحمد صالح العمودي")
        assert person.entity_type == EntityType.PERSON

        # Verify pipeline fusion: regex EMAIL stays REDACT; Ollama PERSON enters REVIEW and blocks export.
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            tp = Path(td)
            cfg = SitrSettings(
                detector_backends=["arabic_regex", "ollama_llm"],
                ollama_review_only=True,
                review_log_enabled=False,
                policies_path=tp / "policies.json",
                custom_rules_path=tp / "custom_rules.json",
            )
            pipeline = SitrPipeline(cfg)
            doc = pipeline.ingest_markdown(text, filename="ollama_fusion.md")

            email_span = next(s for s in doc.spans if s.text == "contracts@example.com")
            person_span = next(s for s in doc.spans if s.text == "أحمد صالح العمودي")
            # Review-only Ollama may agree (provenance records both sources via
            # fusion) but must not overwrite the regex REDACT decision.
            assert "arabic_regex" in email_span.source.split("+")
            assert email_span.effective_decision() == Decision.REDACT
            assert person_span.source == "ollama_llm"
            assert person_span.effective_decision() == Decision.REVIEW

            import pytest

            with pytest.raises(SecurityGateError):
                pipeline.export_redacted(doc)
