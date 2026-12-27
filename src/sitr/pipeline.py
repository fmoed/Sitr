"""End-to-end orchestration pipeline for Sitr (سِتر)."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sitr.cleaning import clean_extracted_markdown
from sitr.config import SitrSettings, get_settings
from sitr.decision import DecisionEngine, PolicyStore, build_decision_engine
from sitr.detectors import (
    CustomRulesDetector,
    CustomRulesStore,
    Detector,
    RawSpan,
    build_detectors,
)
from sitr.detectors.fusion import fuse_spans
from sitr.ocr import OCRBackend, PassthroughOCR, build_ocr_backend
from sitr.pseudonymizer import pseudonymize
from sitr.review_log import ReviewLogger, classify_review_event, extract_context_window
from sitr.schemas import (
    CandidateSpan,
    Decision,
    DocumentState,
    EntityType,
    RedactionOutput,
    ReviewEvent,
    normalize_entity_type,
)

logger = logging.getLogger(__name__)

_TEXT_EXTENSIONS: frozenset[str] = frozenset({".md", ".markdown", ".txt"})
_SUPPORTED_EXTENSIONS: frozenset[str] = _TEXT_EXTENSIONS | frozenset(
    {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
)


class SecurityGateError(Exception):
    """Raised when the Fail-Closed Security Gate rejects an export.

    Rejection reasons (``reason`` attribute): unresolved ``REVIEW`` spans
    (``review``), post-redaction ``leak_warnings`` (``leak``), scanned/
    unreadable PDF pages with no text layer (``unreadable``), or an empty
    document (``empty``). There is deliberately **no bypass**:
    ``export_redacted(..., force=True)`` is accepted only for API
    compatibility and is always ignored (with a warning).
    """

    def __init__(
        self,
        unresolved_count: int = 0,
        message: str | None = None,
        *,
        unreadable_pages: list[int] | None = None,
        leak_warnings: list[str] | None = None,
        reason: str | None = None,
    ) -> None:
        self.unresolved_count = int(unresolved_count)
        self.unreadable_pages = list(unreadable_pages) if unreadable_pages else []
        self.leak_warnings = list(leak_warnings) if leak_warnings else []
        if reason is None:
            if self.leak_warnings:
                reason = "leak"
            elif self.unreadable_pages:
                reason = "unreadable"
            else:
                reason = "review"
        self.reason = reason
        if message is None:
            parts: list[str] = []
            if unresolved_count > 0:
                parts.append(
                    f"{unresolved_count} unresolved REVIEW span(s) require human decision"
                )
            if self.unreadable_pages:
                pages_str = ", ".join(str(p) for p in self.unreadable_pages)
                parts.append(
                    f"scanned/unreadable PDF page(s) [{pages_str}] have no embedded text layer "
                    "(enable --ocr docling or --ocr ollama_vlm)"
                )
            if self.leak_warnings:
                parts.append(
                    "post-redaction leak scan found residual sensitive value(s): "
                    + "; ".join(self.leak_warnings)
                )
            if reason == "empty":
                parts.append("document contains no text to export")
            detail = "; ".join(parts) if parts else "security gate conditions not met"
            message = f"Security gate blocked export: {detail}."
        super().__init__(message)


def _count_unresolved_reviews(doc: DocumentState) -> int:
    """Count spans whose effective status is still an unresolved REVIEW."""
    return sum(
        1
        for span in doc.spans
        if span.effective_decision() == Decision.REVIEW and not span.resolved
    )


class SitrPipeline:
    """Coordinates OCR, multi-detector fusion, triage, human review, logging, and export."""

    def __init__(self, settings: SitrSettings | None = None) -> None:
        self.settings = settings or get_settings()
        self.ocr_backend: OCRBackend = build_ocr_backend(self.settings)
        self.policy_store: PolicyStore = PolicyStore(self.settings.policies_path)
        self.custom_rules_store: CustomRulesStore = CustomRulesStore(
            self.settings.custom_rules_path
        )
        self.detectors: list[Detector] = build_detectors(self.settings)
        if not any(d.name == CustomRulesDetector.name for d in self.detectors):
            self.detectors.append(CustomRulesDetector(self.custom_rules_store))
        else:
            self.detectors = [
                CustomRulesDetector(self.custom_rules_store)
                if d.name == CustomRulesDetector.name
                else d
                for d in self.detectors
            ]
        self.decision_engine: DecisionEngine = build_decision_engine(self.settings)
        self.review_logger: ReviewLogger = ReviewLogger(self.settings)

    def ingest_file(self, path: Path) -> DocumentState:
        """Read a file (Markdown, text, PDF, or image), detect spans, and triage them."""
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"Input file not found: {file_path}")

        suffix = file_path.suffix.lower()
        if suffix not in _SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file extension '{suffix}'. "
                f"Supported types: {sorted(_SUPPORTED_EXTENSIONS)}"
            )

        unreadable_pages: list[int] = []
        ocr_warnings: list[str] = []

        if suffix in _TEXT_EXTENSIONS:
            ocr_used = PassthroughOCR().name
            raw_markdown = file_path.read_text(encoding="utf-8")
            logger.info(
                "Loaded text file '%s' via %s (%d chars).",
                file_path.name,
                ocr_used,
                len(raw_markdown),
            )
        else:
            ocr_used = self.ocr_backend.name
            if ocr_used == "docling":
                logger.info(
                    "Starting OCR for '%s' using backend 'docling' "
                    "(first run may download Hugging Face model weights).",
                    file_path.name,
                )
            else:
                logger.info("Starting OCR for '%s' using backend '%s'.", file_path.name, ocr_used)
            t0 = time.perf_counter()
            ocr_result = self.ocr_backend.extract_with_diagnostics(file_path)
            raw_markdown = ocr_result.markdown
            unreadable_pages = list(ocr_result.unreadable_pages)
            ocr_warnings = list(ocr_result.warnings)
            if self.settings.clean_ocr_markdown:
                raw_markdown = clean_extracted_markdown(raw_markdown)
            if ocr_warnings:
                for warning in ocr_warnings:
                    logger.warning("%s", warning)
            logger.info(
                "Completed OCR for '%s' using backend '%s' in %.2fs (%d chars, %d unreadable page(s)).",
                file_path.name,
                ocr_used,
                time.perf_counter() - t0,
                len(raw_markdown),
                len(unreadable_pages),
            )

        return self._build_document_state(
            raw_markdown=raw_markdown,
            filename=file_path.name,
            ocr_backend_name=ocr_used,
            unreadable_pages=unreadable_pages,
            ocr_warnings=ocr_warnings,
        )

    def ingest_markdown(self, text: str, filename: str = "input.md") -> DocumentState:
        """Ingest raw Markdown text directly, bypassing OCR."""
        return self._build_document_state(
            raw_markdown=text,
            filename=filename,
            ocr_backend_name="passthrough",
        )

    def _build_document_state(
        self,
        *,
        raw_markdown: str,
        filename: str,
        ocr_backend_name: str,
        doc_id: str | None = None,
        unreadable_pages: list[int] | None = None,
        ocr_warnings: list[str] | None = None,
    ) -> DocumentState:
        if not raw_markdown or not raw_markdown.strip():
            if unreadable_pages:
                # Scanned/image-only PDF: keep the document state (including
                # the unreadable-page list) so the export gate rejects it
                # with a precise SecurityGateError naming the pages, instead
                # of a generic ingest failure.
                pass
            else:
                # Fail-closed: an empty/whitespace-only document (empty text
                # file, blank paste, or OCR that produced nothing) must never
                # become a zero-span document that passes the export gate.
                raise ValueError(
                    f"Input document '{filename}' contains no text (empty input "
                    "or OCR produced no text). If this is a scanned/image-only "
                    "PDF, enable a real OCR/VLM backend "
                    "(SITR_OCR_BACKEND=docling or SITR_OCR_BACKEND=ollama_vlm)."
                )
        raw_spans: list[RawSpan] = []
        for detector in self.detectors:
            detected = detector.detect(raw_markdown)
            logger.info(
                "Detector '%s' finished for '%s' (%d span(s)).",
                detector.name,
                filename,
                len(detected),
            )
            raw_spans.extend(detected)

        fused_spans = fuse_spans(raw_spans)
        decided_spans = self.decision_engine.decide(raw_markdown, fused_spans)
        logger.info(
            "Pipeline triage complete for '%s': %d fused span(s) across %d detector(s).",
            filename,
            len(decided_spans),
            len(self.detectors),
        )

        return DocumentState(
            doc_id=doc_id or f"doc_{uuid.uuid4().hex[:10]}",
            filename=filename,
            raw_markdown=raw_markdown,
            spans=decided_spans,
            ocr_backend=ocr_backend_name,
            detector_backends=list(self.settings.detector_backends),
            decision_backend=self.settings.decision_backend,
            created_at=datetime.now(timezone.utc).isoformat(),
            unreadable_pages=list(unreadable_pages) if unreadable_pages else [],
            ocr_warnings=list(ocr_warnings) if ocr_warnings else [],
        )

    def reanalyze_document(
        self,
        doc: DocumentState,
        *,
        preserve_manual_spans: bool = True,
    ) -> DocumentState:
        """Re-run detection (including custom rules) and triage (including policies) on a document."""
        rebuilt = self._build_document_state(
            raw_markdown=doc.raw_markdown,
            filename=doc.filename,
            ocr_backend_name=doc.ocr_backend,
            doc_id=doc.doc_id,
            unreadable_pages=doc.unreadable_pages,
            ocr_warnings=doc.ocr_warnings,
        )
        if not preserve_manual_spans:
            return rebuilt

        manual_spans = [s for s in doc.spans if s.source == "human"]
        if not manual_spans:
            return rebuilt

        # Merge manual spans without duplicating exact [start, end) ranges.
        manual_bounds = {(s.start, s.end) for s in manual_spans}
        merged = [s for s in rebuilt.spans if (s.start, s.end) not in manual_bounds]
        merged.extend(manual_spans)
        merged.sort(key=lambda s: (s.start, s.end))
        return rebuilt.model_copy(update={"spans": merged})

    def apply_bulk_decision(
        self,
        doc: DocumentState,
        label: str | EntityType,
        human_decision: Decision,
        *,
        save_as_policy: bool = False,
    ) -> tuple[DocumentState, int, bool]:
        """Apply a decision to every span of ``label`` in ``doc`` and optionally persist a policy."""
        target_type = (
            label if isinstance(label, EntityType) else normalize_entity_type(label, strict=True)
        )
        matching_ids = [
            span.id for span in doc.spans if span.effective_entity_type() == target_type
        ]

        updated_doc = doc
        for span_id in matching_ids:
            updated_doc, _ = self.apply_review_action(
                updated_doc,
                span_id,
                human_decision=human_decision,
            )

        if save_as_policy:
            self.policy_store.set_policy(target_type, human_decision)

        return updated_doc, len(matching_ids), save_as_policy

    def apply_review_action(
        self,
        doc: DocumentState,
        span_id: str,
        human_decision: Decision,
        human_entity_type: EntityType | None = None,
    ) -> tuple[DocumentState, ReviewEvent | None]:
        """Apply a human decision to an existing span and log the correction event."""
        target_index: int | None = None
        for idx, span in enumerate(doc.spans):
            if span.id == span_id:
                target_index = idx
                break

        if target_index is None:
            raise KeyError(f"Span '{span_id}' not found in document '{doc.doc_id}'")

        original = doc.spans[target_index]
        event_type = classify_review_event(
            is_manual_add=False,
            model_decision=original.decision,
            human_decision=human_decision,
            original_entity_type=original.entity_type,
            human_entity_type=human_entity_type,
        )

        updated_span = original.model_copy(
            update={
                "human_decision": human_decision,
                "human_entity_type": human_entity_type,
                "resolved": (human_decision != Decision.REVIEW),
            }
        )
        updated_spans = list(doc.spans)
        updated_spans[target_index] = updated_span
        updated_doc = doc.model_copy(update={"spans": updated_spans})

        event = self.review_logger.log_event(
            doc_id=doc.doc_id,
            span_id=original.id,
            event_type=event_type,
            model_decision=original.decision,
            model_confidence=original.confidence,
            human_decision=human_decision,
            entity_type=updated_span.effective_entity_type(),
            span_text=original.text,
            context_window=extract_context_window(
                doc.raw_markdown, original.start, original.end
            ),
        )
        return updated_doc, event

    def add_manual_span(
        self,
        doc: DocumentState,
        start: int,
        end: int,
        entity_type: EntityType,
    ) -> tuple[DocumentState, ReviewEvent | None]:
        """Add a human-identified missed span marked for REDACT and log it."""
        if start < 0 or end > len(doc.raw_markdown) or start >= end:
            raise ValueError(
                f"Invalid span bounds [{start}:{end}] for document of length {len(doc.raw_markdown)}"
            )

        text = doc.raw_markdown[start:end]
        span_id = f"manual_{uuid.uuid4().hex[:8]}"
        new_span = CandidateSpan(
            id=span_id,
            start=start,
            end=end,
            text=text,
            entity_type=entity_type,
            source="human",
            confidence=1.0,
            decision=Decision.REDACT,
            reason="Manually added by reviewer",
            human_decision=Decision.REDACT,
            human_entity_type=entity_type,
            resolved=True,
        )

        updated_spans = sorted([*doc.spans, new_span], key=lambda s: (s.start, s.end))
        updated_doc = doc.model_copy(update={"spans": updated_spans})

        event = self.review_logger.log_event(
            doc_id=doc.doc_id,
            span_id=span_id,
            event_type="MANUAL_ADD_MISSED",
            model_decision=None,
            model_confidence=None,
            human_decision=Decision.REDACT,
            entity_type=entity_type,
            span_text=text,
            context_window=extract_context_window(doc.raw_markdown, start, end),
        )
        return updated_doc, event

    def export_redacted(self, doc: DocumentState, force: bool = False) -> RedactionOutput:
        """Fail-closed export: block on unreadable pages, unresolved REVIEW,
        empty documents, and post-redaction leaks, then pseudonymize.

        ``force`` is **deprecated and ignored**: it previously bypassed the
        unresolved-REVIEW check (and, in an earlier revision, the
        unreadable-page check), letting callers export unreviewed or
        partially-read output with one flag. Every rejection below is
        unconditional now — switch OCR backend for scanned pages and resolve
        REVIEW spans (human decision or persistent policy) first.
        """
        if force:
            logger.warning(
                "export_redacted(force=True) called: the Fail-Closed Security "
                "Gate cannot be bypassed; `force` is ignored and unreadable-"
                "page/REVIEW/leak rejection still applies."
            )
        unreadable = list(doc.unreadable_pages)
        unresolved = _count_unresolved_reviews(doc)
        if unreadable:
            raise SecurityGateError(
                unresolved, unreadable_pages=unreadable, reason="unreadable"
            )
        if not doc.raw_markdown or not doc.raw_markdown.strip():
            raise SecurityGateError(reason="empty")
        if unresolved > 0:
            raise SecurityGateError(unresolved, reason="review")

        redacted_md, mapping, leak_warnings = pseudonymize(doc.raw_markdown, doc.spans)
        if leak_warnings:
            raise SecurityGateError(0, leak_warnings=leak_warnings, reason="leak")

        return RedactionOutput(
            doc_id=doc.doc_id,
            redacted_markdown=redacted_md,
            mapping=mapping,
            unresolved_review_count=0,
            gate_passed=True,
            leak_warnings=[],
            unreadable_pages=[],
            ocr_warnings=list(doc.ocr_warnings),
        )
