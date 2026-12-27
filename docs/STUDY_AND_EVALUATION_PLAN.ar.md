# خطة الدراسة والتقييم — الحالة الراهنة بعد دمج `main` (2026-12-27)

> هذه الوثيقة هي المرجع الحيّ للحالة والأرقام بعد دمج ثلاث commits من `main`
> (`71e2920` تشديد الكواشف + `ollama_review_only`، `c5522b3` إغلاق Fail-Closed
> للصفحات الممسوحة، `20fa48d` حزمة تقييم تركيبية) في فرع التطوير.
> الخطة المرحلية الأصلية: `docs/ASSESSMENT_AND_PLAN.ar.md` ·
> المقارنة البحثية والتراخيص: `docs/COMPARISON_AND_RESEARCH.ar.md`.

## 1) ما دُمج من `main` (اعتُمد كما هو)

- **تشخيصات OCR ‏Fail-Closed:** ‏`OCRExtractionResult` + ‏`extract_with_diagnostics`؛
  الصفحات `unreadable_pages` تُحمل في `DocumentState` وتمنع التصدير (409 في API،
  تحذير في CLI/UI). نسخة `pypdfium_ocr.py` الحالية هي نسخة `main` (تغطية صورة
  ≥0.25 + نص <30 حرفًا ⇒ ‏unreadable) — حلّت محلّ نهج «استثناء الحبر» السابق.
- **`ollama_review_only=True` افتراضيًا:** مخرجات Ollama محدودة بثقة 0.74
  و`forced REVIEW` — تضيف مرشحات للمراجعة ولا تستطيع خفض نتائج regex أو تجاوزها.
- **تشديد `arabic_regex`:** أرقام عربية/هندية في الهواتف والحسابات، حراس ضد تداخل
  الأرقام (سجل تجاري/فاتورة/هوية/عملات)، نمط شركات إنجليزية، aliases صريحة بمراجعة 0.75.
- **حزمة تقييم تركيبية:** ‏`eval/synthetic_contracts.json` (15 عقدًا) + بوابة CI:
  ‏`sitr eval --min-high-risk-recall 0.90`.

## 2) ما بقي من فرع التطوير (بلا إضعاف لما سبق)

- كاشف `english_regex` المهيكل (mod-97 ‏IBAN، ‏Luhn، ‏SSA ‏SSN، مبالغ لفظية…) ودمج
  `fuse_spans` — مع إصلاح توحيدي: ‏`forced REVIEW` الاستشاري من مصدر أضعف (Ollama
  ‏review-only) لا يُنزِل ‏span مهيكلًا فائزًا؛ قرارات قواعد المستخدم القسرية تفوز دائمًا.
- المجموعات الذهبية `benchmarks/golden/{v1,dev,test}` وقياس OCR ‏CER/WER واختبارات
  ratchet ‏(`tests/test_eval_golden.py`).
- إصلاح خريطة تصنيفات Privacy Filter، وdeskew اختياري (`SITR_OCR_DESKEW_SCANS`،
  معطّل افتراضيًا)، ومعالجة VLM تحفظ اللون.
- إغلاق ثغرة `force`: **`force` لا يتجاوز البوابة أبدًا** — لا لصفحات unreadable،
  لا لـ REVIEW، لا للتسرب، لا للفراغ. (هذه الدلالات تحكم اختبارَي الدمج المحدَّثَين.)

## 3) نظام تقييم موحّد واحد

- `src/sitr/eval.py` هو المنزل الوحيد: ‏synthetic (ملف JSON) + ‏golden (مجلد) +
  أزواج OCR ‏(`--suite ocr`). طُيّت `evaluation.py` داخله وحُذفت.
- `sitr eval` يدعم أعلام الطرفين معًا: `--min-high-risk-recall`/`--json-out` من `main`،
  و`--fail-under-f1`/`--fail-under-recall`/`--fail-under-high-recall`/`--baseline` من الفرع.
