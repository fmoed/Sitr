"""Regenerate the frozen golden dataset under ``benchmarks/golden/v1/``.

Run from the repository root:

    python benchmarks/generate_golden.py

All values are 100% synthetic (reserved example/literal test numbers such as
+1 415-555-01XX, GB29 NWBK 6016 1331 9268 19, and company/person names invented
for fixtures). Entities are inserted through a segment builder that tracks
character offsets as the text is assembled, so annotations can never drift
from the text — regenerate instead of hand-editing the JSON files.

Dataset design (see docs/ASSESSMENT_AND_PLAN.ar.md §8):
- ``en`` cases cover structured identifiers, formatted US/UK phones,
  persons/organisations/addresses, English verbal amounts, and hard
  negatives (clause numbers, quantities, generic roles) that must NOT fire.
- ``ar`` / ``mixed`` cases guard the existing Arabic strengths (Tafqeet,
  Eastern numerals, party propagation) against regressions.
- Every entity carries a sensitivity tier; HIGH-tier recall is the
  release-blocking metric.
"""

from __future__ import annotations

import json
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent / "golden" / "v1"

HIGH = "high"
MED = "medium"


class Builder:
    def __init__(self) -> None:
        self.parts: list[str] = []
        self.entities: list[dict] = []
        self._len = 0

    def t(self, text: str) -> "Builder":
        self.parts.append(text)
        self._len += len(text)
        return self

    def e(self, text: str, entity_type: str, sensitivity: str = HIGH, form: str = "clear") -> "Builder":
        self.entities.append(
            {
                "start": self._len,
                "end": self._len + len(text),
                "entity_type": entity_type,
                "sensitivity": sensitivity,
                "form": form,
            }
        )
        return self.t(text)

    def build(self, case_id: str, language: str, tags: list[str]) -> dict:
        return {
            "case_id": case_id,
            "language": language,
            "tags": tags,
            "text": "".join(self.parts),
            "entities": self.entities,
        }


def en_msa() -> dict:
    b = Builder()
    b.t("MASTER SERVICES AGREEMENT\n\nBetween ").e("Acme Corporation", "PARTY_NAME", MED)
    b.t(", represented by ").e("John Smith", "PERSON")
    b.t(" (Chief Executive Officer), and ").e("Globex Inc.", "PARTY_NAME", MED)
    b.t(". Effective date: ").e("January 15, 2024", "DATE", MED)
    b.t(".\n\nNotice details — Email: ").e("john.smith@acme.example", "EMAIL")
    b.t("; Phone: ").e("+1 (415) 555-0132", "PHONE")
    b.t("; Office: ").e("123 Main Street, San Francisco, CA 94105", "ADDRESS")
    b.t(".\n\nEach party shall notify ")
    b.e("Sarah Jones", "PERSON")
    b.t(" at ").e("sarah.jones@globex.example", "EMAIL")
    b.t(" within 30 days. Contract reference: ").e("MSA-2024-087", "CONTRACT_ID", MED)
    b.t(".\n")
    return b.build("en_msa_parties", "en", ["parties", "contact", "us-format"])


def en_invoice() -> dict:
    b = Builder()
    b.t("Invoice INV-1042 issued to ").e("Emily Chen", "PERSON")
    b.t(" of ").e("Microsoft Corporation", "PARTY_NAME", MED)
    b.t(".\n\nLine items total ").e("$125,000.00", "AMOUNT")
    b.t(" plus ").e("£50,000", "AMOUNT")
    b.t(", payable in writing as ").e("one hundred twenty-five thousand US dollars", "VERBAL_AMOUNT")
    b.t(" only. Late penalty: ").e("2.5%", "PERCENTAGE", MED)
    b.t(" per month. VAT rate ").e("15%", "PERCENTAGE", MED)
    b.t(" applies. Dated ").e("15 March 2024", "DATE", MED)
    b.t(".\n")
    return b.build("en_invoice_amounts", "en", ["amounts", "verbal-en", "dates"])


def en_identifiers() -> dict:
    b = Builder()
    b.t("Employee record for ").e("James Wilson", "PERSON")
    b.t(".\n- US Passport: ").e("X1234567", "ID_NUMBER")
    b.t("\n- Social Security Number: ").e("123-45-6789", "ID_NUMBER")
    b.t("\n- Date of birth: ").e("March 15, 1980", "DATE", MED)
    b.t("\n- Payment card: ending ").e("4111 1111 1111 1111", "BANK_ACCOUNT")
    b.t("\n- IBAN: ").e("GB29 NWBK 6016 1331 9268 19", "IBAN", HIGH, "spaced")
    b.t("\n- Routing number: ").e("021000021", "BANK_ACCOUNT")
    b.t("\n- Work phone (UK): ").e("+44 20 7946 0958", "PHONE")
    b.t("\n")
    return b.build("en_identifiers", "en", ["identifiers", "us-uk"])


