"""Document ingestion and parser adapters for RTPR."""

from .document import (
    BoundingBox,
    DocumentBlock,
    DocumentModel,
    DocumentPage,
    DocumentTable,
    FigureReference,
    PageQuality,
    TableCell,
)
from .registry import DEFAULT_PARSER_REGISTRY, ParserRegistry

__all__ = [
    "BoundingBox",
    "DEFAULT_PARSER_REGISTRY",
    "DocumentBlock",
    "DocumentModel",
    "DocumentPage",
    "DocumentTable",
    "FigureReference",
    "PageQuality",
    "ParserRegistry",
    "TableCell",
]
