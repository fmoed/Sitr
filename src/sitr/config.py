"""Configuration settings for Sitr (سِتر) loaded from environment / .env."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class SitrSettings(BaseSettings):
    """Runtime settings for OCR, detection, decision engine, and review logging."""

    model_config = SettingsConfigDict(
        env_prefix="SITR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # OCR backend configuration
    ocr_backend: Literal["docling", "ollama_vlm", "pypdfium", "passthrough"] = "pypdfium"
    ocr_model: str = "qwen2.5vl:7b"
    clean_ocr_markdown: bool = True
    ocr_render_scale: float = 3.0
    ocr_max_concurrency: int = 2
    ocr_preprocess_scans: bool = False
    ocr_deskew_scans: bool = False  # small-angle (<5deg) deskew before VLM OCR (opt-in until OCR-suite verified)
    ocr_auto_orient: bool = True

    # Optional custom allowlist terms kept unredacted (comma-separated string or JSON list)
    custom_keep_terms: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # Detector backends (accepts comma-separated string or JSON list)
    detector_backends: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["arabic_regex"]
    )
    privacy_filter_model: str = "openai/privacy-filter"

    # Decision engine configuration
    decision_backend: Literal["heuristic", "laya"] = "heuristic"
    laya_model: str = "convaiinnovations/laya-multilingual"

    # Ollama connection settings
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_review_only: bool = True

    # Decision thresholds
    redact_threshold: float = 0.85
    keep_threshold: float = 0.25

    # Toggleable review/correction logging for future fine-tuning
    review_log_enabled: bool = True
    review_log_mode: Literal["full", "overrides_only", "anonymized", "off"] = "full"
    review_log_format: Literal["sqlite", "jsonl"] = "sqlite"
    review_log_path: Path = Path("data/corrections.sqlite")

    # Data directory and persistent user configuration files
    data_dir: Path = Path("data")
    policies_path: Path = Path("data/policies.json")
    custom_rules_path: Path = Path("data/custom_rules.json")

    @field_validator("detector_backends", mode="before")
    @classmethod
    def _parse_detector_backends(cls, value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, tuple):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return ["arabic_regex"]
            if raw.startswith("["):
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in raw.split(",") if item.strip()]
        return ["arabic_regex"]

    @field_validator("custom_keep_terms", mode="before")
    @classmethod
    def _parse_custom_keep_terms(cls, value: Any) -> list[str]:
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in raw.split(",") if item.strip()]
        return []

    @field_validator("ocr_render_scale")
    @classmethod
    def _validate_ocr_render_scale(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("ocr_render_scale must be greater than 0")
        return float(value)

    @field_validator("ocr_max_concurrency")
    @classmethod
    def _validate_ocr_max_concurrency(cls, value: int) -> int:
        if value < 1:
            raise ValueError("ocr_max_concurrency must be at least 1")
        return int(value)

    @field_validator("redact_threshold", "keep_threshold")
    @classmethod
    def _validate_threshold(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("Threshold must be between 0.0 and 1.0")
        return float(value)

    def active_model_summary(self) -> dict[str, Any]:
        """Return a snapshot dict describing the active pipeline configuration."""
        return {
            "ocr_backend": self.ocr_backend,
            "ocr_model": self.ocr_model if self.ocr_backend == "ollama_vlm" else self.ocr_backend,
            "clean_ocr_markdown": self.clean_ocr_markdown,
            "ocr_auto_orient": self.ocr_auto_orient,
            "detector_backends": list(self.detector_backends),
            "privacy_filter_model": (
                self.privacy_filter_model
                if "privacy_filter" in self.detector_backends
                else None
            ),
            "decision_backend": self.decision_backend,
            "laya_model": self.laya_model if self.decision_backend == "laya" else None,
            "ollama_base_url": self.ollama_base_url,
            "ollama_model": self.ollama_model,
            "ollama_review_only": self.ollama_review_only,
            "redact_threshold": self.redact_threshold,
            "keep_threshold": self.keep_threshold,
            "review_log_enabled": self.review_log_enabled,
            "review_log_mode": self.review_log_mode,
            "review_log_format": self.review_log_format,
            "review_log_path": str(self.review_log_path),
            "policies_path": str(self.policies_path),
            "custom_rules_path": str(self.custom_rules_path),
        }


@lru_cache(maxsize=1)
def get_settings() -> SitrSettings:
    """Return a cached SitrSettings instance."""
    return SitrSettings()