- CI ‏(`.github/workflows/ci.yml`): خطوة synthetic ‏(HR≥0.90) + بوابة golden ‏test
  المقفلة (F1≥0.95، ‏HIGH≥0.90) + تقرير dev معلوماتي. **لم تُضعَف أي بوابة.**

## 4) الأرقام المقاسة قبل/بعد (لا ادعاءات غير مقاسة)

| القياس | `main` وحده | الفرع وحده | مدمجًا (بعد) |
|---|---|---|---|
| ‏`pytest` | 75 ناجحًا | 120 ناجحًا | **133 ناجحًا** |
| ‏synthetic ‏P/R/F1 · ‏Overlap · ‏HR ‏(افتراضي) | 0.926/0.889/0.907 · 0.919 · ‏55/55 ‏(1.000) | — | **مطابقة حرفيًا لخط أساس `main`** |
| ‏golden ‏test ‏F1 · ‏HIGH ‏(`arabic+english`) | — | 0.9841 · 0.9583 | **0.9841 · 0.9583 (لا تراجع)** |
| ‏golden ‏dev ‏F1 · ‏HIGH | — | 0.9760 · 0.9375 | **0.9760 · 0.9375** |
| ‏golden ‏v1 ‏F1 | — | 0.9130 | **0.9130** |

- synthetic بلا فرق عند تفعيل `english_regex` صراحةً (مقاس: نفس المجاميع) — العقود
  التركيبية عربية الغلبة.
- لكل نوع في synthetic: ‏`CONTRACT_ID` ‏Exact R=0.500 ‏(5/10 مفقودة، ‏P=1.000)؛
  ‏`PARTY_NAME` ‏Exact P/R=0.739 وOverlap R=0.870 وmissed-any=0 (لا تسرب — مشكلة
  حدود مطابقة)؛ ‏`VERBAL_AMOUNT` ‏P=0.667. هذه فجوات **مفتوحة موثّقة** لم تُصلَح
  في هذا الدمج ولم يُدّعَ إصلاحها.

## 5) الفجوات المفتوحة والمخاطر المتبقية

- **`CONTRACT_ID`:** أنماط الرقم التعاقدي الحالية لا تلتقط كل الصيغ — يحتاج تحليل
  صيغ العقود (ضبط على dev فقط؛ لا ضبط على test المقفلة).
- **عتبة تغطية الصورة في pypdfium ‏(0.25):** صفحة ممسوحة بصورة تغطي أقل من 25%
  من الصفحة قد لا تُعلَّم unreadable. التحسين المقترح لاحقًا: فحص حبر مرندر كتعزيز
  إضافي فوق التشخيص (لا استبدال له).
- **أسماء PERSON/منظمات حرة بلا سياق:** خارج القواعد عمدًا — طبقة NER عصبية لاحقة
  (Privacy Filter/GLiNER؛ التراخيص والعتاد في COMPARISON §1).
- **CER على مسوحات حقيقية:** غير مقاس بعد (لا أزواج OCR حقيقية في المستودع) —
  لذلك يبقى deskew اختياريًا ومعطّلًا افتراضيًا حتى يُقاس الأثر.

## 6) التشغيل والتحقق

```bash
pytest -q
sitr eval --min-high-risk-recall 0.90
sitr eval --dataset benchmarks/golden/test --detectors arabic_regex,english_regex \
  --fail-under-f1 0.95 --fail-under-high-recall 0.90 --out eval-test.json
sitr eval --suite ocr --ocr-dir <pairs-dir>
```

## 7) مبادئ غير قابلة للمساومة

Fail-Closed في كل مسار (OCR فارغ/ممسوح، ‏REVIEW، تسرب، وثيقة فارغة)؛ لا تجاوز
بـ force؛ كل تحسين يُقاس قبل/بعد على dev ثم يُؤكَّد على test المقفلة؛ لا خفض
لعتبات البوابات لجعل تغييرٍ ما يمرّ.
