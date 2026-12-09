"""Built-in and optional document parser adapters."""

from .base import ParserAdapter
from .pymupdf import PyMuPDFAdapter

__all__ = ["ParserAdapter", "PyMuPDFAdapter"]
