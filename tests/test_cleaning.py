"""Tests for post-OCR Markdown cleaning utilities."""

from __future__ import annotations

from sitr.cleaning import clean_extracted_markdown


class TestCleanExtractedMarkdown:
    def test_strips_image_placeholders_by_default(self) -> None:
        raw = "مقدمة العقد\n\n<!-- image -->\n\n  <!-- IMAGE -->  \n\nالبند الأول"
        cleaned = clean_extracted_markdown(raw)
        assert "<!-- image -->" not in cleaned
        assert "<!-- IMAGE -->" not in cleaned
        assert "مقدمة العقد" in cleaned
        assert "البند الأول" in cleaned

        kept = clean_extracted_markdown(raw, strip_image_placeholders=False)
        assert "<!-- image -->" in kept

    def test_strips_repeated_header_footer_and_preserves_markdown_structure(self) -> None:
        raw = "\n".join(
            [
                "نموذج عقد موحد عام",
                "## المادة الأولى",
                "- بند فرعي",
                "---",
                "الطرف الأول:",
                "نص الفقرة الأولى.",
                "نموذج عقد موحد عام",
                "## المادة الأولى",
                "- بند فرعي",
                "---",
                "الطرف الأول:",
                "نص الفقرة الثانية.",
                "نموذج عقد موحد عام",
                "## المادة الأولى",
                "- بند فرعي",
                "---",
                "الطرف الأول:",
                "نص الفقرة الثالثة.",
            ]
        )
        cleaned = clean_extracted_markdown(raw)
        assert "نموذج عقد موحد عام" not in cleaned
        assert "## المادة الأولى" in cleaned
        assert "- بند فرعي" in cleaned
        assert "---" in cleaned
        assert "الطرف الأول:" in cleaned
        assert "نص الفقرة الأولى." in cleaned
        assert "نص الفقرة الثانية." in cleaned
        assert "نص الفقرة الثالثة." in cleaned

    def test_strips_generic_page_number_lines(self) -> None:
        raw = "\n".join(
            [
                "بداية المستند",
                "رقم الصفحة: 1 من 10",
                "صفحة 2 من 10",
                "3 من 10",
                "Page 4 of 10",
                "- 5 -",
                "نهاية المستند",
            ]
        )
        cleaned = clean_extracted_markdown(raw)
        assert "رقم الصفحة" not in cleaned
        assert "صفحة 2 من 10" not in cleaned
        assert "3 من 10" not in cleaned
        assert "Page 4 of 10" not in cleaned
        assert "- 5 -" not in cleaned
        assert "بداية المستند" in cleaned
        assert "نهاية المستند" in cleaned

    def test_strips_fake_footer_table_and_preserves_real_table(self) -> None:
        raw = "\n".join(
            [
                "| البند | القيمة |",
                "| --- | --- |",
                "| التصميم | 50,000 ريال |",
                "",
                "| ____ | رقم الصفحة 2 من 5 | ____ |",
                "| --- | --- | --- |",
                "",
                "نص بعد الجدول.",
            ]
        )
        cleaned = clean_extracted_markdown(raw)
        assert "رقم الصفحة 2 من 5" not in cleaned
        assert "____" not in cleaned
        assert "| البند | القيمة |" in cleaned
        assert "| التصميم | 50,000 ريال |" in cleaned
        assert "نص بعد الجدول." in cleaned

    def test_cleans_orphan_diacritics_and_in_word_tatweel(self) -> None:
        raw = "شـركـة\n\nً\n\n  َُِ  \n\nالتقنية\n\n\n\nhttps://example.com/aـb"
        cleaned = clean_extracted_markdown(raw)
        assert "شركة" in cleaned
        assert "التقنية" in cleaned
        assert "\nً\n" not in cleaned
        assert "َُِ" not in cleaned
        assert "\n\n\n" not in cleaned
        # Tatweel outside Arabic-to-Arabic pairs must be untouched.
        assert "https://example.com/aـb" in cleaned

    def test_hijri_yyyy_mm_dd_date_never_reversed(self) -> None:
        raw = (
            "المرسوم الملكي رقم (م/128) وتاريخ 1440/11/13هـ\n"
            "<!-- image -->\n"
            "ً\n"
            "رقم الصفحة 1 من 3\n"
        )
        cleaned = clean_extracted_markdown(raw)
        assert "1440/11/13هـ" in cleaned
        assert "13/11/1440" not in cleaned

    def test_strips_scanner_edge_noise_and_unescapes_amp(self) -> None:
        raw = "\n".join(
            [
                "## 4. SCOPE &amp; DELIVERABLES",
                "## —)(",
                "## .",
                "-)(",
                ".",
                "---",
                "| Item | Notes |",
                "| --- | --- |",
                "| Installation &amp; services | A &#124; B |",
                "```html",
                "<span>&amp;</span>",
                "```",
            ]
        )
        cleaned = clean_extracted_markdown(raw)
        assert "## 4. SCOPE & DELIVERABLES" in cleaned
        assert "## —)(" not in cleaned
        assert "## ." not in cleaned
        assert "\n-)(\n" not in cleaned
        assert "---" in cleaned
        assert "| Installation & services | A &#124; B |" in cleaned
        # Code block content must stay untouched.
        assert "<span>&amp;</span>" in cleaned

        raw_kept = clean_extracted_markdown(raw, strip_scanner_noise=False)
        assert "## —)(" in raw_kept
        assert "&amp;" in raw_kept

    def test_strips_standalone_watermark_banners_but_preserves_contract_clauses(
        self,
    ) -> None:
        raw = "\n".join(
            [
                "## 5. CONTRACT PRICE & PAYMENT",
                "SYNTHETIC AGREEMENT·5PAGES·NO LEGAL EFFECT/",
                "TEST FIXTURE - FICTIONAL DATA - NOT FOR SIGNATURE",
                "SPECIMEN-NOT VALID/",
                "8. Confidentiality: protect non-public data and report incidents within 24 hours.",
                "| 05 | Installation & services | 1 | 29,090.00 |",
            ]
        )
        cleaned = clean_extracted_markdown(raw)
        assert "SYNTHETIC AGREEMENT" not in cleaned
        assert "TEST FIXTURE" not in cleaned
        assert "SPECIMEN-NOT VALID" not in cleaned
        assert "8. Confidentiality:" in cleaned
        assert "Installation & services" in cleaned
        assert "29,090.00" in cleaned

        kept = clean_extracted_markdown(raw, strip_watermarks=False)
        assert "SYNTHETIC AGREEMENT" in kept
