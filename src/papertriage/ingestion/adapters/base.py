from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..document import DocumentModel


class ParserAdapter(Protocol):
    """Adapter contract: convert a source document into RTPR's stable model."""

    name: str

    def parse(self, path: Path) -> DocumentModel:
        """Parse a PDF without discarding source-page and locator information."""
        ...