def en_hard_negatives() -> dict:
    b = Builder()
    # Zero entities on purpose: clause numbers, quantities, generic roles and
    # calendar durations are the classic false-positive traps.
    b.t(
        "Article 5. The Contractor shall deliver 50 units within 30 days of signing.\n"
        "Section 3.2 of the specifications lists 12 months validity and a 5-year warranty.\n"
        "The Client, the Vendor and the First Party agree as set out in Chapter 2.\n"
        "Page 10 of 42. Figure 7 shows 3 categories over 90 days.\n"
    )
    return b.build("en_hard_negatives", "en", ["negatives", "false-positive-guard"])


def en_obfuscated_forms() -> dict:
    b = Builder()
    b.t("Supplier: ").e("Northwind Traders Ltd", "PARTY_NAME", MED)
    b.t(", London. Contact ")
    b.e("MR. DAVID BROWN", "PERSON", HIGH, "upper")
    b.t(" on ").e("020 7946 0958", "PHONE", HIGH, "partial")
    b.t(" (no country code). Total agreed: ")
    b.e("EUR 1.5 million", "AMOUNT", HIGH, "partial")
    b.t(" — written out as ").e("one million five hundred thousand euros", "VERBAL_AMOUNT")
    b.t(". Postcode: ").e("SW1A 1AA", "ADDRESS")
    b.t(".\n")
    return b.build("en_obfuscated_forms", "en", ["forms", "uk", "verbal-en"])


def ar_contract() -> dict:
    b = Builder()
    b.t("اتفاقية بين ").e("شركة النخبة للتقنية المتقدمة", "PARTY_NAME", MED)
    b.t(" و").e("مؤسسة الأفق التجارية", "PARTY_NAME", MED)
    b.t(".\n- الهاتف: ").e("+966501234567", "PHONE")
    b.t("\n- البريد: ").e("contracts@nokhba-tech.example", "EMAIL")
    b.t("\n- السجل التجاري: ").e("1010456789", "COMMERCIAL_REG")
    b.t("\n- رقم الحساب: ").e("123456789012", "BANK_ACCOUNT")
    b.t("\n- الآيبان: ").e("SA4420000001234567891234", "IBAN")
    b.t("\n- القيمة: ").e("185,500 ريال سعودي", "AMOUNT")
    b.t(" (").e("مائة وخمسة وثمانون ألف وخمسمائة ريال سعودي فقط لا غير", "VERBAL_AMOUNT")
    b.t(")\n- دفعة: ").e("٤٥٬٠٠٠ ريال يمني", "AMOUNT")
    b.t("\n- نسبة الضريبة ").e("15%", "PERCENTAGE", MED)
    b.t(" والتاريخ ").e("22 ديسمبر 2026", "DATE", MED)
    b.t(".\n")
    return b.build("ar_contract_core", "ar", ["tafqeet", "eastern-numerals", "gcc"])


def ar_hard_negatives() -> dict:
    b = Builder()
    b.t(
        "المادة 5: يلتزم الطرفان بتسليم 50 جهازًا خلال 30 يومًا.\n"
        "تسري الاتفاقية لمدة 12 شهرًا وفقًا للبند 3.2 من الملحق الثاني.\n"
        "الجهة الحكومية هي الجهة المتعاقدة في هذا العقد.\n"
    )
    return b.build("ar_hard_negatives", "ar", ["negatives", "false-positive-guard"])


def mixed_bilingual() -> dict:
    b = Builder()
    b.t("تعاقدت ").e("Acme Corporation", "PARTY_NAME", MED)
    b.t(" مع شركة النخبة بمبلغ ").e("25,000.00 دولار", "AMOUNT")
    b.t("، على أن يتواصل ").e("John Smith", "PERSON")
    b.t(" عبر ").e("john.smith@acme.example", "EMAIL")
    b.t(" أو ").e("+967771234567", "PHONE")
    b.t(" قبل ").e("2024-01-15", "DATE", MED)
    b.t(".\n")
    return b.build("mixed_bilingual", "mixed", ["code-switching", "rtl-ltr"])


CASE_BUILDERS = [
    en_msa,
    en_invoice,
    en_identifiers,
    en_hard_negatives,
    en_obfuscated_forms,
    ar_contract,
    ar_hard_negatives,
    mixed_bilingual,
]


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    total = 0
    for build in CASE_BUILDERS:
        case = build()
        # Self-check: offsets must slice exactly the annotated surface text.
        for ent in case["entities"]:
            assert ent["start"] < ent["end"] <= len(case["text"]), case["case_id"]
        path = OUT_DIR / f"{case['case_id']}.json"
        path.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        total += len(case["entities"])
        print(f"wrote {path.name}: {len(case['entities'])} entities")
    print(f"Golden v1: {len(CASE_BUILDERS)} cases, {total} entities -> {OUT_DIR}")


if __name__ == "__main__":
    main()
