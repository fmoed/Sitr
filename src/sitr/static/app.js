/**
 * Sitr (سِتر) Frontend Application
 *
 * Local-first interactive document redaction UI featuring:
 * - Strict XSS-safe rendered Markdown Preview with interactive span overlays & Raw MD toggle
 * - Bulk per-document label actions and persistent label policies
 * - Custom detection rules management with JSON import/export and live re-analysis
 * - Bilingual English / Arabic (LTR / RTL) interface
 */
(() => {
  "use strict";

  let ENTITY_TYPES = [
    "AMOUNT",
    "VERBAL_AMOUNT",
    "PERCENTAGE",
    "PARTY_NAME",
    "PERSON",
    "IBAN",
    "BANK_ACCOUNT",
    "PHONE",
    "EMAIL",
    "ID_NUMBER",
    "COMMERCIAL_REG",
    "DATE",
    "ADDRESS",
    "CONTRACT_ID",
    "SECRET",
    "CUSTOM",
    "OTHER",
  ];

  const TOKEN_PREFIX = {
    AMOUNT: "AMOUNT",
    VERBAL_AMOUNT: "AMOUNT",
    PERCENTAGE: "PERCENT",
    PARTY_NAME: "PARTY",
    PERSON: "PERSON",
    IBAN: "IBAN",
    BANK_ACCOUNT: "BANK_ACCOUNT",
    PHONE: "PHONE",
    EMAIL: "EMAIL",
    ID_NUMBER: "ID",
    COMMERCIAL_REG: "CR",
    DATE: "DATE",
    ADDRESS: "ADDRESS",
    CONTRACT_ID: "CONTRACT_ID",
    SECRET: "SECRET",
    CUSTOM: "CUSTOM",
    OTHER: "REDACTED",
  };

  const I18N = {
    en: {
      pageTitle: "Sitr | سِتر — Local Contract Redaction",
      brandMark: "S",
      brandTitle: "Sitr | سِتر",
      brandSubtitle: "Local-first redaction gateway for Arabic & bilingual contracts — Clean Markdown only",
      btnPolicies: "Policies",
      btnCustomRules: "Custom Rules",
      btnCorrectionLog: "Correction Log",
      langToggleLabel: "العربية",
      sectionIngest: "1. Document Ingest",
      dropzoneAria: "Upload file",
      dropzonePrompt: "<strong>Drag &amp; drop a file here</strong> or click to browse",
      dividerPaste: "Or paste contract text directly",
      pastePlaceholder: "Paste Arabic or English contract text here...",
      btnAnalyzeText: "Analyze Text",
      btnLoadSample: "Load Sample Contract",
      localPrivacyHint: "All processing and PII detection run locally on your machine. No text is ever sent externally.",
      sectionReview: "2. Interactive Review",
      noDocLoaded: "No document loaded yet.",
      legendRedact: "Redact (REDACT)",
      legendReview: "Review (REVIEW)",
      legendKeep: "Keep (KEEP)",
      viewerModeAria: "Document view mode",
      exportModeAria: "Export output view mode",
      modePreview: "Preview",
      modeRawMd: "Raw MD",
      btnReanalyzeDoc: "Re-analyze",
      btnReanalyzeActiveDoc: "Re-analyze Active Document",
      statTotalLabel: "Total Spans",
      statRedactLabel: "Redact (REDACT)",
      statReviewLabel: "Pending Review",
      statKeepLabel: "Keep (KEEP)",
      statsFilterAria: "Filter spans by status",
      reviewPanelAria: "Span review table",
      reviewPanelTitle: "Review & Tokens",
      filterAll: "All Spans",
      filterRedact: "Redact",
      filterReview: "Pending Review",
      filterKeep: "Keep",
      reviewSearchPlaceholder: "Search text or entity...",
      btnNextReview: "Next Pending",
      nextReviewShortcutTitle: "Jump to next pending review span (Shortcut: N)",
      colTextAndToken: "Text & Token",
      colTypeStatus: "Type / Status",
      colActions: "Actions",
      reviewEmptyNoDoc: "Load a document to inspect spans.",
      reviewEmptyFiltered: "No spans match the current filter.",
      actionRedactShort: "Redact",
      actionKeepShort: "Keep",
      tokenPreviewNone: "No replacement",
      toastNoPendingReview: "No unresolved review spans remaining.",
      emptyPrompt: "Upload a contract file or click <strong>Load Sample Contract</strong> to begin scanning and review.",
      emptyHint: "Tip: Once text is displayed, click any highlighted span to review it, or select any missed text to add it manually as sensitive.",
      sectionExport: "3. Redacted Output & Local Mapping",
      btnCopyMd: "Copy Markdown",
      btnDownloadMd: "Download Redacted Markdown (.md)",
      btnDownloadMapping: "Download Mapping (.json)",
      previewTitle: "Redacted Markdown (safe to share)",
      mappingTitle: "Local Mapping Table (stays private on your device)",
      mappingColToken: "Token",
      mappingColOriginal: "Original Value (local only)",
      popoverAria: "Review span",
      popTitleDefault: "Review Span",
      closeAria: "Close",
      metaLabel: "Label:",
      metaSource: "Source:",
      metaConfidence: "Confidence:",
      metaModelDecision: "Model Decision:",
      metaReason: "Reason:",
      changeLabelCaption: "Change Label (Entity Type):",
      popScopeSingle: "This Span",
      popScopeDoc: "All in This Document",
      popScopePolicy: "Save as Permanent Policy",
      btnRedact: "Redact (REDACT)",
      btnKeep: "Keep (KEEP)",
      btnRelabel: "Change Label",
      bulkRedactLabel: (label) => `Redact all ${label}`,
      bulkKeepLabel: (label) => `Keep all ${label}`,
      alwaysRedactLabel: (label) => `Always Redact ${label}`,
      alwaysKeepLabel: (label) => `Always Keep ${label}`,
      activePolicyNote: (label, dec) => `Permanent policy active: ${label} → ${dec}`,
      manualAddPrompt: "Add Missed Span:",
      btnAddManualSpan: "Add & Redact",
      btnExport: "Export Redacted Markdown",
      drawerAria: "Correction statistics",
      drawerTitle: "Review & Correction Log",
      drawerHint: "Human review decisions are saved locally according to the logging mode configured in <span class=\"mono\">.env</span> for future model improvement.",
      btnExportJsonl: "Export JSONL for Training (corrections.jsonl)",
      btnRefreshStats: "Refresh Statistics",
      policiesDrawerAria: "Label policies",
      policiesDrawerTitle: "Label Policies",
      policiesDrawerHint: "Set permanent default decisions for entity labels (e.g., always Keep DATE or always Redact PERSON). Policies are stored locally and applied automatically during analysis.",
      policyFieldLabel: "Entity Label",
      policyFieldDecision: "Default Decision",
      btnSavePolicy: "Save Policy",
      activePoliciesTitle: "Active Policies",
      btnResetPolicies: "Reset All",
      policiesEmpty: "No permanent label policies configured yet.",
      rulesDrawerAria: "Custom detection rules",
      rulesDrawerTitle: "Custom Detection Rules",
      rulesDrawerHint: "Add custom keywords, names, or regex patterns to detect alongside built-in detectors. Rules are saved locally and can be imported or exported as JSON.",
      ruleFieldName: "Rule Name / Description",
      ruleNamePlaceholder: "e.g., Internal Project Codename",
      ruleFieldPattern: "Pattern / Keyword / Regex",
      rulePatternPlaceholder: "e.g., Project Falcon or ACME-\\d{4}",
      ruleFieldMatchType: "Match Type",
      matchTypeExact: "Exact",
      matchTypeContains: "Contains",
      matchTypeRegex: "Regex",
      ruleFieldLabel: "Label",
      ruleFieldAction: "Action",
      ruleFieldCaseSensitive: "Case-sensitive match",
      btnAddRule: "Add Custom Rule",
      rulesImportExportTitle: "Import / Export Rules (.json)",
      importModeMerge: "Merge",
      importModeReplace: "Replace",
      btnImportRules: "Import .json",
      btnExportRules: "Export .json",
      activeRulesTitle: "Configured Rules",
      rulesEmpty: "No custom rules configured yet.",
      ruleCaseSensitiveBadge: "Case-sensitive",
      ruleEnabledLabel: "Enabled",
      ruleDisabledLabel: "Disabled",
      btnDeleteShort: "Delete",
      reviewLogOn: (mode) => `Review Log: On (${mode})`,
      reviewLogOff: "Review Log: Off",
      gateLocked: "Locked — Fail-Closed",
      gateWaiting: "Waiting for a document...",
      gatePending: (n) => `${n} REVIEW span${n === 1 ? "" : "s"} must be resolved before export.`,
      gateOpen: "Ready to Export ✓",
      gateOpenMsg: "All review items are resolved. You can now export clean redacted Markdown.",
      docMeta: (doc) => `File: ${doc.filename} | ID: ${doc.doc_id} | OCR: ${doc.ocr_backend} | Decision: ${doc.decision_backend}`,
      popTitle: (id) => `Review Span (${id})`,
      toastReviewSaved: "Review decision saved.",
      toastReviewFailed: "Failed to save review decision.",
      toastBulkDone: (n, label, dec, saved) =>
        `Updated ${n} ${label} span${n === 1 ? "" : "s"} → ${dec}` + (saved ? " (saved as permanent policy)." : "."),
      toastBulkFailed: "Failed to apply bulk decision.",
      toastPolicySaved: (label, dec) => `Policy saved: ${label} → ${dec}.`,
      toastPolicyDeleted: (label) => `Removed policy for ${label}.`,
      toastPoliciesReset: "All label policies cleared.",
      toastPolicyFailed: "Failed to update policy.",
      toastRuleAdded: (name) => `Custom rule "${name}" added.`,
      toastRuleUpdated: "Custom rule updated.",
      toastRuleDeleted: "Custom rule deleted.",
      toastRuleFailed: "Failed to update custom rule.",
      toastRulesImported: (n, mode) => `Imported ${n} rule${n === 1 ? "" : "s"} (${mode}).`,
      toastRulesImportFailed: "Failed to import rules JSON.",
      toastReanalyzing: "Re-analyzing document with updated rules & policies...",
      toastReanalyzeDone: (n) => `Re-analysis complete (${n} spans).`,
      toastReanalyzeFailed: "Failed to re-analyze document.",
      toastCopiedMd: "Redacted Markdown copied to clipboard.",
      toastCopyFailed: "Could not copy to clipboard.",
      toastServerError: "Could not reach the server.",
      toastManualAdded: "Missed span added as sensitive and marked for redaction.",
      toastManualFailed: "Failed to add manual span.",
      toastProcessingFile: (name) => `Processing file: ${name}...`,
      toastProcessingDocling: (name) =>
        `Processing ${name} with Docling — first run may take a few minutes to download local models (قد يستغرق التشغيل الأول بضع دقائق لتنزيل النماذج المحلية).`,
      toastFileDone: (name, n) => `Analyzed ${name} (${n} spans).`,
      toastFileFailed: "Failed to process file.",
      toastUploadFailed: "Failed to upload file.",
      toastPasteEmpty: "Please paste contract text first.",
      toastAnalyzingText: "Analyzing text locally...",
      toastTextDone: (n) => `Detected ${n} candidate spans.`,
      toastTextFailed: "Failed to analyze text.",
      toastSampleNotFound: "Sample contract not found.",
      toastSampleFailed: "Failed to load sample contract.",
      toastGateBlocked: "Security gate is locked.",
      toastExportDone: "Redacted Markdown exported.",
      toastExportFailed: "Export failed.",
      leakWarningsBadge: (n) => `Leak Warning (${n})`,
      leakWarningsText: (list) => `Leak check warnings: ${list}`,
      leakCleanBadge: "Redacted Spans Verified (0 residual — manual review required)",
      mappingEmpty: "No values were replaced.",
      statsLoading: "Loading statistics...",
      statsFailed: "Failed to load statistics.",
      statsTotalEvents: "Total Logged Review Events",
      statsCurrentMode: "Current Mode:",
      statsEventType: "Event Type",
      statsCount: "Count",
      statsEmpty: "No events logged yet.",
      entityLabels: {
        AMOUNT: "Amount (AMOUNT)",
        VERBAL_AMOUNT: "Spelled-Out Amount (VERBAL_AMOUNT)",
        PERCENTAGE: "Percentage (PERCENTAGE)",
        PARTY_NAME: "Party / Organization (PARTY_NAME)",
        PERSON: "Person Name (PERSON)",
        IBAN: "IBAN",
        BANK_ACCOUNT: "Bank Account (BANK_ACCOUNT)",
        PHONE: "Phone (PHONE)",
        EMAIL: "Email (EMAIL)",
        ID_NUMBER: "ID Number (ID_NUMBER)",
        COMMERCIAL_REG: "Commercial Reg (COMMERCIAL_REG)",
        DATE: "Date (DATE)",
        ADDRESS: "Address (ADDRESS)",
        CONTRACT_ID: "Contract ID (CONTRACT_ID)",
        SECRET: "Secret / Key (SECRET)",
        CUSTOM: "Custom Rule (CUSTOM)",
        OTHER: "Other (OTHER)",
      },
    },
    ar: {
      pageTitle: "سِتر | Sitr — تنقيح العقود محليًا",
      brandMark: "س",
      brandTitle: "سِتر | Sitr",
      brandSubtitle: "بوابة تنقيح محلية للوثائق والعقود العربية — Markdown النظيف فقط",
      btnPolicies: "السياسات",
      btnCustomRules: "القواعد المخصّصة",
      btnCorrectionLog: "سجل التصحيحات",
      langToggleLabel: "English",
      sectionIngest: "1. إدخال الوثيقة (Ingest)",
      dropzoneAria: "رفع ملف",
      dropzonePrompt: "<strong>اسحب الملف وأفلته هنا</strong> أو انقر للاختيار",
      dividerPaste: "أو الصق نص العقد مباشرة",
      pastePlaceholder: "الصق نص العقد العربي أو الإنجليزي هنا...",
      btnAnalyzeText: "تحليل النص",
      btnLoadSample: "تحميل عقد تجريبي",
      localPrivacyHint: "تتم جميع عمليات المعالجة واكتشاف البيانات الحساسة محليًا على جهازك دون إرسال أي نص خارجيًا.",
      sectionReview: "2. المراجعة التفاعلية للعناصر الحساسة (Interactive Review)",
      noDocLoaded: "لم يتم تحميل أي وثيقة بعد.",
      legendRedact: "حذف (REDACT)",
      legendReview: "مراجعة (REVIEW)",
      legendKeep: "إبقاء (KEEP)",
      viewerModeAria: "وضع عرض الوثيقة",
      exportModeAria: "وضع عرض المخرج",
      modePreview: "معاينة",
      modeRawMd: "Markdown خام",
      btnReanalyzeDoc: "إعادة التحليل",
      btnReanalyzeActiveDoc: "إعادة تحليل الوثيقة الحالية",
      statTotalLabel: "إجمالي العناصر",
      statRedactLabel: "حذف (REDACT)",
      statReviewLabel: "مراجعة معلّقة (REVIEW)",
      statKeepLabel: "إبقاء (KEEP)",
      statsFilterAria: "تصفية العناصر حسب الحالة",
      reviewPanelAria: "جدول مراجعة العناصر",
      reviewPanelTitle: "المراجعة والرموز البديلة",
      filterAll: "الكل",
      filterRedact: "حذف",
      filterReview: "بانتظار المراجعة",
      filterKeep: "إبقاء",
      reviewSearchPlaceholder: "ابحث في النص أو التصنيف...",
      btnNextReview: "التالي للمراجعة",
      nextReviewShortcutTitle: "الانتقال إلى العنصر التالي قيد المراجعة (الاختصار: N)",
      colTextAndToken: "النص والرمز البديل",
      colTypeStatus: "النوع / الحالة",
      colActions: "إجراء",
      reviewEmptyNoDoc: "حمّل وثيقة لعرض العناصر والرموز البديلة.",
      reviewEmptyFiltered: "لا توجد عناصر تطابق التصفية الحالية.",
      actionRedactShort: "حذف",
      actionKeepShort: "إبقاء",
      tokenPreviewNone: "دون استبدال",
      toastNoPendingReview: "لا توجد عناصر معلّقة للمراجعة.",
      emptyPrompt: "ارفع ملف عقد أو اضغط <strong>«تحميل عقد تجريبي»</strong> لبدء الفحص والمراجعة.",
      emptyHint: "تلميح: بعد عرض النص، انقر على أي عنصر ملوّن لمراجعته، أو ظلّل أي نص فائت لإضافته يدويًا كعنصر حساس.",
      sectionExport: "3. المخرج المنقّح وجدول الاستبدال المحلي",
      btnCopyMd: "نسخ Markdown",
      btnDownloadMd: "تنزيل Markdown المنقّح (.md)",
      btnDownloadMapping: "تنزيل جدول الاستبدال (.json)",
      previewTitle: "نص Markdown المنقّح (آمن للمشاركة)",
      mappingTitle: "جدول الاستبدال المحلي (يبقى سريًا على جهازك فقط)",
      mappingColToken: "الرمز البديل (Token)",
      mappingColOriginal: "القيمة الأصلية (محلي فقط)",
      popoverAria: "مراجعة العنصر",
      popTitleDefault: "مراجعة عنصر",
      closeAria: "إغلاق",
      metaLabel: "التصنيف:",
      metaSource: "المصدر:",
      metaConfidence: "الثقة:",
      metaModelDecision: "قرار النموذج:",
      metaReason: "السبب:",
      changeLabelCaption: "تغيير التصنيف (Entity Type):",
      popScopeSingle: "هذا العنصر فقط",
      popScopeDoc: "جميع عناصر هذا النوع في الوثيقة",
      popScopePolicy: "حفظ كسياسة دائمة",
      btnRedact: "حذف (REDACT)",
      btnKeep: "إبقاء (KEEP)",
      btnRelabel: "تغيير التصنيف",
      bulkRedactLabel: (label) => `حذف كل ${label}`,
      bulkKeepLabel: (label) => `إبقاء كل ${label}`,
      alwaysRedactLabel: (label) => `حذف ${label} دائمًا`,
      alwaysKeepLabel: (label) => `إبقاء ${label} دائمًا`,
      activePolicyNote: (label, dec) => `سياسة دائمة مفعّلة: ${label} ← ${dec}`,
      manualAddPrompt: "إضافة كنص حساس (Add Missed Span):",
      btnAddManualSpan: "إضافة وحذف",
      btnExport: "تصدير Markdown منقّح",
      drawerAria: "إحصاءات التصحيحات",
      drawerTitle: "سجل المراجعة والتصحيحات",
      drawerHint: "تُحفظ قرارات المراجعة البشرية محليًا وفق وضع التسجيل المُعدّ في <span class=\"mono\">.env</span> لإتاحة تحسين النماذج لاحقًا.",
      btnExportJsonl: "تصدير JSONL للتدريب (corrections.jsonl)",
      btnRefreshStats: "تحديث الإحصاءات",
      policiesDrawerAria: "سياسات التصنيفات",
      policiesDrawerTitle: "سياسات التصنيفات الدائمة",
      policiesDrawerHint: "حدد قرارات افتراضية دائمة لتصنيفات الكيانات (مثل إبقاء DATE دائمًا أو حذف PERSON دائمًا). تُحفظ السياسات محليًا وتُطبّق تلقائيًا أثناء التحليل.",
      policyFieldLabel: "تصنيف الكيان",
      policyFieldDecision: "القرار الافتراضي",
      btnSavePolicy: "حفظ السياسة",
      activePoliciesTitle: "السياسات المفعّلة",
      btnResetPolicies: "إعادة ضبط الكل",
      policiesEmpty: "لا توجد سياسات دائمة مُعدّة بعد.",
      rulesDrawerAria: "قواعد الاكتشاف المخصّصة",
      rulesDrawerTitle: "قواعد الاكتشاف المخصّصة",
      rulesDrawerHint: "أضف كلمات مفتاحية أو أسماء أو تعبيرات نمطية (Regex) ليتم اكتشافها بجانب الكواشف المدمجة. تُحفظ القواعد محليًا ويمكن استيرادها أو تصديرها كملف JSON.",
      ruleFieldName: "اسم / وصف القاعدة",
      ruleNamePlaceholder: "مثال: اسم مشروع داخلي",
      ruleFieldPattern: "النمط / الكلمة / Regex",
      rulePatternPlaceholder: "مثال: مشروع الصقر أو ACME-\\d{4}",
      ruleFieldMatchType: "نوع المطابقة",
      matchTypeExact: "مطابقة تامة (Exact)",
      matchTypeContains: "يحتوي (Contains)",
      matchTypeRegex: "تعبير نمطي (Regex)",
      ruleFieldLabel: "التصنيف",
      ruleFieldAction: "الإجراء",
      ruleFieldCaseSensitive: "حسّاس لحالة الأحرف",
      btnAddRule: "إضافة قاعدة مخصّصة",
      rulesImportExportTitle: "استيراد / تصدير القواعد (.json)",
      importModeMerge: "دمج (Merge)",
      importModeReplace: "استبدال (Replace)",
      btnImportRules: "استيراد .json",
      btnExportRules: "تصدير .json",
      activeRulesTitle: "القواعد المُعدّة",
      rulesEmpty: "لا توجد قواعد مخصّصة بعد.",
      ruleCaseSensitiveBadge: "حسّاس للأحرف",
      ruleEnabledLabel: "مُفعّلة",
      ruleDisabledLabel: "مُعطّلة",
      btnDeleteShort: "حذف",
      reviewLogOn: (mode) => `تسجيل المراجعة: مُفعّل (${mode})`,
      reviewLogOff: "تسجيل المراجعة: موقوف (off)",
      gateLocked: "مغلق — Fail-Closed",
      gateWaiting: "بانتظار تحميل وثيقة...",
      gatePending: (n) => `يوجد ${n} عنصر قيد المراجعة (REVIEW) يجب حسمه قبل التصدير.`,
      gateOpen: "جاهز للتصدير ✓",
      gateOpenMsg: "تم حسم جميع عناصر المراجعة. يمكنك الآن تصدير Markdown المنقّح.",
      docMeta: (doc) => `الملف: ${doc.filename} | المعرّف: ${doc.doc_id} | OCR: ${doc.ocr_backend} | القرار: ${doc.decision_backend}`,
      popTitle: (id) => `مراجعة عنصر (${id})`,
      toastReviewSaved: "تم حفظ قرار المراجعة بنجاح.",
      toastReviewFailed: "فشل حفظ المراجعة",
      toastBulkDone: (n, label, dec, saved) =>
        `تم تحديث ${n} عنصر من نوع ${label} ← ${dec}` + (saved ? " (وحفظه كسياسة دائمة)." : "."),
      toastBulkFailed: "فشل تطبيق القرار الجماعي.",
      toastPolicySaved: (label, dec) => `تم حفظ السياسة: ${label} ← ${dec}.`,
      toastPolicyDeleted: (label) => `تم حذف سياسة ${label}.`,
      toastPoliciesReset: "تم مسح جميع سياسات التصنيفات.",
      toastPolicyFailed: "فشل تحديث السياسة.",
      toastRuleAdded: (name) => `تمت إضافة القاعدة "${name}".`,
      toastRuleUpdated: "تم تحديث القاعدة المخصّصة.",
      toastRuleDeleted: "تم حذف القاعدة المخصّصة.",
      toastRuleFailed: "فشل تحديث القاعدة المخصّصة.",
      toastRulesImported: (n, mode) => `تم استيراد ${n} قاعدة (${mode}).`,
      toastRulesImportFailed: "فشل استيراد ملف القواعد JSON.",
      toastReanalyzing: "جاري إعادة تحليل الوثيقة وفق القواعد والسياسات المحدّثة...",
      toastReanalyzeDone: (n) => `اكتملت إعادة التحليل (${n} عنصر).`,
      toastReanalyzeFailed: "فشلت إعادة تحليل الوثيقة.",
      toastCopiedMd: "تم نسخ Markdown المنقّح إلى الحافظة.",
      toastCopyFailed: "تعذر النسخ إلى الحافظة.",
      toastServerError: "تعذر الاتصال بالخادم.",
      toastManualAdded: "تمت إضافة العنصر الفائت كعنصر حساس وحذفه.",
      toastManualFailed: "تعذرت إضافة العنصر اليدوي",
      toastProcessingFile: (name) => `جاري معالجة الملف: ${name} ...`,
      toastProcessingDocling: (name) =>
        `جاري معالجة ${name} باستخدام Docling — قد يستغرق التشغيل الأول بضع دقائق لتنزيل النماذج المحلية (First Docling run may take a few minutes to download local models).`,
      toastFileDone: (name, n) => `تم تحليل ${name} (${n} عنصر).`,
      toastFileFailed: "فشلت معالجة الملف",
      toastUploadFailed: "تعذر رفع الملف.",
      toastPasteEmpty: "الرجاء لصق نص العقد أولًا.",
      toastAnalyzingText: "جاري تحليل النص محليًا...",
      toastTextDone: (n) => `تم اكتشاف ${n} عنصر مرشّح.`,
      toastTextFailed: "فشل تحليل النص",
      toastSampleNotFound: "لم يُعثر على العقد التجريبي.",
      toastSampleFailed: "تعذر تحميل العقد التجريبي.",
      toastGateBlocked: "بوابة الأمان مغلقة.",
      toastExportDone: "تم تصدير Markdown المنقّح بنجاح.",
      toastExportFailed: "فشل التصدير",
      leakWarningsBadge: (n) => `تحذير تسرّب (${n})`,
      leakWarningsText: (list) => `تحذيرات فحص التسرب: ${list}`,
      leakCleanBadge: "تأكيد المقاطع المحذوفة (0 بقايا — المراجعة البشرية لازمة)",
      mappingEmpty: "لا توجد قيم مستبدلة.",
      statsLoading: "جاري تحميل الإحصاءات...",
      statsFailed: "تعذر قراءة الإحصاءات.",
      statsTotalEvents: "إجمالي أحداث المراجعة المسجّلة",
      statsCurrentMode: "الوضع الحالي:",
      statsEventType: "نوع الحدث",
      statsCount: "العدد",
      statsEmpty: "لا توجد أحداث مسجّلة بعد.",
      entityLabels: {
        AMOUNT: "مبلغ مالي (AMOUNT)",
        VERBAL_AMOUNT: "مبلغ بالتفقيط (VERBAL_AMOUNT)",
        PERCENTAGE: "نسبة مئوية (PERCENTAGE)",
        PARTY_NAME: "اسم جهة/طرف (PARTY_NAME)",
        PERSON: "اسم شخص (PERSON)",
        IBAN: "آيبان (IBAN)",
        BANK_ACCOUNT: "حساب بنكي (BANK_ACCOUNT)",
        PHONE: "هاتف (PHONE)",
        EMAIL: "بريد إلكتروني (EMAIL)",
        ID_NUMBER: "رقم هوية (ID_NUMBER)",
        COMMERCIAL_REG: "سجل تجاري (COMMERCIAL_REG)",
        DATE: "تاريخ (DATE)",
        ADDRESS: "عنوان (ADDRESS)",
        CONTRACT_ID: "رقم عقد (CONTRACT_ID)",
        SECRET: "سر/مفتاح (SECRET)",
        CUSTOM: "قاعدة مخصّصة (CUSTOM)",
        OTHER: "أخرى (OTHER)",
      },
    },
  };

  let currentLang = localStorage.getItem("sitr_lang") === "ar" ? "ar" : "en";
  let lastConfig = null;
  let currentDoc = null;
  let lastExport = null;
  let activeSpanId = null;
  let pendingSelection = null;
  let activeFilter = "ALL";
  let reviewSearchQuery = "";
  let reviewJumpCursor = -1;
  let suppressNextOutsideClose = false;

  // View modes (default to rendered Markdown Preview)
  let viewerMode = "preview"; // "preview" | "raw"
  let exportViewMode = "preview"; // "preview" | "raw"

  // Policies & custom rules state
  let currentPolicies = {};
  let currentRules = [];

  const $ = (id) => document.getElementById(id);

  function t() {
    return I18N[currentLang];
  }

  function showToast(msg, kind = "info") {
    const el = $("toast");
    el.textContent = msg;
    el.className = "toast" + (kind === "error" ? " toast-error" : kind === "success" ? " toast-success" : "");
    el.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => el.classList.add("hidden"), 3600);
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function isSafeUrl(url) {
    const trimmed = String(url || "").trim();
    return /^(https?:\/\/|mailto:)/i.test(trimmed);
  }

  /* =========================================================================
   * XSS-Safe Markdown Renderer (Client-Side, Zero Unsafe Raw HTML)
   *
   * Security guarantee:
   * 1. Every character of source text is HTML-escaped BEFORE any Markdown
   *    formatting transform runs, so raw `<script>`, `<img onerror=...>`, etc.
   *    are always rendered as inert text.
   * 2. Links only allow `http://`, `https://`, and `mailto:` schemes.
   * 3. Interactive span placeholders use Unicode Private Use Area sentinels
   *    and are hydrated into DOM nodes via `document.createElement` + `textContent`.
   * ========================================================================= */

  const SPAN_SENTINEL_RE = /\uE000SITRSPAN:(\d+)\uE001/g;

  function formatInlineMarkdown(escapedLine, options = {}) {
    const { highlightTokens = false } = options;
    const codeSnippets = [];

    // Protect inline code spans first so formatting inside backticks is untouched
    let out = escapedLine.replace(/`([^`\n]+)`/g, (_, code) => {
      const idx = codeSnippets.length;
      codeSnippets.push(`<code class="md-inline-code">${code}</code>`);
      return `\uE002CODE:${idx}\uE003`;
    });

    // Safe Markdown links: [label](url) (handles nested parens like javascript:alert(1))
    out = out.replace(/\[([^\]]+)\]\(([^)\s]*(?:\([^)]*\)[^)\s]*)*)\)/g, (full, label, rawUrl) => {
      const unescapedUrl = rawUrl.replace(/&amp;/g, "&");
      if (!isSafeUrl(unescapedUrl)) {
        return label;
      }
      return `<a class="md-link" href="${escapeHtml(unescapedUrl)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
    });

    // Bold + italic, bold, italic (asterisks only so underscores in [PARTY_1] stay intact), strikethrough
    out = out.replace(/\*\*\*([^*\n]+)\*\*\*/g, "<strong><em>$1</em></strong>");
    out = out.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/__([^_\n]+)__/g, "<strong>$1</strong>");
    out = out.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
    out = out.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");

    // Style redaction placeholder tokens like [PARTY_1], [AMOUNT_2] in export preview
    if (highlightTokens) {
      out = out.replace(/\[([A-Z][A-Z0-9_]*_\d+)\]/g, '<span class="md-token-chip mono">[$1]</span>');
    }

    // Restore protected inline code spans
    out = out.replace(/\uE002CODE:(\d+)\uE003/g, (_, idx) => codeSnippets[Number(idx)] || "");
    return out;
  }

  function splitTableRow(line) {
    let trimmed = line.trim();
    if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
    if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
    return trimmed.split("|").map((cell) => cell.trim());
  }

  function isTableSeparatorLine(line) {
    const trimmed = line.trim();
    if (!trimmed.includes("|")) return false;
    const cells = splitTableRow(trimmed);
    if (cells.length === 0) return false;
    return cells.every((c) => /^:?-{3,}:?$/.test(c));
  }

  function parseTableAlignments(line) {
    return splitTableRow(line).map((c) => {
      const left = c.startsWith(":");
      const right = c.endsWith(":");
      if (left && right) return "center";
      if (right) return "right";
      if (left) return "left";
      return "";
    });
  }

  function markdownToSafeHtml(markdownText, options = {}) {
    const normalized = String(markdownText || "").replace(/\r\n?/g, "\n");
    const lines = normalized.split("\n");
    const htmlParts = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      // Skip blank lines
      if (!trimmed) {
        i++;
        continue;
      }

      // Fenced code block ```
      if (/^```/.test(trimmed)) {
        const codeLines = [];
        i++;
        while (i < lines.length && !/^```/.test(lines[i].trim())) {
          codeLines.push(escapeHtml(lines[i]));
          i++;
        }
        if (i < lines.length) i++; // consume closing fence
        htmlParts.push(`<pre class="md-code-block" dir="ltr"><code>${codeLines.join("\n")}</code></pre>`);
        continue;
      }

      // Horizontal rule
      if (/^([-*_])\1{2,}$/.test(trimmed.replace(/\s+/g, ""))) {
        htmlParts.push('<hr class="md-hr" />');
        i++;
        continue;
      }

      // ATX Heading (# .. ######)
      const headingMatch = line.match(/^\s{0,3}(#{1,6})\s+(.*)$/);
      if (headingMatch) {
        const level = headingMatch[1].length;
        const content = formatInlineMarkdown(escapeHtml(headingMatch[2].replace(/\s+#+\s*$/, "")), options);
        htmlParts.push(`<h${level} class="md-heading" dir="auto">${content}</h${level}>`);
        i++;
        continue;
      }

      // GFM Table (header + separator row)
      if (line.includes("|") && i + 1 < lines.length && isTableSeparatorLine(lines[i + 1])) {
        const headers = splitTableRow(line);
        const aligns = parseTableAlignments(lines[i + 1]);
        i += 2;

        const bodyRows = [];
        while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
          bodyRows.push(splitTableRow(lines[i]));
          i++;
        }

        const ths = headers
          .map((cell, colIdx) => {
            const align = aligns[colIdx] ? ` style="text-align:${aligns[colIdx]};"` : "";
            return `<th dir="auto"${align}>${formatInlineMarkdown(escapeHtml(cell), options)}</th>`;
          })
          .join("");

        const trs = bodyRows
          .map((row) => {
            const colCount = Math.max(headers.length, row.length);
            const tds = [];
            for (let c = 0; c < colCount; c++) {
              const cell = row[c] ?? "";
              const align = aligns[c] ? ` style="text-align:${aligns[c]};"` : "";
              tds.push(`<td dir="auto"${align}>${formatInlineMarkdown(escapeHtml(cell), options)}</td>`);
            }
            return `<tr>${tds.join("")}</tr>`;
          })
          .join("");

        htmlParts.push(
          `<div class="md-table-wrap"><table class="md-table"><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div>`
        );
        continue;
      }

      // Blockquote
      if (/^\s*>\s?/.test(line)) {
        const quoteLines = [];
        while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
          quoteLines.push(formatInlineMarkdown(escapeHtml(lines[i].replace(/^\s*>\s?/, "")), options));
          i++;
        }
        htmlParts.push(`<blockquote class="md-quote" dir="auto">${quoteLines.join("<br />")}</blockquote>`);
        continue;
      }

      // Unordered list
      if (/^\s*[-*+]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
          const itemText = lines[i].replace(/^\s*[-*+]\s+/, "");
          items.push(`<li dir="auto">${formatInlineMarkdown(escapeHtml(itemText), options)}</li>`);
          i++;
        }
        htmlParts.push(`<ul class="md-list" dir="auto">${items.join("")}</ul>`);
        continue;
      }

      // Ordered list
      if (/^\s*\d+[.)]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
          const itemText = lines[i].replace(/^\s*\d+[.)]\s+/, "");
          items.push(`<li dir="auto">${formatInlineMarkdown(escapeHtml(itemText), options)}</li>`);
          i++;
        }
        htmlParts.push(`<ol class="md-list" dir="auto">${items.join("")}</ol>`);
        continue;
      }

      // Paragraph (collect consecutive non-block lines)
      const paraLines = [];
      while (i < lines.length) {
        const cur = lines[i];
        const curTrim = cur.trim();
        if (
          !curTrim ||
          /^```/.test(curTrim) ||
          /^\s{0,3}#{1,6}\s+/.test(cur) ||
          /^\s*>\s?/.test(cur) ||
          /^\s*[-*+]\s+/.test(cur) ||
          /^\s*\d+[.)]\s+/.test(cur) ||
          /^([-*_])\1{2,}$/.test(curTrim.replace(/\s+/g, "")) ||
          (cur.includes("|") && i + 1 < lines.length && isTableSeparatorLine(lines[i + 1]))
        ) {
          break;
        }
        paraLines.push(formatInlineMarkdown(escapeHtml(cur), options));
        i++;
      }
      if (paraLines.length > 0) {
        htmlParts.push(`<p class="md-p" dir="auto">${paraLines.join("<br />")}</p>`);
      }
    }

    return `<div class="md-doc">${htmlParts.join("\n")}</div>`;
  }

  function createInteractiveSpanElement(span, displayText, isContinuation = false) {
    const d = effectiveDecision(span);
    const ent = effectiveEntity(span);
    const el = document.createElement("span");
    el.className = `span-mark span-${d.toLowerCase()}` + (span.resolved ? " span-resolved" : "");
    el.dataset.spanId = span.id;
    el.dataset.charStart = String(span.start);
    el.title = `${ent} · ${d} · ${(span.confidence * 100).toFixed(0)}%`;
    el.textContent = displayText;

    if (!isContinuation) {
      const tag = document.createElement("span");
      tag.className = "span-tag";
      tag.textContent = `[${ent}]`;
      tag.setAttribute("contenteditable", "false");
      el.appendChild(tag);
    }

    el.addEventListener("click", (ev) => {
      ev.stopPropagation();
      openSpanPopover(span, el);
    });
    return el;
  }

  function renderInteractiveMarkdownPreview(viewer, raw, spans) {
    const sentinelRecords = [];
    let cursor = 0;
    let substituted = "";

    for (const span of spans) {
      if (span.start < cursor) continue;
      if (span.start > raw.length) break;
      const end = Math.min(span.end, raw.length);
      if (span.start > cursor) {
        substituted += raw.slice(cursor, span.start);
      }

      const spanSlice = raw.slice(span.start, end);
      // Preserve line breaks inside multiline spans so block Markdown structure stays intact
      if (spanSlice.includes("\n")) {
        const parts = spanSlice.split("\n");
        substituted += parts
          .map((part, partIdx) => {
            if (!part) return "";
            const idx = sentinelRecords.length;
            sentinelRecords.push({ span, text: part, isContinuation: partIdx > 0 });
            return `\uE000SITRSPAN:${idx}\uE001`;
          })
          .join("\n");
      } else {
        const idx = sentinelRecords.length;
        sentinelRecords.push({ span, text: spanSlice, isContinuation: false });
        substituted += `\uE000SITRSPAN:${idx}\uE001`;
      }
      cursor = end;
    }

    if (cursor < raw.length) {
      substituted += raw.slice(cursor);
    }

    // Render sanitized HTML via DOMParser, then hydrate sentinel text nodes into real interactive DOM spans
    const safeHtml = markdownToSafeHtml(substituted, { highlightTokens: false });
    const tpl = document.createElement("template");
    tpl.innerHTML = safeHtml;

    const walker = document.createTreeWalker(tpl.content, NodeFilter.SHOW_TEXT);
    const textNodes = [];
    let node;
    while ((node = walker.nextNode())) {
      if (node.nodeValue && node.nodeValue.includes("\uE000SITRSPAN:")) {
        textNodes.push(node);
      }
    }

    for (const textNode of textNodes) {
      const value = textNode.nodeValue;
      const frag = document.createDocumentFragment();
      let lastIdx = 0;
      SPAN_SENTINEL_RE.lastIndex = 0;
      let match;
      while ((match = SPAN_SENTINEL_RE.exec(value)) !== null) {
        if (match.index > lastIdx) {
          frag.appendChild(document.createTextNode(value.slice(lastIdx, match.index)));
        }
        const rec = sentinelRecords[Number(match[1])];
        if (rec) {
          frag.appendChild(createInteractiveSpanElement(rec.span, rec.text, rec.isContinuation));
        }
        lastIdx = match.index + match[0].length;
      }
      if (lastIdx < value.length) {
        frag.appendChild(document.createTextNode(value.slice(lastIdx)));
      }
      textNode.parentNode.replaceChild(frag, textNode);
    }

    viewer.appendChild(tpl.content);
  }

  /* =========================================================================
   * Entity Types, Badges & Language
   * ========================================================================= */

  function populateEntitySelect(selectEl, selectedValue = "SECRET") {
    if (!selectEl) return;
    const labels = t().entityLabels;
    selectEl.innerHTML = "";
    for (const type of ENTITY_TYPES) {
      const opt = document.createElement("option");
      opt.value = type;
      opt.textContent = labels[type] || type;
      if (type === selectedValue) opt.selected = true;
      selectEl.appendChild(opt);
    }
  }

  function renderConfigBadges() {
    if (!lastConfig) return;
    $("badgeOcr").textContent = `OCR: ${lastConfig.ocr_backend}`;
    $("badgeDetectors").textContent = `Detectors: ${lastConfig.detector_backends.join(", ")}`;
    $("badgeDecision").textContent = `Decision: ${lastConfig.decision_backend}`;
    const rl = lastConfig.review_log || {};
    const badge = $("badgeReviewLog");
    if (rl.enabled && rl.mode !== "off") {
      badge.textContent = t().reviewLogOn(rl.mode);
      badge.className = "badge badge-log-on";
    } else {
      badge.textContent = t().reviewLogOff;
      badge.className = "badge badge-log-off";
    }
  }

  function updateNavCountBadges() {
    const pCount = Object.keys(currentPolicies || {}).length;
    const pBadge = $("policiesCountBadge");
    if (pBadge) {
      pBadge.textContent = String(pCount);
      pBadge.classList.toggle("hidden", pCount === 0);
    }

    const rCount = (currentRules || []).filter((r) => r.enabled !== false).length;
    const rBadge = $("rulesCountBadge");
    if (rBadge) {
      rBadge.textContent = String(rCount);
      rBadge.classList.toggle("hidden", rCount === 0);
    }
  }

  function syncReanalyzeButtons() {
    const hasDoc = Boolean(currentDoc);
    const topBtn = $("btnReanalyzeTop");
    if (topBtn) topBtn.classList.toggle("hidden", !hasDoc);
    const pBtn = $("btnReanalyzeFromPolicies");
    if (pBtn) pBtn.disabled = !hasDoc;
    const rBtn = $("btnReanalyzeFromRules");
    if (rBtn) rBtn.disabled = !hasDoc;
  }

  function applyLanguage(lang) {
    currentLang = lang === "ar" ? "ar" : "en";
    localStorage.setItem("sitr_lang", currentLang);

    const dict = t();
    document.documentElement.lang = currentLang;
    document.documentElement.dir = currentLang === "ar" ? "rtl" : "ltr";
    document.title = dict.pageTitle;
    $("brandMark").textContent = dict.brandMark;
    $("btnLangToggle").textContent = dict.langToggleLabel;

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.dataset.i18n;
      if (typeof dict[key] === "string") el.textContent = dict[key];
    });
    document.querySelectorAll("[data-i18n-html]").forEach((el) => {
      const key = el.dataset.i18nHtml;
      if (typeof dict[key] === "string") el.innerHTML = dict[key];
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const key = el.dataset.i18nPlaceholder;
      if (typeof dict[key] === "string") el.placeholder = dict[key];
    });
    document.querySelectorAll("[data-i18n-aria-label]").forEach((el) => {
      const key = el.dataset.i18nAriaLabel;
      if (typeof dict[key] === "string") el.setAttribute("aria-label", dict[key]);
    });
    document.querySelectorAll("[data-i18n-title]").forEach((el) => {
      const key = el.dataset.i18nTitle;
      if (typeof dict[key] === "string") el.setAttribute("title", dict[key]);
    });

    const manualSel = $("manualEntitySelect");
    populateEntitySelect(manualSel, manualSel.value || "SECRET");
    const policySel = $("policyLabelSelect");
    populateEntitySelect(policySel, policySel.value || "DATE");
    const ruleLabelSel = $("ruleLabelSelect");
    populateEntitySelect(ruleLabelSel, ruleLabelSel.value || "CUSTOM");

    renderConfigBadges();
    if (currentDoc) {
      $("docMeta").textContent = dict.docMeta(currentDoc);
    }
    updateSummaryAndGate();
    updateFilterUI();
    renderReviewTable();
    renderPoliciesList();
    renderRulesList();
    if (lastExport) {
      renderExportOutput(false);
    }
    if (activeSpanId && currentDoc) {
      const span = currentDoc.spans.find((s) => s.id === activeSpanId);
      if (span) {
        updatePopoverLabels(span);
      }
    }
    if (!$("statsDrawer").classList.contains("hidden")) {
      refreshStats();
    }
  }

  function effectiveDecision(span) {
    return span.human_decision || span.decision;
  }

  function effectiveEntity(span) {
    return span.human_entity_type || span.entity_type;
  }

  function normalizeArabicValue(text) {
    return (text || "")
      .normalize("NFC")
      .replace(/[\u064B-\u065F\u0670\u0640]/g, "")
      .replace(/[\u0622\u0623\u0625\u0671]/g, "\u0627")
      .replace(/\u0649/g, "\u064A")
      .replace(/\u0629/g, "\u0647")
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();
  }

  function computePlannedTokens(doc) {
    const tokenBySpanId = new Map();
    if (!doc || !Array.isArray(doc.spans)) return tokenBySpanId;
    const raw = doc.raw_markdown || "";

    const redactSpans = doc.spans
      .filter(
        (s) =>
          effectiveDecision(s) === "REDACT" &&
          s.start >= 0 &&
          s.start < s.end &&
          s.end <= raw.length
      )
      .sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start));

    const nonOverlapping = [];
    for (const span of redactSpans) {
      if (nonOverlapping.length > 0 && span.start < nonOverlapping[nonOverlapping.length - 1].end) {
        const prev = nonOverlapping[nonOverlapping.length - 1];
        const spanScore = span.confidence !== prev.confidence
          ? span.confidence > prev.confidence
          : (span.end - span.start) > (prev.end - prev.start);
        if (spanScore) {
          nonOverlapping[nonOverlapping.length - 1] = span;
        }
        continue;
      }
      nonOverlapping.push(span);
    }

    const counters = new Map();
    const valueToToken = new Map();

    for (const span of nonOverlapping) {
      const effType = effectiveEntity(span);
      const prefix = TOKEN_PREFIX[effType] || "REDACTED";
      const rawText = raw.slice(span.start, span.end);
      const key = `${prefix}::${normalizeArabicValue(rawText)}`;
      let token = valueToToken.get(key);
      if (!token) {
        const idx = (counters.get(prefix) || 0) + 1;
        counters.set(prefix, idx);
        token = `[${prefix}_${idx}]`;
        valueToToken.set(key, token);
      }
      tokenBySpanId.set(span.id, token);
    }

    return tokenBySpanId;
  }

  function spanMatchesFilter(span, filter) {
    if (filter === "ALL") return true;
    if (filter === "REVIEW") return span.decision === "REVIEW" && !span.resolved;
    if (filter === "REDACT") return effectiveDecision(span) === "REDACT";
    if (filter === "KEEP") return effectiveDecision(span) === "KEEP";
    return true;
  }

  function setActiveFilter(filter) {
    const valid = ["ALL", "REDACT", "REVIEW", "KEEP"];
    const next = valid.includes(filter) ? filter : "ALL";
    if (next !== "ALL" && activeFilter === next) {
      activeFilter = "ALL";
    } else {
      activeFilter = next;
    }
    updateFilterUI();
    applyViewerDimming();
    renderReviewTable();
  }

  function updateFilterUI() {
    const dict = t();
    document.querySelectorAll(".stats-strip .stat-box[data-filter]").forEach((card) => {
      const f = card.dataset.filter || "ALL";
      const isActive = f === activeFilter;
      card.classList.toggle("active", isActive);
      card.setAttribute("aria-pressed", isActive ? "true" : "false");
    });

    const pill = $("reviewFilterPill");
    if (!pill) return;
    const labelMap = {
      ALL: dict.filterAll,
      REDACT: dict.filterRedact,
      REVIEW: dict.filterReview,
      KEEP: dict.filterKeep,
    };
    pill.textContent = labelMap[activeFilter] || dict.filterAll;
    pill.className = `filter-pill filter-pill-${activeFilter.toLowerCase()}`;
  }

  function applyViewerDimming() {
    const viewer = $("contractViewer");
    if (!viewer || !currentDoc) return;
    const spanMap = new Map(currentDoc.spans.map((s) => [s.id, s]));
    viewer.querySelectorAll(".span-mark").forEach((el) => {
      const span = spanMap.get(el.dataset.spanId);
      if (!span || activeFilter === "ALL") {
        el.classList.remove("span-dimmed");
        return;
      }
      el.classList.toggle("span-dimmed", !spanMatchesFilter(span, activeFilter));
    });
  }

  function scrollAndPulseSpan(spanId, openPop = false) {
    if (!currentDoc) return false;
    const span = currentDoc.spans.find((s) => s.id === spanId);
    if (!span) return false;
    const el = $("contractViewer").querySelector(`[data-span-id="${CSS.escape(spanId)}"]`);
    if (!el) return false;

    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.remove("span-pulse");
    void el.offsetWidth;
    el.classList.add("span-pulse");
    setTimeout(() => el.classList.remove("span-pulse"), 1200);

    document.querySelectorAll(".review-row-active").forEach((r) => r.classList.remove("review-row-active"));
    const row = $("reviewTableBody")?.querySelector(`[data-row-span-id="${CSS.escape(spanId)}"]`);
    if (row) {
      row.classList.add("review-row-active");
    }

    if (openPop) {
      suppressNextOutsideClose = true;
      setTimeout(() => {
        openSpanPopover(span, el);
        suppressNextOutsideClose = false;
      }, 180);
    }
    return true;
  }

  function jumpToNextPendingReview() {
    const dict = t();
    if (!currentDoc) {
      showToast(dict.gateWaiting, "info");
      return;
    }
    const pending = [...currentDoc.spans]
      .filter((s) => s.decision === "REVIEW" && !s.resolved)
      .sort((a, b) => a.start - b.start);

    if (pending.length === 0) {
      showToast(dict.toastNoPendingReview, "success");
      return;
    }

    reviewJumpCursor = (reviewJumpCursor + 1) % pending.length;
    const target = pending[reviewJumpCursor];
    scrollAndPulseSpan(target.id, true);
  }

  function renderReviewTable() {
    const tbody = $("reviewTableBody");
    if (!tbody) return;
    const dict = t();
    tbody.innerHTML = "";

    if (!currentDoc) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 3;
      td.className = "review-empty-cell";
      td.textContent = dict.reviewEmptyNoDoc;
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    const tokenBySpanId = computePlannedTokens(currentDoc);
    const q = normalizeArabicValue(reviewSearchQuery);

    const filtered = [...currentDoc.spans]
      .sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start))
      .filter((span) => {
        if (!spanMatchesFilter(span, activeFilter)) return false;
        if (!q) return true;
        const ent = effectiveEntity(span);
        const entLabel = dict.entityLabels[ent] || ent;
        const planned = tokenBySpanId.get(span.id) || "";
        const haystack = normalizeArabicValue(`${span.text} ${ent} ${entLabel} ${planned}`);
        return haystack.includes(q);
      });

    if (filtered.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 3;
      td.className = "review-empty-cell";
      td.textContent = dict.reviewEmptyFiltered;
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    const frag = document.createDocumentFragment();
    for (const span of filtered) {
      const tr = document.createElement("tr");
      tr.className = "review-row" + (span.id === activeSpanId ? " review-row-active" : "");
      tr.dataset.rowSpanId = span.id;

      const d = effectiveDecision(span);
      const ent = effectiveEntity(span);
      const planned = tokenBySpanId.get(span.id);

      const tdText = document.createElement("td");
      const textDiv = document.createElement("div");
      textDiv.className = "review-text-orig";
      textDiv.setAttribute("dir", "auto");
      textDiv.textContent = span.text;
      tdText.appendChild(textDiv);

      if (d === "REDACT" && planned) {
        const tok = document.createElement("span");
        tok.className = "review-token-preview mono";
        tok.textContent = planned;
        tdText.appendChild(tok);
      } else {
        const none = document.createElement("span");
        none.className = "review-token-none";
        none.textContent = dict.tokenPreviewNone;
        tdText.appendChild(none);
      }

      const tdMeta = document.createElement("td");
      const entDiv = document.createElement("div");
      entDiv.className = "review-entity-name";
      entDiv.textContent = ent;
      const badge = document.createElement("span");
      badge.className = `status-badge status-badge-${d.toLowerCase()}`;
      badge.textContent = span.resolved ? `${d} ✓` : d;
      tdMeta.appendChild(entDiv);
      tdMeta.appendChild(badge);

      const tdAct = document.createElement("td");
      const actWrap = document.createElement("div");
      actWrap.className = "review-actions";

      const btnR = document.createElement("button");
      btnR.type = "button";
      btnR.className = "btn btn-redact btn-xs";
      btnR.textContent = dict.actionRedactShort;
      btnR.disabled = d === "REDACT" && span.resolved;
      btnR.addEventListener("click", (ev) => {
        ev.stopPropagation();
        submitReview("REDACT", ent, span.id);
      });

      const btnK = document.createElement("button");
      btnK.type = "button";
      btnK.className = "btn btn-keep btn-xs";
      btnK.textContent = dict.actionKeepShort;
      btnK.disabled = d === "KEEP" && span.resolved;
      btnK.addEventListener("click", (ev) => {
        ev.stopPropagation();
        submitReview("KEEP", ent, span.id);
      });

      actWrap.appendChild(btnR);
      actWrap.appendChild(btnK);
      tdAct.appendChild(actWrap);

      tr.appendChild(tdText);
      tr.appendChild(tdMeta);
      tr.appendChild(tdAct);

      tr.addEventListener("click", (ev) => {
        ev.stopPropagation();
        scrollAndPulseSpan(span.id, false);
      });

      frag.appendChild(tr);
    }

    tbody.appendChild(frag);
  }

  /* =========================================================================
   * Config, Policies & Custom Rules API Integration
   * ========================================================================= */

  async function loadConfig() {
    try {
      const res = await fetch("/api/config");
      if (!res.ok) return;
      lastConfig = await res.json();
      renderConfigBadges();
    } catch (err) {
      console.error("Failed to load config:", err);
    }
  }

  async function loadPolicies() {
    try {
      const res = await fetch("/api/policies");
      if (!res.ok) return;
      const data = await res.json();
      currentPolicies = data.policies || {};
      if (Array.isArray(data.available_labels) && data.available_labels.length > 0) {
        const merged = new Set([...ENTITY_TYPES, ...data.available_labels]);
        ENTITY_TYPES = Array.from(merged);
        populateEntitySelect($("manualEntitySelect"), $("manualEntitySelect")?.value || "SECRET");
        populateEntitySelect($("policyLabelSelect"), $("policyLabelSelect")?.value || "DATE");
        populateEntitySelect($("ruleLabelSelect"), $("ruleLabelSelect")?.value || "CUSTOM");
      }
      updateNavCountBadges();
      renderPoliciesList();
    } catch (err) {
      console.error("Failed to load policies:", err);
    }
  }

  async function savePolicy(label, decision) {
    try {
      const res = await fetch(`/api/policies/${encodeURIComponent(label)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastPolicyFailed, "error");
        return;
      }
      const data = await res.json();
      currentPolicies = data.policies || {};
      updateNavCountBadges();
      renderPoliciesList();
      showToast(t().toastPolicySaved(label, decision), "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  async function deletePolicy(label) {
    try {
      const res = await fetch(`/api/policies/${encodeURIComponent(label)}`, { method: "DELETE" });
      if (!res.ok) {
        showToast(t().toastPolicyFailed, "error");
        return;
      }
      const data = await res.json();
      currentPolicies = data.policies || {};
      updateNavCountBadges();
      renderPoliciesList();
      showToast(t().toastPolicyDeleted(label), "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  async function resetAllPolicies() {
    try {
      const res = await fetch("/api/policies", { method: "DELETE" });
      if (!res.ok) {
        showToast(t().toastPolicyFailed, "error");
        return;
      }
      const data = await res.json();
      currentPolicies = data.policies || {};
      updateNavCountBadges();
      renderPoliciesList();
      showToast(t().toastPoliciesReset, "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  function renderPoliciesList() {
    const container = $("policiesList");
    if (!container) return;
    const dict = t();
    container.innerHTML = "";
    const entries = Object.entries(currentPolicies || {}).sort(([a], [b]) => a.localeCompare(b));

    if (entries.length === 0) {
      const empty = document.createElement("div");
      empty.className = "drawer-empty";
      empty.textContent = dict.policiesEmpty;
      container.appendChild(empty);
      return;
    }

    for (const [label, decision] of entries) {
      const row = document.createElement("div");
      row.className = "policy-item";

      const left = document.createElement("div");
      const labelEl = document.createElement("div");
      labelEl.className = "policy-item-label";
      labelEl.textContent = label;
      const subEl = document.createElement("div");
      subEl.className = "hint";
      subEl.style.margin = "0";
      subEl.textContent = dict.entityLabels[label] || label;
      left.appendChild(labelEl);
      left.appendChild(subEl);

      const controls = document.createElement("div");
      controls.className = "policy-item-controls";

      const sel = document.createElement("select");
      for (const optVal of ["REDACT", "KEEP", "REVIEW"]) {
        const opt = document.createElement("option");
        opt.value = optVal;
        opt.textContent = optVal;
        if (optVal === decision) opt.selected = true;
        sel.appendChild(opt);
      }
      sel.addEventListener("change", () => savePolicy(label, sel.value));

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "close-btn";
      delBtn.setAttribute("aria-label", dict.btnDeleteShort);
      delBtn.textContent = "×";
      delBtn.addEventListener("click", () => deletePolicy(label));

      controls.appendChild(sel);
      controls.appendChild(delBtn);

      row.appendChild(left);
      row.appendChild(controls);
      container.appendChild(row);
    }
  }

  async function loadRules() {
    try {
      const res = await fetch("/api/rules");
      if (!res.ok) return;
      const data = await res.json();
      currentRules = Array.isArray(data.rules) ? data.rules : [];
      updateNavCountBadges();
      renderRulesList();
    } catch (err) {
      console.error("Failed to load rules:", err);
    }
  }

  async function addCustomRule(payload) {
    try {
      const res = await fetch("/api/rules", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastRuleFailed, "error");
        return false;
      }
      const data = await res.json();
      currentRules = Array.isArray(data.rules) ? data.rules : currentRules;
      updateNavCountBadges();
      renderRulesList();
      showToast(t().toastRuleAdded(payload.name), "success");
      return true;
    } catch (err) {
      showToast(t().toastServerError, "error");
      return false;
    }
  }

  async function toggleCustomRule(ruleId, enabled) {
    try {
      const res = await fetch(`/api/rules/${encodeURIComponent(ruleId)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled }),
      });
      if (!res.ok) {
        showToast(t().toastRuleFailed, "error");
        return;
      }
      const data = await res.json();
      currentRules = Array.isArray(data.rules) ? data.rules : currentRules;
      updateNavCountBadges();
      renderRulesList();
      showToast(t().toastRuleUpdated, "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  async function deleteCustomRule(ruleId) {
    try {
      const res = await fetch(`/api/rules/${encodeURIComponent(ruleId)}`, { method: "DELETE" });
      if (!res.ok) {
        showToast(t().toastRuleFailed, "error");
        return;
      }
      const data = await res.json();
      currentRules = Array.isArray(data.rules) ? data.rules : currentRules;
      updateNavCountBadges();
      renderRulesList();
      showToast(t().toastRuleDeleted, "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  async function importRulesFile(file, mode) {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("mode", mode);
    try {
      const res = await fetch("/api/rules/import", { method: "POST", body: fd });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastRulesImportFailed, "error");
        return;
      }
      const data = await res.json();
      currentRules = Array.isArray(data.rules) ? data.rules : currentRules;
      updateNavCountBadges();
      renderRulesList();
      showToast(t().toastRulesImported(data.imported_count ?? 0, data.mode || mode), "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  function renderRulesList() {
    const container = $("rulesList");
    const countSummary = $("rulesCountSummary");
    if (!container) return;
    const dict = t();
    container.innerHTML = "";
    if (countSummary) countSummary.textContent = String(currentRules.length);

    if (currentRules.length === 0) {
      const empty = document.createElement("div");
      empty.className = "drawer-empty";
      empty.textContent = dict.rulesEmpty;
      container.appendChild(empty);
      return;
    }

    for (const rule of currentRules) {
      const card = document.createElement("div");
      card.className = "rule-card" + (rule.enabled === false ? " rule-disabled" : "");

      const top = document.createElement("div");
      top.className = "rule-card-top";

      const nameEl = document.createElement("div");
      nameEl.className = "rule-card-name";
      nameEl.setAttribute("dir", "auto");
      nameEl.textContent = rule.name || rule.id;

      const actions = document.createElement("div");
      actions.className = "rule-card-actions";

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn btn-secondary btn-xs";
      toggleBtn.textContent = rule.enabled === false ? dict.ruleDisabledLabel : dict.ruleEnabledLabel;
      toggleBtn.addEventListener("click", () => toggleCustomRule(rule.id, rule.enabled === false));

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-outline-redact btn-xs";
      delBtn.textContent = dict.btnDeleteShort;
      delBtn.addEventListener("click", () => deleteCustomRule(rule.id));

      actions.appendChild(toggleBtn);
      actions.appendChild(delBtn);

      top.appendChild(nameEl);
      top.appendChild(actions);

      const patternEl = document.createElement("div");
      patternEl.className = "rule-card-pattern mono";
      patternEl.textContent = rule.pattern;

      const meta = document.createElement("div");
      meta.className = "rule-card-meta";

      const matchPill = document.createElement("span");
      matchPill.className = "rule-pill";
      matchPill.textContent = String(rule.match_type || "contains").toUpperCase();

      const labelPill = document.createElement("span");
      labelPill.className = "rule-pill";
      labelPill.textContent = rule.label || "CUSTOM";

      const actionBadge = document.createElement("span");
      const act = String(rule.action || "REDACT");
      actionBadge.className = `status-badge status-badge-${act.toLowerCase()}`;
      actionBadge.textContent = act;

      meta.appendChild(matchPill);
      meta.appendChild(labelPill);
      meta.appendChild(actionBadge);

      if (rule.case_sensitive) {
        const csPill = document.createElement("span");
        csPill.className = "rule-pill";
        csPill.textContent = dict.ruleCaseSensitiveBadge;
        meta.appendChild(csPill);
      }

      card.appendChild(top);
      card.appendChild(patternEl);
      card.appendChild(meta);
      container.appendChild(card);
    }
  }

  async function reanalyzeActiveDocument() {
    if (!currentDoc) return;
    showToast(t().toastReanalyzing);
    try {
      const res = await fetch(
        `/api/documents/${encodeURIComponent(currentDoc.doc_id)}/reanalyze`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ preserve_manual_spans: true }),
        }
      );
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastReanalyzeFailed, "error");
        return;
      }
      currentDoc = await res.json();
      lastExport = null;
      reviewJumpCursor = -1;
      $("exportCard").classList.add("hidden");
      closePopover();
      renderDocument();
      showToast(t().toastReanalyzeDone(currentDoc.spans.length), "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  /* =========================================================================
   * Document Rendering (Preview & Raw MD) + Interactive Review
   * ========================================================================= */

  function updateSummaryAndGate() {
    const dict = t();
    syncReanalyzeButtons();

    if (!currentDoc) {
      $("statTotal").textContent = "0";
      $("statRedact").textContent = "0";
      $("statReview").textContent = "0";
      $("statKeep").textContent = "0";
      $("gatePill").textContent = dict.gateLocked;
      $("gatePill").className = "gate-pill gate-locked";
      $("gateMessage").textContent = dict.gateWaiting;
      $("btnExport").disabled = true;
      return;
    }

    let redactCount = 0;
    let keepCount = 0;
    let unresolvedReview = 0;

    for (const s of currentDoc.spans) {
      const d = effectiveDecision(s);
      if (d === "REDACT") redactCount++;
      else if (d === "KEEP") keepCount++;
      if (s.decision === "REVIEW" && !s.resolved) unresolvedReview++;
    }

    $("statTotal").textContent = String(currentDoc.spans.length);
    $("statRedact").textContent = String(redactCount);
    $("statReview").textContent = String(unresolvedReview);
    $("statKeep").textContent = String(keepCount);

    const gatePill = $("gatePill");
    const gateMsg = $("gateMessage");
    const btnExport = $("btnExport");

    if (unresolvedReview > 0) {
      gatePill.textContent = dict.gateLocked;
      gatePill.className = "gate-pill gate-locked";
      gateMsg.textContent = dict.gatePending(unresolvedReview);
      btnExport.disabled = true;
    } else {
      gatePill.textContent = dict.gateOpen;
      gatePill.className = "gate-pill gate-open";
      gateMsg.textContent = dict.gateOpenMsg;
      btnExport.disabled = false;
    }
  }

  function setViewerMode(mode) {
    viewerMode = mode === "raw" ? "raw" : "preview";
    const btnPrev = $("btnViewerPreview");
    const btnRaw = $("btnViewerRaw");
    if (btnPrev && btnRaw) {
      btnPrev.classList.toggle("active", viewerMode === "preview");
      btnPrev.setAttribute("aria-pressed", viewerMode === "preview" ? "true" : "false");
      btnRaw.classList.toggle("active", viewerMode === "raw");
      btnRaw.setAttribute("aria-pressed", viewerMode === "raw" ? "true" : "false");
    }
    const viewer = $("contractViewer");
    if (viewer) {
      viewer.classList.toggle("viewer-preview", viewerMode === "preview");
      viewer.classList.toggle("viewer-raw", viewerMode === "raw");
    }
    if (currentDoc) {
      renderDocument();
    }
  }

  function renderDocument() {
    if (!currentDoc) return;
    $("docMeta").textContent = t().docMeta(currentDoc);

    const viewer = $("contractViewer");
    viewer.innerHTML = "";
    viewer.classList.toggle("viewer-preview", viewerMode === "preview");
    viewer.classList.toggle("viewer-raw", viewerMode === "raw");

    const raw = currentDoc.raw_markdown || "";
    const spans = [...currentDoc.spans].sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start));

    if (viewerMode === "preview") {
      renderInteractiveMarkdownPreview(viewer, raw, spans);
    } else {
      let cursor = 0;
      const frag = document.createDocumentFragment();

      for (const span of spans) {
        if (span.start < cursor) continue;
        if (span.start > raw.length) break;
        const end = Math.min(span.end, raw.length);
        if (span.start > cursor) {
          const plain = document.createElement("span");
          plain.dataset.charStart = String(cursor);
          plain.textContent = raw.slice(cursor, span.start);
          frag.appendChild(plain);
        }

        frag.appendChild(createInteractiveSpanElement(span, raw.slice(span.start, end), false));
        cursor = end;
      }

      if (cursor < raw.length) {
        const tail = document.createElement("span");
        tail.dataset.charStart = String(cursor);
        tail.textContent = raw.slice(cursor);
        frag.appendChild(tail);
      }

      viewer.appendChild(frag);
    }

    updateSummaryAndGate();
    applyViewerDimming();
    renderReviewTable();
  }

  function updatePopoverLabels(span) {
    const dict = t();
    const ent = effectiveEntity(span);
    $("popTitle").textContent = dict.popTitle(span.id);
    $("popEntity").textContent = dict.entityLabels[ent] || ent;
    populateEntitySelect($("popEntitySelect"), $("popEntitySelect").value || ent);

    const policyBadge = $("popPolicyBadge");
    const activePolicy = currentPolicies[ent];
    if (policyBadge) {
      if (activePolicy) {
        policyBadge.textContent = dict.activePolicyNote(ent, activePolicy);
        policyBadge.classList.remove("hidden");
      } else {
        policyBadge.classList.add("hidden");
      }
    }

    $("popBtnBulkRedact").textContent = dict.bulkRedactLabel(ent);
    $("popBtnBulkKeep").textContent = dict.bulkKeepLabel(ent);
    $("popBtnAlwaysRedact").textContent = dict.alwaysRedactLabel(ent);
    $("popBtnAlwaysKeep").textContent = dict.alwaysKeepLabel(ent);
  }

  function openSpanPopover(span, anchorEl) {
    activeSpanId = span.id;
    $("manualToolbar").classList.add("hidden");

    const ent = effectiveEntity(span);
    $("popText").textContent = span.text;
    $("popSource").textContent = span.source;
    $("popConfidence").textContent = `${(span.confidence * 100).toFixed(1)}%`;
    $("popModelDecision").textContent = span.decision;
    $("popReason").textContent = span.reason || "—";
    populateEntitySelect($("popEntitySelect"), ent);
    updatePopoverLabels(span);

    const pop = $("spanPopover");
    pop.classList.remove("hidden");

    const rect = anchorEl.getBoundingClientRect();
    const popRect = pop.getBoundingClientRect();
    let top = rect.bottom + 8;
    if (top + popRect.height > window.innerHeight - 70) {
      top = Math.max(12, rect.top - popRect.height - 8);
    }
    let left = Math.min(rect.left, window.innerWidth - popRect.width - 16);
    left = Math.max(12, left);
    pop.style.top = `${top}px`;
    pop.style.left = `${left}px`;
  }

  function closePopover() {
    $("spanPopover").classList.add("hidden");
    activeSpanId = null;
  }

  async function submitReview(humanDecision, humanEntityType = null, targetSpanId = null) {
    const spanId = targetSpanId || activeSpanId;
    if (!currentDoc || !spanId) return;
    try {
      const res = await fetch(
        `/api/documents/${encodeURIComponent(currentDoc.doc_id)}/spans/${encodeURIComponent(spanId)}/review`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            human_decision: humanDecision,
            human_entity_type: humanEntityType,
          }),
        }
      );
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastReviewFailed, "error");
        return;
      }
      const data = await res.json();
      currentDoc = data.document;
      if (spanId === activeSpanId) {
        closePopover();
      }
      renderDocument();
      showToast(t().toastReviewSaved, "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  async function submitBulkDecision(decision, saveAsPolicy) {
    if (!currentDoc || !activeSpanId) return;
    const span = currentDoc.spans.find((s) => s.id === activeSpanId);
    if (!span) return;
    const label = $("popEntitySelect").value || effectiveEntity(span);
    try {
      const res = await fetch(
        `/api/documents/${encodeURIComponent(currentDoc.doc_id)}/bulk-decision`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            label,
            decision,
            save_as_policy: Boolean(saveAsPolicy),
          }),
        }
      );
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastBulkFailed, "error");
        return;
      }
      const data = await res.json();
      currentDoc = data.document;
      if (data.policies) {
        currentPolicies = data.policies;
        updateNavCountBadges();
        renderPoliciesList();
      }
      closePopover();
      renderDocument();
      showToast(
        t().toastBulkDone(data.updated_count ?? 0, data.label || label, data.decision || decision, data.policy_saved),
        "success"
      );
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  function computeRawOffset(node, offset) {
    if (!node) return null;
    const host = node.nodeType === Node.TEXT_NODE ? node.parentElement : node;
    if (!host) return null;
    if (host.classList && host.classList.contains("span-tag")) return null;
    const charStartAttr = host.dataset && host.dataset.charStart;
    if (charStartAttr === undefined) return null;
    const base = parseInt(charStartAttr, 10);
    if (Number.isNaN(base)) return null;
    return base + offset;
  }

  function locateSelectionInRawMarkdown(range) {
    const raw = currentDoc?.raw_markdown || "";
    const selectedText = range.toString();
    if (!selectedText || !selectedText.trim()) return null;

    // Exact offset path in Raw MD mode
    const s = computeRawOffset(range.startContainer, range.startOffset);
    const e = computeRawOffset(range.endContainer, range.endOffset);
    if (s !== null && e !== null && s !== e) {
      const start = Math.min(s, e);
      const end = Math.max(s, e);
      return { start, end, text: raw.slice(start, end) };
    }

    // Preview mode fallback: locate selected text inside raw_markdown
    const trimmed = selectedText.trim();
    const idx = raw.indexOf(trimmed);
    if (idx === -1) return null;
    return { start: idx, end: idx + trimmed.length, text: trimmed };
  }

  function handleTextSelection() {
    if (!currentDoc) return;
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) {
      $("manualToolbar").classList.add("hidden");
      pendingSelection = null;
      return;
    }
    const range = sel.getRangeAt(0);
    const viewer = $("contractViewer");
    if (!viewer.contains(range.startContainer) || !viewer.contains(range.endContainer)) {
      return;
    }
    const located = locateSelectionInRawMarkdown(range);
    if (!located || !located.text.trim()) return;

    pendingSelection = located;
    closePopover();

    const tb = $("manualToolbar");
    tb.classList.remove("hidden");
    const rect = range.getBoundingClientRect();
    let top = rect.top - tb.offsetHeight - 10;
    if (top < 64) top = rect.bottom + 10;
    let left = Math.max(12, Math.min(rect.left, window.innerWidth - tb.offsetWidth - 16));
    tb.style.top = `${top}px`;
    tb.style.left = `${left}px`;
  }

  async function submitManualSpan() {
    if (!currentDoc || !pendingSelection) return;
    const entityType = $("manualEntitySelect").value;
    try {
      const res = await fetch(
        `/api/documents/${encodeURIComponent(currentDoc.doc_id)}/spans/manual`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            start: pendingSelection.start,
            end: pendingSelection.end,
            entity_type: entityType,
          }),
        }
      );
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastManualFailed, "error");
        return;
      }
      const data = await res.json();
      currentDoc = data.document;
      pendingSelection = null;
      $("manualToolbar").classList.add("hidden");
      window.getSelection()?.removeAllRanges();
      renderDocument();
      showToast(t().toastManualAdded, "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  /* =========================================================================
   * Ingest & Export
   * ========================================================================= */

  async function ingestFile(file) {
    const fd = new FormData();
    fd.append("file", file);
    const isPdfOrImage = /\.(pdf|png|jpe?g)$/i.test(file.name);
    if (isPdfOrImage && lastConfig?.ocr_backend === "docling") {
      showToast(t().toastProcessingDocling(file.name));
    } else {
      showToast(t().toastProcessingFile(file.name));
    }
    try {
      const res = await fetch("/api/documents", { method: "POST", body: fd });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastFileFailed, "error");
        return;
      }
      currentDoc = await res.json();
      lastExport = null;
      reviewJumpCursor = -1;
      $("exportCard").classList.add("hidden");
      renderDocument();
      if (currentDoc.ocr_warnings && currentDoc.ocr_warnings.length > 0) {
        showToast(currentDoc.ocr_warnings[0], "error");
      } else {
        showToast(t().toastFileDone(currentDoc.filename, currentDoc.spans.length), "success");
      }
    } catch (err) {
      showToast(t().toastUploadFailed, "error");
    }
  }

  async function ingestText(text, filename = "pasted_contract.md") {
    if (!text.trim()) {
      showToast(t().toastPasteEmpty, "error");
      return;
    }
    showToast(t().toastAnalyzingText);
    try {
      const res = await fetch("/api/documents/text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, filename }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastTextFailed, "error");
        return;
      }
      currentDoc = await res.json();
      lastExport = null;
      reviewJumpCursor = -1;
      $("exportCard").classList.add("hidden");
      renderDocument();
      showToast(t().toastTextDone(currentDoc.spans.length), "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  async function loadSample() {
    try {
      const res = await fetch("/api/sample");
      if (!res.ok) {
        showToast(t().toastSampleNotFound, "error");
        return;
      }
      const data = await res.json();
      $("pasteInput").value = data.text;
      await ingestText(data.text, data.filename);
    } catch (err) {
      showToast(t().toastSampleFailed, "error");
    }
  }

  async function exportRedacted() {
    if (!currentDoc) return;
    try {
      const res = await fetch(
        `/api/documents/${encodeURIComponent(currentDoc.doc_id)}/export`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ force: false }),
        }
      );
      if (res.status === 409) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastGateBlocked, "error");
        return;
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || t().toastExportFailed, "error");
        return;
      }
      lastExport = await res.json();
      renderExportOutput();
      showToast(t().toastExportDone, "success");
    } catch (err) {
      showToast(t().toastServerError, "error");
    }
  }

  function setExportViewMode(mode) {
    exportViewMode = mode === "raw" ? "raw" : "preview";
    const btnPrev = $("btnExportPreview");
    const btnRaw = $("btnExportRaw");
    if (btnPrev && btnRaw) {
      btnPrev.classList.toggle("active", exportViewMode === "preview");
      btnPrev.setAttribute("aria-pressed", exportViewMode === "preview" ? "true" : "false");
      btnRaw.classList.toggle("active", exportViewMode === "raw");
      btnRaw.setAttribute("aria-pressed", exportViewMode === "raw" ? "true" : "false");
    }
    if (lastExport) {
      renderExportOutput(false);
    }
  }

  function renderExportOutput(scrollIntoView = true) {
    if (!lastExport) return;
    const dict = t();
    $("exportCard").classList.remove("hidden");

    const previewEl = $("redactedPreview");
    previewEl.classList.toggle("preview-rendered", exportViewMode === "preview");
    previewEl.classList.toggle("preview-raw", exportViewMode === "raw");
    if (exportViewMode === "preview") {
      previewEl.innerHTML = markdownToSafeHtml(lastExport.redacted_markdown || "", { highlightTokens: true });
    } else {
      previewEl.textContent = lastExport.redacted_markdown || "";
    }

    const leakBadge = $("leakBadge");
    const warningsBox = $("leakWarningsBox");
    if (lastExport.leak_warnings && lastExport.leak_warnings.length > 0) {
      leakBadge.textContent = dict.leakWarningsBadge(lastExport.leak_warnings.length);
      leakBadge.className = "gate-pill gate-locked";
      warningsBox.classList.remove("hidden");
      warningsBox.textContent = dict.leakWarningsText(lastExport.leak_warnings.join(" | "));
    } else {
      leakBadge.textContent = dict.leakCleanBadge;
      leakBadge.className = "gate-pill gate-open";
      warningsBox.classList.add("hidden");
    }

    const tbody = $("mappingTableBody");
    tbody.innerHTML = "";
    const entries = Object.entries(lastExport.mapping || {});
    if (entries.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 2;
      td.textContent = dict.mappingEmpty;
      td.style.textAlign = "center";
      td.style.color = "#64748b";
      tr.appendChild(td);
      tbody.appendChild(tr);
    } else {
      for (const [token, original] of entries) {
        const tr = document.createElement("tr");
        const tdTok = document.createElement("td");
        tdTok.className = "mono";
        tdTok.style.fontWeight = "700";
        tdTok.textContent = token;
        const tdOrig = document.createElement("td");
        tdOrig.textContent = original;
        tr.appendChild(tdTok);
        tr.appendChild(tdOrig);
        tbody.appendChild(tr);
      }
    }

    if (scrollIntoView) {
      $("exportCard").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function downloadFile(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  /* =========================================================================
   * Drawers (Correction Log, Policies, Custom Rules)
   * ========================================================================= */

  async function refreshStats() {
    const dict = t();
    const box = $("statsContent");
    box.innerHTML = "";
    const loadingP = document.createElement("p");
    loadingP.className = "hint";
    loadingP.textContent = dict.statsLoading;
    box.appendChild(loadingP);

    try {
      const res = await fetch("/api/corrections/stats");
      if (!res.ok) {
        box.textContent = dict.statsFailed;
        return;
      }
      const stats = await res.json();
      const total = stats.total_events ?? stats.total ?? 0;
      const byType = stats.by_event_type || {};
      const enabled = stats.enabled !== false;
      const mode = stats.mode || "full";

      box.innerHTML = "";
      const statBox = document.createElement("div");
      statBox.className = "stat-box";
      statBox.style.marginBottom = "12px";
      const valDiv = document.createElement("div");
      valDiv.className = "stat-value";
      valDiv.textContent = String(total);
      const lblDiv = document.createElement("div");
      lblDiv.className = "stat-label";
      lblDiv.textContent = dict.statsTotalEvents;
      statBox.appendChild(valDiv);
      statBox.appendChild(lblDiv);
      box.appendChild(statBox);

      const modeDiv = document.createElement("div");
      modeDiv.style.fontSize = "12.5px";
      modeDiv.style.marginBottom = "10px";
      const strong = document.createElement("strong");
      strong.textContent = dict.statsCurrentMode + " ";
      const monoSpan = document.createElement("span");
      monoSpan.className = "mono";
      monoSpan.textContent = enabled ? mode : "off";
      modeDiv.appendChild(strong);
      modeDiv.appendChild(monoSpan);
      box.appendChild(modeDiv);

      const keys = Object.keys(byType);
      if (keys.length > 0) {
        const table = document.createElement("table");
        table.className = "mapping-table";
        const thead = document.createElement("thead");
        const htr = document.createElement("tr");
        const th1 = document.createElement("th");
        th1.textContent = dict.statsEventType;
        const th2 = document.createElement("th");
        th2.textContent = dict.statsCount;
        htr.appendChild(th1);
        htr.appendChild(th2);
        thead.appendChild(htr);
        table.appendChild(thead);

        const tbody = document.createElement("tbody");
        for (const k of keys) {
          const tr = document.createElement("tr");
          const td1 = document.createElement("td");
          td1.className = "mono";
          td1.textContent = k;
          const td2 = document.createElement("td");
          td2.textContent = String(byType[k]);
          tr.appendChild(td1);
          tr.appendChild(td2);
          tbody.appendChild(tr);
        }
        table.appendChild(tbody);
        box.appendChild(table);
      } else {
        const emptyP = document.createElement("p");
        emptyP.className = "hint";
        emptyP.textContent = dict.statsEmpty;
        box.appendChild(emptyP);
      }
    } catch (err) {
      box.textContent = dict.toastServerError;
    }
  }

  function closeAllDrawers() {
    $("drawerBackdrop").classList.add("hidden");
    $("statsDrawer").classList.add("hidden");
    $("policiesDrawer").classList.add("hidden");
    $("rulesDrawer").classList.add("hidden");
  }

  function openDrawer(drawerId) {
    closeAllDrawers();
    $("drawerBackdrop").classList.remove("hidden");
    $(drawerId).classList.remove("hidden");
    if (drawerId === "statsDrawer") refreshStats();
    if (drawerId === "policiesDrawer") loadPolicies();
    if (drawerId === "rulesDrawer") loadRules();
  }

  /* =========================================================================
   * Event Bindings
   * ========================================================================= */

  document.addEventListener("DOMContentLoaded", () => {
    applyLanguage(currentLang);
    loadConfig();
    loadPolicies();
    loadRules();

    $("btnLangToggle").addEventListener("click", () => {
      applyLanguage(currentLang === "ar" ? "en" : "ar");
    });

    // View mode toggles (Review viewer & Export preview)
    $("btnViewerPreview").addEventListener("click", () => setViewerMode("preview"));
    $("btnViewerRaw").addEventListener("click", () => setViewerMode("raw"));
    $("btnExportPreview").addEventListener("click", () => setExportViewMode("preview"));
    $("btnExportRaw").addEventListener("click", () => setExportViewMode("raw"));

    // Upload / Dropzone
    const dropzone = $("dropzone");
    const fileInput = $("fileInput");

    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });
    fileInput.addEventListener("change", () => {
      if (fileInput.files && fileInput.files[0]) {
        ingestFile(fileInput.files[0]);
        fileInput.value = "";
      }
    });
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
      if (e.dataTransfer?.files?.[0]) {
        ingestFile(e.dataTransfer.files[0]);
      }
    });

    $("btnAnalyzeText").addEventListener("click", () => ingestText($("pasteInput").value));
    $("btnLoadSample").addEventListener("click", loadSample);

    // Inline Span Popover actions (single + bulk + permanent policy)
    $("popClose").addEventListener("click", closePopover);
    $("popBtnRedact").addEventListener("click", () => submitReview("REDACT", $("popEntitySelect").value));
    $("popBtnKeep").addEventListener("click", () => submitReview("KEEP", $("popEntitySelect").value));
    $("popBtnRelabel").addEventListener("click", () => {
      const span = currentDoc?.spans.find((s) => s.id === activeSpanId);
      const keepDec = span ? effectiveDecision(span) : "REVIEW";
      submitReview(keepDec, $("popEntitySelect").value);
    });
    $("popEntitySelect").addEventListener("change", () => {
      if (!activeSpanId || !currentDoc) return;
      const ent = $("popEntitySelect").value;
      const dict = t();
      $("popBtnBulkRedact").textContent = dict.bulkRedactLabel(ent);
      $("popBtnBulkKeep").textContent = dict.bulkKeepLabel(ent);
      $("popBtnAlwaysRedact").textContent = dict.alwaysRedactLabel(ent);
      $("popBtnAlwaysKeep").textContent = dict.alwaysKeepLabel(ent);
    });
    $("popBtnBulkRedact").addEventListener("click", () => submitBulkDecision("REDACT", false));
    $("popBtnBulkKeep").addEventListener("click", () => submitBulkDecision("KEEP", false));
    $("popBtnAlwaysRedact").addEventListener("click", () => submitBulkDecision("REDACT", true));
    $("popBtnAlwaysKeep").addEventListener("click", () => submitBulkDecision("KEEP", true));

    // Manual span selection
    $("contractViewer").addEventListener("mouseup", handleTextSelection);
    $("btnAddManualSpan").addEventListener("click", submitManualSpan);
    $("btnCloseManual").addEventListener("click", () => {
      $("manualToolbar").classList.add("hidden");
      pendingSelection = null;
    });

    // Stats strip filters
    document.querySelectorAll(".stats-strip .stat-box[data-filter]").forEach((card) => {
      card.addEventListener("click", () => {
        setActiveFilter(card.dataset.filter || "ALL");
      });
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          setActiveFilter(card.dataset.filter || "ALL");
        }
      });
    });

    const searchInput = $("reviewSearchInput");
    if (searchInput) {
      searchInput.addEventListener("input", (e) => {
        reviewSearchQuery = e.target.value || "";
        renderReviewTable();
      });
    }

    const nextBtn = $("btnNextReview");
    if (nextBtn) {
      nextBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        jumpToNextPendingReview();
      });
    }

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closePopover();
        closeAllDrawers();
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key !== "n" && e.key !== "N") return;
      const target = e.target;
      const tag = target && target.tagName ? target.tagName.toUpperCase() : "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (target && target.isContentEditable) return;
      e.preventDefault();
      jumpToNextPendingReview();
    });

    document.addEventListener("click", (e) => {
      if (suppressNextOutsideClose) return;
      const pop = $("spanPopover");
      if (!pop.classList.contains("hidden") && !pop.contains(e.target)) {
        closePopover();
      }
    });

    // Export actions
    $("btnExport").addEventListener("click", exportRedacted);
    $("btnCopyMd").addEventListener("click", async () => {
      if (!lastExport) return;
      try {
        await navigator.clipboard.writeText(lastExport.redacted_markdown || "");
        showToast(t().toastCopiedMd, "success");
      } catch (err) {
        showToast(t().toastCopyFailed, "error");
      }
    });
    $("btnDownloadMd").addEventListener("click", () => {
      if (!lastExport || !currentDoc) return;
      const base = currentDoc.filename.replace(/\.[^.]+$/, "");
      downloadFile(`${base}.redacted.md`, lastExport.redacted_markdown, "text/markdown;charset=utf-8");
    });
    $("btnDownloadMapping").addEventListener("click", () => {
      if (!lastExport || !currentDoc) return;
      const base = currentDoc.filename.replace(/\.[^.]+$/, "");
      downloadFile(
        `${base}.mapping.json`,
        JSON.stringify(lastExport.mapping, null, 2),
        "application/json;charset=utf-8"
      );
    });

    // Re-analyze buttons
    $("btnReanalyzeTop").addEventListener("click", reanalyzeActiveDocument);
    $("btnReanalyzeFromPolicies").addEventListener("click", reanalyzeActiveDocument);
    $("btnReanalyzeFromRules").addEventListener("click", reanalyzeActiveDocument);

    // Drawers open/close
    $("btnOpenStats").addEventListener("click", () => openDrawer("statsDrawer"));
    $("btnCloseStatsDrawer").addEventListener("click", closeAllDrawers);
    $("btnOpenPolicies").addEventListener("click", () => openDrawer("policiesDrawer"));
    $("btnClosePoliciesDrawer").addEventListener("click", closeAllDrawers);
    $("btnOpenRules").addEventListener("click", () => openDrawer("rulesDrawer"));
    $("btnCloseRulesDrawer").addEventListener("click", closeAllDrawers);
    $("drawerBackdrop").addEventListener("click", closeAllDrawers);
    $("btnRefreshStats").addEventListener("click", refreshStats);

    // Policies form & reset
    $("policyForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const label = $("policyLabelSelect").value;
      const decision = $("policyDecisionSelect").value;
      await savePolicy(label, decision);
    });
    $("btnResetPolicies").addEventListener("click", resetAllPolicies);

    // Custom rules form & JSON import
    $("ruleForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = $("ruleNameInput").value.trim();
      const pattern = $("rulePatternInput").value.trim();
      if (!pattern) return;
      const ok = await addCustomRule({
        name: name || pattern,
        pattern,
        match_type: $("ruleMatchTypeSelect").value,
        label: $("ruleLabelSelect").value,
        action: $("ruleActionSelect").value,
        case_sensitive: $("ruleCaseSensitive").checked,
        enabled: true,
      });
      if (ok) {
        $("ruleNameInput").value = "";
        $("rulePatternInput").value = "";
        $("ruleCaseSensitive").checked = false;
      }
    });

    const rulesFileInput = $("rulesFileInput");
    $("btnImportRules").addEventListener("click", () => rulesFileInput.click());
    rulesFileInput.addEventListener("change", () => {
      if (rulesFileInput.files && rulesFileInput.files[0]) {
        const mode = $("rulesImportMode").value || "merge";
        importRulesFile(rulesFileInput.files[0], mode);
        rulesFileInput.value = "";
      }
    });
  });
})();
