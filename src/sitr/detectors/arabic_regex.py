"""High-recall Arabic & English contract regex detector (zero external ML deps)."""

from __future__ import annotations

import re

from sitr.detectors.base import Detector, RawSpan, deduplicate_spans
from sitr.schemas import EntityType

# Digits: Western 0-9 and Eastern-Arabic ٠-٩
_DIGIT = r"[0-9\u0660-\u0669]"
_NUM_SEP = r"[,.\u066B\u066C\s]"
_AMOUNT_NUM = rf"{_DIGIT}+(?:{_NUM_SEP}{_DIGIT}+)*"

# Currency tokens (ordered longest-first to avoid partial matches)
_CURRENCIES = (
    r"ريال\s+سعودي|ريال\s+يمني|ريال\s+قطري|ريال\s+عماني|ريال\s+عُماني|"
    r"درهم\s+إماراتي|درهم\s+اماراتي|دولار\s+أمريكي|دولار\s+امريكي|"
    r"دينار\s+كويتي|دينار\s+بحريني|دينار\s+أردني|جنيه\s+مصري|"
    r"ر\.س\.?|ر\.ي\.?|ر\.ق\.?|د\.إ\.?|د\.ك\.?|"
    r"ريالات|ريال|دولاراً|دولارا|دولارات|دولار|درهم|دراهم|دينار|دنانير|يورو|جنيه|"
    r"USD|SAR|YER|AED|QAR|KWD|BHD|OMR|EUR|GBP|\$|€|£"
)

# Arabic Tafqeet words (units, teens, tens, hundreds, thousands, millions, billions)
_AR_NUM_WORD = (
    r"(?:مائة|مئة|مئتا|مئتان|مئتين|مائتين|"
    r"ثلاثمائة|ثلاثمئة|أربعمائة|أربعمئة|اربعمائة|خمسمائة|خمسمئة|"
    r"ستمائة|ستمئة|سبعمائة|سبعمئة|ثمانمائة|ثمانمئة|تسعمائة|تسعمئة|"
    r"ألفا|ألفان|ألفين|ألف|الف|آلاف|الاف|"
    r"مليونا|مليونان|مليونين|مليون|ملايين|"
    r"مليارا|ملياران|مليار|"
    r"عشرون|عشرين|ثلاثون|ثلاثين|أربعون|أربعين|اربعون|اربعين|"
    r"خمسون|خمسين|ستون|ستين|سبعون|سبعين|ثمانون|ثمانين|تسعون|تسعين|"
    r"أحد|احد|إحدى|احدى|واحد|واحدة|اثنان|اثنين|اثنتان|اثنتين|"
    r"ثلاثة|ثلاث|أربعة|أربع|اربعة|اربع|خمسة|خمس|ستة|ست|سبعة|سبع|"
    r"ثمانية|ثماني|ثمان|تسعة|تسع|عشرة|عشر|نصف|ربع|ثلث)"
)

# Only match verbal currency words that unambiguously indicate money.
_VERBAL_CURRENCIES = (
    r"ريال\s+سعودي|ريال\s+يمني|ريال\s+قطري|ريال\s+عماني|"
    r"درهم\s+إماراتي|درهم\s+اماراتي|دولار\s+أمريكي|دولار\s+امريكي|"
    r"دينار\s+كويتي|دينار\s+بحريني|دينار\s+أردني|جنيه\s+مصري|"
    r"ريالات|ريال|دولاراً|دولارا|دولارات|دولار|درهم|دينار|يورو|جنيه"
)

