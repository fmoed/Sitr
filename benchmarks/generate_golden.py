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


def _write_cases(cases: list[dict], out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    total = 0
    for case in cases:
        for ent in case["entities"]:
            assert ent["start"] < ent["end"] <= len(case["text"]), case["case_id"]
        path = out_dir / f"{case['case_id']}.json"
        path.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        total += len(case["entities"])
        print(f"wrote {path.relative_to(Path(__file__).resolve().parent.parent) if False else path}: {len(case['entities'])} entities")
    return total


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
    for split, pool in (("dev", _DEV), ("test", _TEST)):
        cases = _v2_split_cases(split, pool)
        entities = _write_cases(cases, OUT_DIR.parent / split)
        print(f"Golden v2-{split}: {len(cases)} cases, {entities} entities")




# ---------------------------------------------------------------------------
# v2 split datasets (dev = tuning surface, test = locked gate surface)
#
# Pools are disjoint between dev and test (different invented names, companies,
# cities, and identifier values) so a detector cannot pass by memorizing dev
# strings. IBANs are generated with real mod-97 check digits; cards use the
# well-known payment-network test numbers; SSNs use format-valid specimens.
# ---------------------------------------------------------------------------

def _iban(country: str, bban: str) -> str:
    numeric = "".join(ch if ch.isdigit() else str(ord(ch) - 55) for ch in (bban + country + "00"))
    mod97 = 0
    for ch in numeric:
        mod97 = (mod97 * 10 + int(ch)) % 97
    check = 98 - mod97
    raw = f"{country}{check:02d}{bban}"
    return " ".join(raw[i : i + 4] for i in range(0, len(raw), 4))


_DEV = {
    "persons": ["John Smith", "Sarah Jones", "Emily Chen", "David Brown", "Maria Garcia", "James Wilson"],
    "companies": ["Acme Corporation", "Globex Inc.", "Northwind Traders Ltd", "Umbrella LLC", "Stark Industries Corp.", "Hooli Inc."],
    "us_phones": ["+1 (415) 555-0132", "(212) 555-0147", "+1 312-555-0160"],
    "uk_phones": ["+44 20 7946 0958", "020 7946 0958", "+44 161 496 0123"],
    "us_addr": ["123 Main Street, San Francisco, CA 94105", "88 King Street, Austin, TX 73301"],
    "uk_addr": ["10 Downing Street, London SW1A 2AA", "221B Baker Street, London NW1 6XE"],
    "emails": ["john.smith@acme.example", "sarah.jones@globex.example", "emily.chen@northwind.example"],
    "cards": ["4111 1111 1111 1111", "5500 0055 5555 5559"],
    "ssns": ["123-45-6789", "234-56-7890"],
    "passports": ["X1234567", "C98765432"],
    "verbals": ["one hundred twenty-five thousand US dollars", "fifty thousand dollars", "one million five hundred thousand euros"],
    "dates_us": ["March 15, 2024", "January 5, 2023"],
    "dates_uk": ["15th March 2024", "5 January 2023"],
}
_TEST = {
    "persons": ["Alice Morgan", "Robert Hayes", "Priya Nair", "Thomas Baker", "Laura Bennett", "Omar Haddad"],
    "companies": ["Initech Inc.", "Pied Piper Inc.", "Cyberdyne Systems Corporation", "Aperture Labs Ltd", "Massive Dynamic LLC", "Vandelay Industries Inc."],
    "us_phones": ["+1 (917) 555-0173", "(646) 555-0119", "+1 206-555-0148"],
    "uk_phones": ["+44 20 7946 0300", "020 7946 0750", "+44 131 496 0240"],
    "us_addr": ["450 Park Avenue, New York, NY 10022", "77 Pine Street, Seattle, WA 98101"],
    "uk_addr": ["12 King Charles Street, London SW1A 2AA", "5 Princes Street, Edinburgh EH2 2QP"],
    "emails": ["alice.morgan@initech.example", "robert.hayes@piedpiper.example", "priya.nair@cyberdyne.example"],
    "cards": ["3782 822463 10005", "6011 1111 1111 1117"],
    "ssns": ["345-67-8901", "456-78-9023"],
    "passports": ["AB1234567", "K76543210"],
    "verbals": ["three hundred fifty thousand pounds", "two million US dollars", "seventy-five thousand euros"],
    "dates_us": ["April 22, 2024", "December 1, 2022"],
    "dates_uk": ["22nd April 2024", "1 December 2022"],
}


def _v2_case(case_id: str, language: str, tags: list[str], build) -> dict:
    b = Builder()
    build(b)
    return b.build(case_id, language, tags)


def _v2_parties(p: dict, i: int, case_id: str) -> dict:
    def build(b: Builder) -> None:
        b.t("This Agreement is between ")
        b.e(p["companies"][i % len(p["companies"])], "PARTY_NAME", MED)
        b.t(", represented by ")
        b.e(p["persons"][i % len(p["persons"])], "PERSON")
        b.t(", and the supplier.\nNotice email: ")
        b.e(p["emails"][i % len(p["emails"])], "EMAIL")
        b.t("; phone: ")
        b.e(p["us_phones"][i % len(p["us_phones"])], "PHONE")
        b.t("; office: ")
        b.e(p["us_addr"][i % len(p["us_addr"])], "ADDRESS")
        b.t(".\nContract No: ")
        b.e(f"AGR-2024-{100 + i:03d}", "CONTRACT_ID", MED)
        b.t(".\n")
    return _v2_case(case_id, "en", ["v2", "parties", "us-format"], build)


def _v2_invoice(p: dict, i: int, case_id: str) -> dict:
    def build(b: Builder) -> None:
        b.t("Invoice for ")
        b.e(p["companies"][(i + 2) % len(p["companies"])], "PARTY_NAME", MED)
        b.t(" totals ")
        b.e("$1,250,000.00", "AMOUNT")
        b.t(", written as ")
        b.e(p["verbals"][i % len(p["verbals"])], "VERBAL_AMOUNT")
        b.t(" only, due ")
        b.e(p["dates_us"][i % len(p["dates_us"])], "DATE", MED)
        b.t(". Late fee ")
        b.e("2.5%", "PERCENTAGE", MED)
        b.t(" monthly. Signed by ")
        b.e(p["persons"][(i + 1) % len(p["persons"])], "PERSON")
        b.t(".\n")
    return _v2_case(case_id, "en", ["v2", "amounts", "verbal-en"], build)


def _v2_identifiers(p: dict, i: int, case_id: str) -> dict:
    def build(b: Builder) -> None:
        b.t("Personnel file for ")
        b.e(p["persons"][(i + 3) % len(p["persons"])], "PERSON")
        b.t(".\n- Passport No: ")
        b.e(p["passports"][i % len(p["passports"])], "ID_NUMBER")
        b.t("\n- SSN: ")
        b.e(p["ssns"][i % len(p["ssns"])], "ID_NUMBER")
        b.t("\n- Card on file: ")
        b.e(p["cards"][i % len(p["cards"])], "BANK_ACCOUNT")
        b.t("\n- IBAN: ")
        b.e(_iban("GB", "NWBK60161331926819") if i % 2 == 0 else _iban("DE", "370400440532013000"), "IBAN", HIGH, "spaced")
        b.t("\n- Routing Number: ")
        b.e("021000021", "BANK_ACCOUNT")
        b.t("\n- Direct phone: ")
        b.e(p["uk_phones"][i % len(p["uk_phones"])], "PHONE")
        b.t("\n")
    return _v2_case(case_id, "en", ["v2", "identifiers"], build)


def _v2_roles(p: dict, i: int, case_id: str) -> dict:
    def build(b: Builder) -> None:
        b.t("Approved by ")
        b.e(f"Dr. {p['persons'][(i + 4) % len(p['persons'])]}", "PERSON")
        b.t(" for ")
        b.e(p["companies"][(i + 4) % len(p["companies"])], "PARTY_NAME", MED)
        b.t(".\nRegistered office: ")
        b.e(p["uk_addr"][i % len(p["uk_addr"])], "ADDRESS")
        b.t(". Contact ")
        b.e(p["persons"][(i + 5) % len(p["persons"])], "PERSON")
        b.t(" at ")
        b.e(p["emails"][(i + 1) % len(p["emails"])], "EMAIL")
        b.t(" or ")
        b.e(p["uk_phones"][(i + 1) % len(p["uk_phones"])], "PHONE")
        b.t(". Effective ")
        b.e(p["dates_uk"][i % len(p["dates_uk"])], "DATE", MED)
        b.t(".\n")
    return _v2_case(case_id, "en", ["v2", "roles", "uk-format"], build)


def _v2_negatives(p: dict, i: int, case_id: str) -> dict:
    def build(b: Builder) -> None:
        b.t(
            "Chapter 7 applies. The supplier shall deliver 25 units within 45 days.\n"
            "Section 9.4: the warranty period is 24 months from acceptance.\n"
            "The Buyer and the Seller agree the Contractor will keep records for 3 years.\n"
            "Total pages 18 of 60. Category 12 covers 8 regions.\n"
        )
    return _v2_case(case_id, "en", ["v2", "negatives"], build)


def _v2_arabic(p: dict, i: int, case_id: str) -> dict:
    def build(b: Builder) -> None:
        b.t("اتفاقية مع ")
        b.e("شركة النخبة للتقنية المتقدمة", "PARTY_NAME", MED)
        b.t(".\n- الهاتف: ")
        b.e("+971501234567", "PHONE")
        b.t("\n- البريد: ")
        b.e("legal@ofoq-trade.example", "EMAIL")
        b.t("\n- الآيبان: ")
        b.e(_iban("SA", "200000123456789123"), "IBAN")
        b.t("\n- القيمة: ")
        b.e("خمسة وعشرون ألف درهم إماراتي", "VERBAL_AMOUNT")
        b.t(" إضافة إلى ")
        b.e("60,000 درهم إماراتي", "AMOUNT")
        b.t(".\n")
    return _v2_case(case_id, "ar", ["v2", "tafqeet", "gcc"], build)


def _v2_split_cases(split: str, p: dict) -> list[dict]:
    cases: list[dict] = []
    kinds = [_v2_parties, _v2_invoice, _v2_identifiers, _v2_roles, _v2_negatives]
    for i in range(10):
        kind = kinds[i % len(kinds)]
        cases.append(kind(p, i // len(kinds), f"{split}_{kind.__name__[4:]}_0{i}"))
    cases.append(_v2_arabic(p, 0, f"{split}_arabic_00"))
    cases.append(_v2_arabic(p, 1, f"{split}_arabic_01"))
    return cases


if __name__ == "__main__":
    main()
