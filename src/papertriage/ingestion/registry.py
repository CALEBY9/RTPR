from __future__ import annotations

from importlib.metadata import entry_points
from pathlib import Path

from .adapters.base import ParserAdapter
from .adapters.pymupdf import PyMuPDFAdapter
from .document import DocumentModel


class ParserRegistry:
    """Named parser registry with optional third-party entry-point discovery."""

    def __init__(self) -> None:
        self._adapters: dict[str, ParserAdapter] = {}

    def register(self, adapter: ParserAdapter, *, replace: bool = False) -> None:
        if adapter.name in self._adapters and not replace:
            raise ValueError(f"parser already registered: {adapter.name}")
        self._adapters[adapter.name] = adapter

    def load_entry_points(self) -> None:
        for entry_point in entry_points(group="rtpr.parsers"):
            adapter_factory = entry_point.load()
            if isinstance(adapter_factory, type) or (
                callable(adapter_factory) and not hasattr(adapter_factory, "parse")
            ):
                adapter = adapter_factory()
            else:
                adapter = adapter_factory
            self.register(adapter, replace=True)

    def names(self) -> list[str]:
        return sorted(self._adapters)

    def parse(self, name: str, path: Path) -> DocumentModel:
        adapter = self._adapters.get(name)
        if adapter is None:
            self.load_entry_points()
            adapter = self._adapters.get(name)
        if adapter is None:
            raise ValueError(f"unknown parser {name!r}; available parsers: {', '.join(self.names())}")
        return adapter.parse(path)


DEFAULT_PARSER_REGISTRY = ParserRegistry()
DEFAULT_PARSER_REGISTRY.register(PyMuPDFAdapter())