# Arabic months for textual dates
_AR_MONTHS = (
    r"محرم|صفر|ربيع\s+الأول|ربيع\s+الاول|ربيع\s+الثاني|ربيع\s+الآخر|"
    r"جمادى\s+الأولى|جمادى\s+الاولى|جمادى\s+الآخرة|جمادى\s+الثانية|"
    r"رجب|شعبان|رمضان|شوال|ذو\s+القعدة|ذي\s+القعدة|ذو\s+الحجة|ذي\s+الحجة|"
    r"يناير|فبراير|مارس|أبريل|ابريل|مايو|يونيو|يوليو|أغسطس|اغسطس|"
    r"سبتمبر|أكتوبر|اكتوبر|نوفمبر|ديسمبر|"
    r"January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)

_AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_WHITESPACE_RE = re.compile(r"\s+")


def _normalize_ar(text: str) -> str:
    """Normalize Arabic spelling variants for allowlist comparisons."""
    s = _AR_DIACRITICS_RE.sub("", text)
    s = (
        s.replace("\u0623", "\u0627")  # أ -> ا
        .replace("\u0625", "\u0627")  # إ -> ا
        .replace("\u0622", "\u0627")  # آ -> ا
        .replace("\u0629", "\u0647")  # ة -> ه
        .replace("\u0649", "\u064a")  # ى -> ي
    )
    return _WHITESPACE_RE.sub(" ", s).strip().casefold()


# Generic / public-role contract phrases that are NOT private PII.
# General-purpose for Arabic & bilingual contracts (no org-specific entries).
_GENERIC_PARTY_ALLOWLIST: frozenset[str] = frozenset(
    _normalize_ar(item)
    for item in (
        # Arabic generic contract entities / roles
        "الجهة الحكومية",
        "جهة حكومية",
        "الجهة المتعاقدة",
        "جهة متعاقدة",
        "الجهة الإدارية",
        "الجهة المختصة",
        "الجهة المعنية",
        "الجهة الطالبة",
        "الجهة المستفيدة",
        "الجهة المانحة",
        "الجهة المنظمة",
        "الجهة الرقابية",
        "الجهة التنظيمية",
        "الجهة القضائية",
        "المتعاقد",
        "متعاقد",
        "المقاول",
        "مقاول",
        "المقاول من الباطن",
        "المورد",
        "مورد",
        "الاستشاري",
        "استشاري",
        "المستشار",
        "المزود",
        "مقدم الخدمة",
        "مزود الخدمة",
        "مقدم العرض",
        "المتنافس",
        "المتنافسين",
        "العميل",
        "عميل",
        "المستفيد",
        "صاحب العمل",
        "رب العمل",
        "المالك",
        "المشتري",
        "البائع",
        "المؤجر",
        "المستأجر",
        "الطرف الأول",
        "الطرف الثاني",
        "الطرف الثالث",
        "الطرفان",
        "الطرفين",
        "أحد الطرفين",
        "كل طرف",
        "الطرف المتعاقد",
        # Generic offices / banks / corporate legal forms
        "المكتب الرئيسي",
        "مكتب رئيسي",
        "مكتب إدارة المشروع",
        "مكتب إدارة المشاريع",
        "المكتب الفني",
        "المكتب الاستشاري",
        "المكتب الهندسي",
        "المكتب القانوني",
        "مكتب العقد",
        "مكتب التنسيق",
        "مكتب المتابعة",
        "البنك المركزي",
        "بنك مركزي",
        "المصرف المركزي",
        "مصرف مركزي",
        "البنك المعتمد",
        "بنك معتمد",
        "بنك محلي",
        "مصرف محلي",
        "أحد البنوك",
        "أحد المصارف",
        "شركة محلية",
        "شركة أجنبية",
        "شركة مساهمة",
        "شركة ذات مسؤولية محدودة",
        "شركة تضامنية",
        "مؤسسة فردية",
        "مؤسسة وطنية",
        "مؤسسة عامة",
        "مؤسسة خاصة",
        "مجموعة شركات",
        # Generic template label text (with or without brackets)
        "اسم الشركة",
        "اسم المؤسسة",
        "اسم المتعاقد",
        "اسم الجهة",
        "اسم العميل",
        "اسم المورد",
        "اسم الطرف الأول",
        "اسم الطرف الثاني",
        # English generic roles / placeholders
        "the government entity",
        "government entity",
        "contracting entity",
        "the contractor",
        "contractor",
        "subcontractor",
        "the client",
        "client",
        "the vendor",
        "vendor",
        "the supplier",
        "supplier",
        "the consultant",
        "consultant",
        "service provider",
        "first party",
        "second party",
        "third party",
        "party a",
        "party b",
        "company name",
        "contractor name",
        "client name",
        "vendor name",
        "head office",
        "main office",
        "project management office",
        "pmo",
        "central bank",
    )
)

_TEMPLATE_PLACEHOLDER_RE = re.compile(
    r"^(?:\[.*\]|<.*>|\{.*\}|[_\.\-…\s]+)$"
)

# Common Arabic clause verbs, prepositions, pronouns, and legal/procedural
# tokens that must terminate a `party_company_prefix` noun-phrase capture.
_PARTY_STOP_WORDS = (
    r"أن|إن|بأن|بأنها|لأن|على|في|إلى|الى|من|عن|مع|بين|عند|حتى|خلال|بعد|قبل|"
    r"دون|بدون|ضد|نحو|لدى|تحت|فوق|بموجب|بكافة|بجميع|وفقاً|وفقا|وفق|طبقاً|طبقا|"
    r"أمام|امام|حسب|بحسب|بشأن|حول|عبر|منها|منه|إليها|اليها|إليه|اليه|عليها|عليه|"
    r"فيها|فيه|معها|معه|عنها|عنه|لها|له|بها|به|"
    r"التي|الذي|اللذين|اللتين|الذين|والذي|والتي|أو|او|أم|ام|ثم|بل|لكن|لكنها|ولكن|"
    r"إلا|الا|إذا|اذا|كما|حيث|وكذلك|كذلك|وذلك|ذلك|تلك|هذا|هذه|هؤلاء|كل|أي|اي|"
    r"غير|سواء|فقط|لا|لم|لن|قد|وقد|فقد|وهو|وهي|وهم|هو|هي|هم|"
    r"مباشرة|إجراءات|اجراءات|مصدر|وجرى|جرى|بتخفيض|تخفيض|وسداد|سداد|"
    r"ويمثلها|يمثلها|ويمثله|يمثله|وعنوانها|وعنوانه|برقم|رقم|سجل|س\.ت|"
    r"تاريخ|بتاريخ|المشار|تلتزم|يلتزم|وتلتزم|ويلتزم|يقوم|تقوم|ويقوم|وتقوم|"
    r"يجب|يجوز|يحق|تحق|يتم|تتم|ويتم|وتتم|يكون|تكون|ويكون|وتكون|كان|كانت|"
    r"بدفع|بتوريد|بتسليم|بتنفيذ|بتقديم|بتحويل|بالالتزام|بإخطار|بإشعار|بإبلاغ|"
    r"بصورة|ويزود|تزود|يزود|أخرى|اخرى|آخر|ضمن|حال|حالة|بسبب|لغرض|بغرض|بهدف|"
    r"لصالح|لمصلحة|نهاية|بداية|طوال|طيلة|أثناء|اثناء|إزاء|ازاء|مقابل|نظير|نتيجة|"
    r"جراء|تعتبر|يعتبر|تعد|يعد|تم|تمت|تقدم|يقدم|ترسل|يرسل|تسلم|يسلم|تحصل|يحصل|"
    r"توافق|يوافق|ترفض|يرفض|تخطر|يخطر|تبلغ|يبلغ|تنهي|ينهي|يفسخ|تفسخ|يصدر|تصدر|"
    r"يعمل|تعمل|يتولى|تتولى|يتحمل|تتحمل|يضمن|تضمن|تستحق|يستحق|يخضع|تخضع|"
    r"يتعين|تتعين|يدفع|تدفع|يسدد|تسدد|يتقاضى|تتقاضى|يستوفي|تستوفي|تباشر|يباشر|"
    r"تحرر|يحرر|تبرم|يبرم|يوقع|توقع|تتوقف|يتوقف|تتخذ|يتخذ|تنفذ|ينفذ|تحال|يحال|"
    r"ترفع|يرفع|تنظر|ينظر|يتفق|تتفق|اتفق|اتفقت|المقيدة|المسجلة|الكائن|الكائنة|"
    r"الواقعة|الواقع|المرخصة|المرخص|المختص|المختصة|المذكور|المذكورة|الموضح|الموضحة|"
    r"المبينة|المبين|التالية|التالي|السابقة|السابق|الحالية|الحالي|القائمة|القائم|"
    r"بالموافقة|موافقة|بقرار|قرار|بأمر|أمر|لأحكام|أحكام|احكام|بنود|بند|مادة|المادة|"
    r"فقرة|الفقرة|ملحق|الملحق|جدول|الجدول|عقد|العقد|اتفاقية|الاتفاقية|"
    r"حلها|تصفيتها|إفلاسها|افلاسها|دمجها|انقضائها|تأسيسها"
)

_PARTY_WORD = (
    rf"(?!{_PARTY_STOP_WORDS}(?=[\s،؛\.\n\|\(\)\[\]\*]|$))"
    r"[^\s\|،؛\.\(\)\[\]\*]+"
)

# Statutory citation markers preceding a date -> KEEP (low confidence).
_STATUTORY_DATE_MARKERS = re.compile(
    r"(?:المرسوم\s+الملكي|مرسوم\s+ملكي|قرار\s+مجلس\s+الوزراء|القرار\s+الوزاري|"
    r"قرار\s+وزاري|الأمر\s+السامي|أمر\s+سامي|النظام\s+الصادر|اللائحة\s+التنفيذية|"
    r"Royal\s+Decree|Cabinet\s+Resolution|Ministerial\s+Resolution|Ministerial\s+Decision)",
    re.IGNORECASE,
)

# Statutory/regulatory monetary threshold markers preceding an amount -> REVIEW.
_THRESHOLD_AMOUNT_MARKERS = re.compile(
    r"(?:تتجاوز\s+قيمتها\s+التقديرية|قيمتها\s+التقديرية|تساوي\s+أو\s+تتجاوز|"
    r"تساوي\s+او\s+تتجاوز|تقل\s+عن|لا\s+تقل\s+عن|لا\s+تتجاوز|تتجاوز\s+مبلغ|"
    r"تزيد\s+عن|يزيد\s+عن|estimated\s+value\s+exceeds|equals\s+or\s+exceeds|"
    r"less\s+than|does\s+not\s+exceed)",
    re.IGNORECASE,
)

# Bare magnitude-only verbal amounts lacking a concrete leading number word/digit.
_BARE_MAGNITUDE_AMOUNT_RE = re.compile(
    rf"^(?:مليون|ملايين|مليار|ألف|الف|آلاف|الاف)(?:\s+(?:{_VERBAL_CURRENCIES}))(?:\s+(?:فقط\s+لا\s+غير|لا\s+غير))?$",
    re.UNICODE,
)


# Post-match guards preventing unformatted local phone digits from colliding with CR/invoice/amounts.
_PHONE_PRECEDING_NON_PHONE_RE = re.compile(
    r"(?:السجل\s+التجاري|سجل\s+تجاري|س\.ت\.?|رقم\s+الفاتورة|فاتورة\s+رقم|"
    r"رقم\s+الهوية|رقم\s+الإقامة|رقم\s+البطاقة|رقم\s+الحساب|"
    r"CR\s*(?:No\.?|Number|#)|Invoice\s*(?:No\.?|#)|Account\s*(?:No\.?|Number|#))"
    r"[\s:：\-–#\*\`\|]*$",
    re.IGNORECASE,
)
_PHONE_FOLLOWING_CURRENCY_RE = re.compile(rf"^\s*(?:{_CURRENCIES})\b", re.IGNORECASE)

# Explicit contract alias definitions (AR & EN) for safe short-form party tracking.
_EXPLICIT_ALIAS_AR_RE = re.compile(
    r"(?:ويشار|يشار|المشار)\s+(?:إليها|اليها|إليه|اليه)"
    r"(?:\s+(?:فيما\s+بعد|لاحقاً|لاحقا))?\s+بـ?\s*[\"\u201c\u201d«']([^\"\u201c\u201d»'\n]{3,40})[\"\u201c\u201d»']"
)
_EXPLICIT_ALIAS_EN_RE = re.compile(
    r"hereinafter\s+(?:referred\s+to\s+as|called)\s+[\"\u201c\u201d']([A-Za-z0-9][A-Za-z0-9\-\s&]{2,39})[\"\u201c\u201d']",
    re.IGNORECASE,
)

# English corporate legal-form abbreviations whose trailing dot is part of the entity name.
_EN_CORP_DOT_SUFFIXES: tuple[str, ...] = ("Ltd.", "Inc.", "Corp.", "Co.", "Est.", "L.L.C.")


def _is_template_placeholder(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return True
    if _TEMPLATE_PLACEHOLDER_RE.match(stripped):
        return True
    # Catch partially stripped bracketed template labels like "[الجهة الحكومية"
    if stripped.startswith("[") and stripped.endswith("]"):
        return True
    return False


def _is_generic_party(text: str) -> bool:
    stripped = text.strip().strip("[]<>").strip()
    return _normalize_ar(stripped) in _GENERIC_PARTY_ALLOWLIST


def _is_word_char(ch: str) -> bool:
    return ("\u0621" <= ch <= "\u064A") or ch.isalnum() or ch == "_"


_PATTERNS: list[tuple[str, re.Pattern[str], EntityType, float, int, str]] = [
    # (name, compiled_regex, entity_type, confidence, capture_group, reason)
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        EntityType.EMAIL,
        0.98,
        0,
        "Email address pattern",
    ),
    (
        "iban",
        re.compile(
            r"\b(?:SA|AE|QA|KW|BH|OM|JO|EG|GB|DE|FR|NL|CH|ES|IT)"
            r"\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,4})?\b"
        ),
        EntityType.IBAN,
        0.97,
        0,
        "IBAN account identifier pattern",
    ),
    (
        "phone_intl",
        re.compile(
            rf"(?<!{_DIGIT})(?:\+|00|٠٠)"
            r"(?:966|967|971|974|965|973|968|962|20|44|1|"
            r"٩٦٦|٩٦٧|٩٧١|٩٧٤|٩٦٥|٩٧٣|٩٦٨|٩٦٢|٢٠|٤٤|١)"
            rf"[\s\-]?{_DIGIT}(?:[0-9\u0660-\u0669\s\-]{{6,14}}){_DIGIT}(?!{_DIGIT})"
        ),
        EntityType.PHONE,
        0.95,
        0,
        "International phone number",
    ),
    (
        "phone_local_gcc",
        re.compile(
            rf"(?<!{_DIGIT})"
            r"(?:(?:05|٠٥)[0-9\u0660-\u0669]{8}|"
            r"(?:77|73|71|70|78|٧٧|٧٣|٧١|٧٠|٧٨)[0-9\u0660-\u0669]{7})"
            rf"(?!{_DIGIT})"
        ),
        EntityType.PHONE,
        0.90,
        0,
        "Local Saudi/Yemeni mobile number",
    ),
    (
        "amount_num_currency",
        re.compile(
            rf"(?<!\w)({_AMOUNT_NUM})\s*({_CURRENCIES})(?!\w)",
            re.IGNORECASE,
        ),
        EntityType.AMOUNT,
        0.95,
        0,
        "Numeric monetary amount with currency",
    ),
    (
        "amount_currency_num",
        re.compile(
            rf"(?:(?<!\w)({_CURRENCIES})|(\$|€|£))\s*({_AMOUNT_NUM})(?!\w)",
            re.IGNORECASE,
        ),
        EntityType.AMOUNT,
        0.95,
        0,
        "Currency symbol/code followed by amount",
    ),
    (
        "verbal_amount",
        re.compile(
            rf"(?:و)?{_AR_NUM_WORD}(?:\s+(?:و)?{_AR_NUM_WORD}){{0,10}}"
            rf"\s+(?:{_VERBAL_CURRENCIES})"
            rf"(?:\s+(?:فقط\s+لا\s+غير|لا\s+غير))?",
            re.UNICODE,
        ),
        EntityType.VERBAL_AMOUNT,
        0.92,
        0,
        "Arabic verbal amount (Tafqeet)",
    ),
    (
        "percentage",
        re.compile(rf"(?<!\w){_DIGIT}+(?:[.\u066B]{_DIGIT}+)?\s*[%٪]"),
        EntityType.PERCENTAGE,
        0.65,
        0,
        "Percentage value — verify whether sensitive",
    ),
    (
        "bank_account",
        re.compile(
            r"(?:رقم\s+الحساب|حساب\s+رقم|رقم\s+حساب|Account\s*(?:No\.?|Number|#)|Acct\.?\s*No\.?)"
            r"[\s:：\-–#\*\`\|]*([A-Z0-9\u0660-\u0669\-\s]{6,26}?)(?=[,\.\n\|،؛\)`\*])",
            re.IGNORECASE,
        ),
        EntityType.BANK_ACCOUNT,
        0.93,
        1,
        "Contextual bank account number",
    ),
    (
        "bank_account_eol",
        re.compile(
            r"(?:رقم\s+الحساب|حساب\s+رقم|رقم\s+حساب|Account\s*(?:No\.?|Number|#)|Acct\.?\s*No\.?)"
            r"[\s:：\-–#\*\`\|]*([A-Z0-9\u0660-\u0669\-]{6,26})",
            re.IGNORECASE,
        ),
        EntityType.BANK_ACCOUNT,
        0.93,
        1,
        "Contextual bank account number",
    ),
    (
        "commercial_reg",
        re.compile(
            r"(?:السجل\s+التجاري|سجل\s+تجاري|س\.ت\.?|CR\s*(?:No\.?|Number|#)|Commercial\s+Registration)"
            r"(?:\s+(?:للطرف\s+(?:الأول|الاول|الثاني|الثالث)|الخاص\s+ب[^\n\d:：\|]{1,20}))?"
            r"[\s:：\-–#\*\`\|رقم]*([0-9\u0660-\u0669][0-9\u0660-\u0669\-]{4,18})",
            re.IGNORECASE,
        ),
        EntityType.COMMERCIAL_REG,
        0.94,
        1,
        "Commercial registration number",
    ),
    (
        "id_number",
        re.compile(
            r"(?:رقم\s+الهوية|الهوية\s+الوطنية|رقم\s+الإقامة|الإقامة|رقم\s+البطاقة|"
            r"National\s+ID|ID\s*(?:No\.?|Number|#))"
            r"(?:\s+[^\n\d:：]{1,35})?"
            r"[\s:：\-–#\*\`]*([0-9\u0660-\u0669]{7,15})",
            re.IGNORECASE,
        ),
        EntityType.ID_NUMBER,
        0.95,
        1,
        "National ID / residency number",
    ),
    (
        "contract_id",
        re.compile(
            r"(?:رقم\s+العقد|Contract\s*(?:No\.?|ID|Number|#)|Agreement\s*(?:No\.?|ID))"
            r"[\s:：\-–#\*\`]*([A-Za-z0-9\u0660-\u0669][A-Za-z0-9\u0660-\u0669\-/]{2,28})",
            re.IGNORECASE,
        ),
        EntityType.CONTRACT_ID,
        0.88,
        1,
        "Contract reference identifier",
    ),
    (
        "date_numeric",
        re.compile(
            rf"(?<!\d)(?:{_DIGIT}{{4}}[\/\-]{_DIGIT}{{1,2}}[\/\-]{_DIGIT}{{1,2}}|"
            rf"{_DIGIT}{{1,2}}[\/\-]{_DIGIT}{{1,2}}[\/\-]{_DIGIT}{{4}})"
            rf"(?:\s*هـ|\s*م)?(?!\d)"
        ),
        EntityType.DATE,
        0.60,
        0,
        "Numeric date — verify whether sensitive",
    ),
    (
        "date_textual_ar",
        re.compile(
            rf"(?<!\d){_DIGIT}{{1,2}}\s+(?:{_AR_MONTHS})\s+{_DIGIT}{{4}}(?:\s*هـ|\s*م)?",
            re.IGNORECASE,
        ),
        EntityType.DATE,
        0.60,
        0,
        "Textual Arabic/Gregorian date — verify whether sensitive",
    ),
    (
        "party_role_label",
        re.compile(
            r"(?<!لممثل\s)(?<!ممثل\s)(?<!باسم\s)(?<!بريد\s)(?<!هاتف\s)"
            r"(?:الطرف\s+(?:الأول|الاول|الثاني|الثالث)|Company|Party\s+[A-Z]|Client|Vendor)"
            r"\s*\*{0,2}[:：]\s*\*{0,2}([^\n\|،؛\.\(\)]{3,80}?)(?=\*{0,2}(?:[،؛\.\n\|\(\)]|$|(?:\s+(?:ويمثلها|يمثلها|وعنوانها|س\.ت|سجل|رقم|المشار))))",
            re.IGNORECASE,
        ),
        EntityType.PARTY_NAME,
        0.88,
        1,
        "Named contract party after role label",
    ),
    (
        "party_company_prefix",
        re.compile(
            rf"(?<![\u0621-\u064A\w])"
            rf"((?:شركة|مؤسسة|مجموعة|مكتب|بنك|مصرف)(?:\s+{_PARTY_WORD}){{1,5}})"
            rf"(?=(?:[،؛\.\n\|\)\]\*]|$|\s))"
        ),
        EntityType.PARTY_NAME,
        0.82,
        1,
        "Arabic organization/company name",
    ),
    (
        "party_company_en",
        re.compile(
            r"\b([A-Z][A-Za-z0-9&'\-]*(?:\s+[A-Z][A-Za-z0-9&'\-]*){0,4}"
            r"\s+(?:L\.L\.C\.|LLC|Ltd\.|Ltd|Limited|Inc\.|Inc|Corp\.|Corp|Corporation|"
            r"Co\.|LLP|Holdings|Group|Est\.|Establishment|Bank))"
            r"(?=[\s,;:\)\]\|\n]|$|\.(?:\s|$))"
        ),
        EntityType.PARTY_NAME,
        0.84,
        1,
        "English organization/company name",
    ),
]


class ArabicRegexDetector(Detector):
    """Rule-based high-recall detector tailored for Arabic & English contracts."""

    name = "arabic_regex"

    def detect(self, text: str) -> list[RawSpan]:
        if not text:
            return []

        spans: list[RawSpan] = []
        for pat_name, regex, entity_type, confidence, group_idx, reason in _PATTERNS:
            for match in regex.finditer(text):
                raw = match.group(group_idx)
                if raw is None:
                    continue
                start, end = match.span(group_idx)

                # Trim leading/trailing whitespace & markdown emphasis inside captured span.
                while start < end and text[start] in " \t\r\n*":
                    start += 1
                while end > start and text[end - 1] in " \t\r\n*،؛.:-–":
                    # Keep the trailing dot on English corporate suffixes (e.g., "Ltd.", "Inc.").
                    if (
                        text[end - 1] == "."
                        and pat_name in ("party_company_en", "party_role_label")
                        and text[start:end].endswith(_EN_CORP_DOT_SUFFIXES)
                    ):
                        break
                    end -= 1
                # Include an immediately following dot when a role label stopped before "Ltd." / "Inc." etc.
                if (
                    pat_name == "party_role_label"
                    and end < len(text)
                    and text[end] == "."
                    and text[start : end + 1].endswith(_EN_CORP_DOT_SUFFIXES)
                ):
                    end += 1
                cleaned = text[start:end]
                if not cleaned or len(cleaned) < 2:
                    continue

                # Guard unformatted local phone digits against CR/invoice/ID labels and currency amounts.
                if pat_name == "phone_local_gcc":
                    preceding_phone_ctx = text[max(0, start - 35) : start]
                    following_phone_ctx = text[end : min(len(text), end + 20)]
                    if _PHONE_PRECEDING_NON_PHONE_RE.search(preceding_phone_ctx):
                        continue
                    if _PHONE_FOLLOWING_CURRENCY_RE.search(following_phone_ctx):
                        continue

                # Avoid matching bare single Arabic words with no substance for party_company_prefix.
                if pat_name == "party_company_prefix" and len(cleaned.split()) < 2:
                    continue

                # Skip bracketed template placeholders & generic public/role labels.
                if pat_name in ("party_role_label", "party_company_prefix", "party_company_en"):
                    if _is_template_placeholder(cleaned) or _is_generic_party(cleaned):
                        continue

                # Guard against matching stray "currency" or single word without digits in amount.
                if entity_type == EntityType.AMOUNT and not any(
                    ch.isdigit() or "\u0660" <= ch <= "\u0669" for ch in cleaned
                ):
                    continue

                # Trim leading "و" in verbal_amount if it's just a conjunction prefix.
                if pat_name == "verbal_amount" and cleaned.startswith("و "):
                    start += 2
                    cleaned = text[start:end]

                span_confidence = confidence
                span_reason = reason

                # Context-aware statutory/regulatory reference dates -> KEEP.
                if pat_name in ("date_numeric", "date_textual_ar"):
                    preceding_date_ctx = text[max(0, start - 80) : start]
                    if _STATUTORY_DATE_MARKERS.search(preceding_date_ctx):
                        span_confidence = 0.20
                        span_reason = "Statutory/regulatory reference date"

                # Context-aware statutory monetary thresholds & bare magnitudes -> REVIEW.
                if pat_name in ("amount_num_currency", "amount_currency_num", "verbal_amount"):
                    preceding_amt_ctx = text[max(0, start - 60) : start]
                    if _THRESHOLD_AMOUNT_MARKERS.search(preceding_amt_ctx):
                        span_confidence = min(span_confidence, 0.55)
                        span_reason = "Statutory/regulatory monetary threshold — review"
                    elif pat_name == "verbal_amount" and _BARE_MAGNITUDE_AMOUNT_RE.match(cleaned):
                        span_confidence = min(span_confidence, 0.55)
                        span_reason = "Non-specific verbal magnitude — review"

                spans.append(
                    RawSpan(
                        start=start,
                        end=end,
                        text=cleaned,
                        entity_type=entity_type,
                        source=self.name,
                        confidence=span_confidence,
                        reason=span_reason,
                    )
                )

        deduped = deduplicate_spans(spans)

        # Propagate exact matches of high-confidence PARTY_NAME spans (length >= 6) across
        # the document so repeated references are consistently caught and pseudonymized.
        party_names: dict[str, tuple[float, str]] = {
            sp.text: (sp.confidence, "Repeated contract party name")
            for sp in deduped
            if sp.entity_type == EntityType.PARTY_NAME
            and len(sp.text) >= 6
            and sp.confidence >= 0.85
            and not _is_generic_party(sp.text)
            and not _is_template_placeholder(sp.text)
        }

        # Extract explicitly defined contract aliases (e.g., ويشار إليها بـ "النور" / hereinafter referred to as "Falcon").
        # Always propagate aliases at review confidence (0.75) so a human confirms short-form matches.
        for alias_re in (_EXPLICIT_ALIAS_AR_RE, _EXPLICIT_ALIAS_EN_RE):
            for m in alias_re.finditer(text):
                alias = m.group(1).strip().strip(".,;:")
                if (
                    len(alias) >= 3
                    and not _is_generic_party(alias)
                    and not _is_template_placeholder(alias)
                    and alias not in party_names
                ):
                    party_names[alias] = (0.75, "Defined contract party alias — review")

        if party_names:
            propagated: list[RawSpan] = list(deduped)
            for name, (conf, prop_reason) in party_names.items():
                search_from = 0
                while True:
                    idx = text.find(name, search_from)
                    if idx == -1:
                        break
                    end_idx = idx + len(name)
                    left_attached = idx > 0 and _is_word_char(text[idx - 1])
                    right_attached = end_idx < len(text) and _is_word_char(text[end_idx])
                    overlaps = any(
                        idx < ex.end and end_idx > ex.start for ex in propagated
                    )
                    if not left_attached and not right_attached and not overlaps:
                        propagated.append(
                            RawSpan(
                                start=idx,
                                end=end_idx,
                                text=name,
                                entity_type=EntityType.PARTY_NAME,
                                source=self.name,
                                confidence=conf,
                                reason=prop_reason,
                            )
                        )
                    search_from = end_idx
            return deduplicate_spans(propagated)

        return deduped
