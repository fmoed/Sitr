"""Abstract base class for Sitr OCR / document-to-Markdown backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path


class OCRBackend(ABC):
    """Converts a document file (PDF, image, Markdown, text) into raw Markdown."""

    name: str = "base"

    @abstractmethod
    def extract_markdown(self, path: Path) -> str:
        """Extract clean Markdown text from ``path``."""
