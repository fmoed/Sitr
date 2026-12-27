"""FastAPI web server and REST API for Sitr (سِتر)."""

from __future__ import annotations

import json
import logging
import shutil
import time
import uuid
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from sitr.config import SitrSettings, get_settings
from sitr.pipeline import SecurityGateError, SitrPipeline
from sitr.schemas import (
    CustomRule,
    CustomRuleMatchType,
    Decision,
    DocumentState,
    EntityType,
    RedactionOutput,
    ReviewEvent,
    normalize_entity_type,
)

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".md", ".txt"}


class ReviewActionRequest(BaseModel):
    human_decision: Decision
    human_entity_type: EntityType | None = None


class ManualSpanRequest(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    entity_type: EntityType


class ExportRequest(BaseModel):
    force: bool = False


class ReviewActionResponse(BaseModel):
    document: DocumentState
    event: ReviewEvent | None = None


class DocumentTextRequest(BaseModel):
    text: str
    filename: str = "input.md"


class BulkDecisionRequest(BaseModel):
    label: str
    decision: Decision
    save_as_policy: bool = False


class BulkDecisionResponse(BaseModel):
    document: DocumentState
    updated_count: int
    label: str
    decision: Decision
    policy_saved: bool
    policies: dict[str, str]


class ReanalyzeRequest(BaseModel):
    preserve_manual_spans: bool = True


class PoliciesReplaceRequest(BaseModel):
    policies: dict[str, Decision]


class SinglePolicyRequest(BaseModel):
    decision: Decision


class CustomRuleCreateRequest(BaseModel):
    id: str | None = None
    name: str
    pattern: str
    match_type: CustomRuleMatchType = "contains"
    label: str = "CUSTOM"
    action: Decision = Decision.REDACT
    case_sensitive: bool = False
    enabled: bool = True


class CustomRuleUpdateRequest(BaseModel):
    name: str | None = None
    pattern: str | None = None
    match_type: CustomRuleMatchType | None = None
    label: str | None = None
    action: Decision | None = None
    case_sensitive: bool | None = None
    enabled: bool | None = None


class AppState:
    """In-memory document store paired with a configured SitrPipeline."""

    def __init__(self, settings: SitrSettings | None = None) -> None:
        self.settings = settings or get_settings()
        self.pipeline = SitrPipeline(self.settings)
        self.documents: dict[str, DocumentState] = {}


def _get_state(request: Request) -> AppState:
    return request.app.state.sitr


StateDep = Annotated[AppState, Depends(_get_state)]


def _get_doc_or_404(state: AppState, doc_id: str) -> DocumentState:
    doc = state.documents.get(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")
    return doc


def create_app(settings: SitrSettings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    application = FastAPI(
        title="Sitr (سِتر)",
        description="Local-first Arabic/bilingual document redaction & PII/commercial-secret shield.",
        version="0.1.0",
    )
    application.state.sitr = AppState(settings)

    @application.get("/api/config")
    def get_config(state: StateDep) -> dict:
        s = state.settings
        return {
            "ocr_backend": s.ocr_backend,
            "ocr_model": s.ocr_model,
            "detector_backends": s.detector_backends,
            "privacy_filter_model": s.privacy_filter_model,
            "decision_backend": s.decision_backend,
            "laya_model": s.laya_model,
            "ollama_base_url": s.ollama_base_url,
            "ollama_model": s.ollama_model,
            "redact_threshold": s.redact_threshold,
            "keep_threshold": s.keep_threshold,
            "review_log": {
                "enabled": s.review_log_enabled,
                "mode": s.review_log_mode,
                "format": s.review_log_format,
                "path": str(s.review_log_path),
            },
            "data_dir": str(s.data_dir),
            "policies_path": str(s.policies_path),
            "custom_rules_path": str(s.custom_rules_path),
        }

    @application.post("/api/documents")
    async def create_document(
        state: StateDep,
        request: Request,
    ) -> DocumentState:
        content_type = request.headers.get("content-type", "").lower()

        # Handle JSON payload directly: {"text": "...", "filename": "..."}
        if "application/json" in content_type:
            try:
                body = await request.json()
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Invalid JSON body: {exc}") from exc
            text = body.get("text") if isinstance(body, dict) else None
            filename = body.get("filename") if isinstance(body, dict) else None
            if not text or not str(text).strip():
                raise HTTPException(status_code=400, detail="Contract text cannot be empty.")
            doc_filename = str(filename) if filename else "pasted_contract.md"
            logger.info("Ingesting JSON text document '%s' (%d chars)", doc_filename, len(str(text)))
            started = time.perf_counter()
            try:
                doc = await run_in_threadpool(
                    state.pipeline.ingest_markdown,
                    str(text),
                    filename=doc_filename,
                )
            except Exception as exc:
                logger.exception("Failed to ingest JSON text document '%s': %s", doc_filename, exc)
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            elapsed = time.perf_counter() - started
            logger.info(
                "Ingested '%s' (doc_id=%s, spans=%d) in %.2fs",
                doc.filename,
                doc.doc_id,
                len(doc.spans),
                elapsed,
            )
            state.documents[doc.doc_id] = doc
            return doc

        # Handle multipart / form-data payload
        form = await request.form()
        file = form.get("file")
        text = form.get("text")
        filename = form.get("filename")

        if file is not None and hasattr(file, "filename") and hasattr(file, "file") and file.filename:
            suffix = Path(file.filename).suffix.lower()
            if suffix not in ALLOWED_EXTENSIONS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported file extension '{suffix}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}",
                )
            tmp_dir = state.settings.data_dir / "tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            tmp_path = tmp_dir / f"{uuid.uuid4().hex}{suffix}"
            logger.info(
                "Upload started: '%s' (backend=%s)",
                file.filename,
                state.settings.ocr_backend,
            )
            started = time.perf_counter()
            try:
                with tmp_path.open("wb") as out_f:
                    shutil.copyfileobj(file.file, out_f)
                doc = await run_in_threadpool(state.pipeline.ingest_file, tmp_path)
                doc = doc.model_copy(update={"filename": file.filename})
            except Exception as exc:
                logger.exception("Failed to ingest uploaded file '%s': %s", file.filename, exc)
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            finally:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            elapsed = time.perf_counter() - started
            logger.info(
                "Upload completed: '%s' (doc_id=%s, ocr=%s, spans=%d) in %.2fs",
                doc.filename,
                doc.doc_id,
                doc.ocr_backend,
                len(doc.spans),
                elapsed,
            )
            state.documents[doc.doc_id] = doc
            return doc

        if text is not None and str(text).strip():
            doc_filename = str(filename) if filename else "pasted_contract.md"
            logger.info("Ingesting form text document '%s' (%d chars)", doc_filename, len(str(text)))
            started = time.perf_counter()
            try:
                doc = await run_in_threadpool(
                    state.pipeline.ingest_markdown,
                    str(text),
                    filename=doc_filename,
                )
            except Exception as exc:
                logger.exception("Failed to ingest form text document '%s': %s", doc_filename, exc)
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            elapsed = time.perf_counter() - started
            logger.info(
                "Ingested '%s' (doc_id=%s, spans=%d) in %.2fs",
                doc.filename,
                doc.doc_id,
                len(doc.spans),
                elapsed,
            )
            state.documents[doc.doc_id] = doc
            return doc

        raise HTTPException(
            status_code=400,
            detail="Provide either a multipart 'file' upload or 'text' content (form or JSON).",
        )

    @application.post("/api/documents/text")
    def create_document_from_json(
        payload: DocumentTextRequest,
        state: StateDep,
    ) -> DocumentState:
        if not payload.text.strip():
            raise HTTPException(status_code=400, detail="Contract text cannot be empty.")
        try:
            doc = state.pipeline.ingest_markdown(
                payload.text,
                filename=payload.filename or "pasted_contract.md",
            )
        except Exception as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        state.documents[doc.doc_id] = doc
        return doc

    @application.get("/api/documents/{doc_id}")
    def get_document(doc_id: str, state: StateDep) -> DocumentState:
        return _get_doc_or_404(state, doc_id)

    @application.post("/api/documents/{doc_id}/spans/{span_id}/review")
    def review_span(
        doc_id: str,
        span_id: str,
        payload: ReviewActionRequest,
        state: StateDep,
    ) -> ReviewActionResponse:
        doc = _get_doc_or_404(state, doc_id)
        try:
            updated_doc, event = state.pipeline.apply_review_action(
                doc,
                span_id,
                human_decision=payload.human_decision,
                human_entity_type=payload.human_entity_type,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Span '{span_id}' not found.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.documents[doc_id] = updated_doc
        return ReviewActionResponse(document=updated_doc, event=event)

    @application.post("/api/documents/{doc_id}/spans/manual")
    def add_manual_span(
        doc_id: str,
        payload: ManualSpanRequest,
        state: StateDep,
    ) -> ReviewActionResponse:
        doc = _get_doc_or_404(state, doc_id)
        if payload.end <= payload.start or payload.end > len(doc.raw_markdown):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid span range [{payload.start}, {payload.end}) for document length {len(doc.raw_markdown)}.",
            )
        try:
            updated_doc, event = state.pipeline.add_manual_span(
                doc,
                start=payload.start,
                end=payload.end,
                entity_type=payload.entity_type,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.documents[doc_id] = updated_doc
        return ReviewActionResponse(document=updated_doc, event=event)

    @application.post("/api/documents/{doc_id}/bulk-decision")
    def bulk_decision(
        doc_id: str,
        payload: BulkDecisionRequest,
        state: StateDep,
    ) -> BulkDecisionResponse:
        doc = _get_doc_or_404(state, doc_id)
        try:
            target_type = normalize_entity_type(payload.label, strict=True)
            updated_doc, updated_count, policy_saved = state.pipeline.apply_bulk_decision(
                doc,
                target_type,
                human_decision=payload.decision,
                save_as_policy=payload.save_as_policy,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.documents[doc_id] = updated_doc
        return BulkDecisionResponse(
            document=updated_doc,
            updated_count=updated_count,
            label=target_type.value,
            decision=payload.decision,
            policy_saved=policy_saved,
            policies=state.pipeline.policy_store.load_policies_dict(),
        )

    @application.post("/api/documents/{doc_id}/reanalyze")
    async def reanalyze_document(
        doc_id: str,
        state: StateDep,
        payload: ReanalyzeRequest | None = None,
    ) -> DocumentState:
        doc = _get_doc_or_404(state, doc_id)
        preserve_manual = payload.preserve_manual_spans if payload is not None else True
        updated_doc = await run_in_threadpool(
            state.pipeline.reanalyze_document,
            doc,
            preserve_manual_spans=preserve_manual,
        )
        state.documents[doc_id] = updated_doc
        return updated_doc

    @application.get("/api/policies")
    def get_policies(state: StateDep) -> dict[str, Any]:
        return {
            "policies": state.pipeline.policy_store.load_policies_dict(),
            "available_labels": [e.value for e in EntityType],
        }

    @application.put("/api/policies")
    def replace_policies(
        payload: PoliciesReplaceRequest,
        state: StateDep,
    ) -> dict[str, Any]:
        try:
            state.pipeline.policy_store.replace_policies(payload.policies)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"policies": state.pipeline.policy_store.load_policies_dict()}

    @application.post("/api/policies/{label}")
    def set_policy(
        label: str,
        payload: SinglePolicyRequest,
        state: StateDep,
    ) -> dict[str, Any]:
        try:
            entity_type = normalize_entity_type(label, strict=True)
            state.pipeline.policy_store.set_policy(entity_type, payload.decision)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "label": entity_type.value,
            "decision": payload.decision.value,
            "policies": state.pipeline.policy_store.load_policies_dict(),
        }

    @application.delete("/api/policies/{label}")
    def delete_policy(label: str, state: StateDep) -> dict[str, Any]:
        try:
            entity_type = normalize_entity_type(label, strict=True)
            state.pipeline.policy_store.delete_policy(entity_type)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "deleted": entity_type.value,
            "policies": state.pipeline.policy_store.load_policies_dict(),
        }

    @application.delete("/api/policies")
    def clear_policies(state: StateDep) -> dict[str, Any]:
        state.pipeline.policy_store.clear_policies()
        return {"policies": {}}

    @application.get("/api/rules")
    def get_rules(state: StateDep) -> dict[str, Any]:
        rules = state.pipeline.custom_rules_store.load_rules()
        return {"rules": [r.model_dump(mode="json") for r in rules]}

    @application.post("/api/rules")
    def create_rule(
        payload: CustomRuleCreateRequest,
        state: StateDep,
    ) -> dict[str, Any]:
        try:
            rule = CustomRule.model_validate(payload.model_dump())
        except (ValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        saved_rule, all_rules = state.pipeline.custom_rules_store.add_rule(rule)
        return {
            "rule": saved_rule.model_dump(mode="json"),
            "rules": [r.model_dump(mode="json") for r in all_rules],
        }

    @application.put("/api/rules/{rule_id}")
    def update_rule(
        rule_id: str,
        payload: CustomRuleUpdateRequest,
        state: StateDep,
    ) -> dict[str, Any]:
        try:
            updated_rule, all_rules = state.pipeline.custom_rules_store.update_rule(
                rule_id, payload.model_dump(exclude_unset=True)
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Custom rule '{rule_id}' not found.") from exc
        except (ValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "rule": updated_rule.model_dump(mode="json"),
            "rules": [r.model_dump(mode="json") for r in all_rules],
        }

    @application.delete("/api/rules/{rule_id}")
    def delete_rule(rule_id: str, state: StateDep) -> dict[str, Any]:
        try:
            remaining = state.pipeline.custom_rules_store.delete_rule(rule_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Custom rule '{rule_id}' not found.") from exc
        return {
            "deleted": rule_id,
            "rules": [r.model_dump(mode="json") for r in remaining],
        }

    @application.post("/api/rules/import")
    async def import_rules(
        state: StateDep,
        request: Request,
    ) -> dict[str, Any]:
        content_type = request.headers.get("content-type", "").lower()
        mode: Literal["merge", "replace"] = "merge"
        raw_items: Any = None

        if "application/json" in content_type:
            try:
                body = await request.json()
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}") from exc
            if isinstance(body, list):
                raw_items = body
            elif isinstance(body, dict):
                raw_items = body.get("rules")
                req_mode = str(body.get("mode", "merge")).strip().lower()
                if req_mode not in {"merge", "replace"}:
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid import mode. Expected 'merge' or 'replace'.",
                    )
                mode = req_mode  # type: ignore[assignment]
            else:
                raise HTTPException(status_code=400, detail="Expected a JSON object or array of rules.")
        else:
            form = await request.form()
            file = form.get("file")
            req_mode = str(form.get("mode", "merge")).strip().lower()
            if req_mode not in {"merge", "replace"}:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid import mode. Expected 'merge' or 'replace'.",
                )
            mode = req_mode  # type: ignore[assignment]
            if file is None or not hasattr(file, "read"):
                raise HTTPException(
                    status_code=400,
                    detail="Provide a JSON body or multipart 'file' containing custom rules.",
                )
            try:
                content_bytes = await file.read()
                parsed = json.loads(content_bytes.decode("utf-8"))
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Invalid rules JSON file: {exc}") from exc
            raw_items = parsed.get("rules") if isinstance(parsed, dict) else parsed

        if not isinstance(raw_items, list):
            raise HTTPException(status_code=400, detail="Rules payload must contain a 'rules' list.")

        try:
            imported_count, all_rules = state.pipeline.custom_rules_store.import_rules(
                raw_items, mode=mode
            )
        except (ValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "imported_count": imported_count,
            "mode": mode,
            "rules": [r.model_dump(mode="json") for r in all_rules],
        }

    @application.get("/api/rules/export")
    def export_rules(state: StateDep) -> PlainTextResponse:
        rules = state.pipeline.custom_rules_store.load_rules()
        payload = {"rules": [r.model_dump(mode="json") for r in rules]}
        return PlainTextResponse(
            content=json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="custom_rules.json"'},
        )

    @application.post("/api/documents/{doc_id}/export", response_model=RedactionOutput)
    def export_document(
        doc_id: str,
        state: StateDep,
        payload: ExportRequest | None = None,
    ) -> RedactionOutput | JSONResponse:
        doc = _get_doc_or_404(state, doc_id)
        force = payload.force if payload is not None else False
        try:
            return state.pipeline.export_redacted(doc, force=force)
        except SecurityGateError as exc:
            # Use the gate's own counts: unresolved uses *effective*
            # decisions (human overrides honored), unlike a raw scan of
            # span.decision which miscounts overridden REVIEW spans.
            unresolved = exc.unresolved_count
            unreadable = list(exc.unreadable_pages) or list(doc.unreadable_pages)
            detail_parts_ar: list[str] = []
            if exc.reason == "leak":
                detail_parts_ar.append(
                    "فحص التسرب بعد الإخفاء وجد قيماً حساسة متبقية في المخرج"
                )
            elif exc.reason == "empty":
                detail_parts_ar.append("الوثيقة فارغة")
            else:
                if unresolved > 0:
                    detail_parts_ar.append(
                        f"يوجد {unresolved} عناصر قيد المراجعة لم تُحسم بعد"
                    )
                if unreadable:
                    pages_str = ", ".join(str(p) for p in unreadable)
                    detail_parts_ar.append(
                        f"توجد صفحات ممسوحة/بلا نص ({pages_str}) تتطلب تفعيل docling أو ollama_vlm"
                    )
            ar_detail = " و".join(detail_parts_ar) if detail_parts_ar else "تعذر اجتياز بوابة الأمان"
            return JSONResponse(
                status_code=409,
                content={
                    "detail": f"بوابة الأمان مغلقة: {ar_detail}. {exc}",
                    "error": str(exc),
                    "reason": exc.reason,
                    "unresolved_review_count": unresolved,
                    "unreadable_pages": unreadable,
                    "ocr_warnings": list(doc.ocr_warnings),
                    "leak_warnings": list(exc.leak_warnings),
                    "gate_passed": False,
                },
            )

    @application.get("/api/corrections/stats")
    def corrections_stats(state: StateDep) -> dict:
        return state.pipeline.review_logger.get_stats()

    @application.get("/api/corrections/export")
    def corrections_export(state: StateDep) -> PlainTextResponse:
        jsonl_text = state.pipeline.review_logger.export_finetuning_jsonl()
        return PlainTextResponse(
            content=jsonl_text,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="corrections.jsonl"'},
        )

    @application.get("/api/sample")
    def get_sample_contract() -> dict:
        sample_path = Path(__file__).resolve().parents[2] / "samples" / "sample_contract_ar.md"
        if not sample_path.exists():
            raise HTTPException(status_code=404, detail="Sample contract not found.")
        return {
            "filename": sample_path.name,
            "text": sample_path.read_text(encoding="utf-8"),
        }

    # Serve static assets and index.html at /
    if STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @application.get("/")
    def index() -> FileResponse:
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=404, detail="Frontend UI not found.")
        return FileResponse(index_path)

    return application


app = create_app()
