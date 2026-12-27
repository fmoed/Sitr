"""Abstract base class for Sitr OCR / document-to-Markdown backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class OCRExtractionResult:
    """Extracted Markdown paired with per-page readability diagnostics."""

    markdown: str
    unreadable_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class OCRBackend(ABC):
    """Converts a document file (PDF, image, Markdown, text) into raw Markdown."""

    name: str = "base"

    @abstractmethod
    def extract_markdown(self, path: Path) -> str:
        """Extract clean Markdown text from ``path``."""

    def extract_with_diagnostics(self, path: Path) -> OCRExtractionResult:
        """Extract Markdown and optional page-readability diagnostics."""
        return OCRExtractionResult(markdown=self.extract_markdown(path))
