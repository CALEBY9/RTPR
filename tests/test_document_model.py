from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
from typer.testing import CliRunner

from papertriage.cli import app
from papertriage.demo import DemoRouter
from papertriage.engine import Engine, resource
from papertriage.ingestion.adapters.pymupdf import PyMuPDFAdapter
from papertriage.ingestion.registry import ParserRegistry
from papertriage.schema import Anchor
from papertriage.source import Source, read_source


def make_pdf(path: Path, text: str | None = "Abstract\nA synthetic coastal study.") -> Path:
    with pymupdf.open() as document:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
        document.save(path)
    return path


def test_read_source_keeps_document_coordinates_and_legacy_context(tmp_path):
    pdf = make_pdf(tmp_path / "paper.pdf")
    source = read_source(pdf)

    assert source.document is not None
    assert source.document.parser_name == "pymupdf"
    assert source.document.page_count == 1
    block = source.document.pages[0].blocks[0]
    assert block.block_id.startswith("p0001b")
    assert block.bbox is not None
    assert block.bbox.x1 >= block.bbox.x0

    context = source.context("audit", 5000)
    assert context["snippets"][0]["block_id"] == block.block_id
    assert context["snippets"][0]["bbox"]["x0"] == block.bbox.x0


def test_source_fixture_constructor_remains_compatible():
    source = Source("fixture.pdf", "fixture-hash", "Fixture", (("Abstract", "A study."),))
    assert source.document is not None
    assert source.document.parser_name == "synthetic-fixture"
    assert source.context("audit", 1000)["snippets"]


def test_blank_page_is_reported_as_ocr_candidate(tmp_path):
    pdf = make_pdf(tmp_path / "blank.pdf", text=None)
    document = PyMuPDFAdapter().parse(pdf)

    assert document.page_count == 1
    assert document.pages[0].quality.is_empty
    assert document.pages[0].quality.ocr_suggested
    assert document.pages[0].quality.status == "empty"
    with pytest.raises(ValueError, match="OCR-processed"):
        read_source(pdf)


def test_parser_registry_rejects_duplicate_names():
    registry = ParserRegistry()
    adapter = PyMuPDFAdapter()
    registry.register(adapter)
    with pytest.raises(ValueError, match="already registered"):
        registry.register(adapter)


def test_inspect_command_exports_document_json(tmp_path):
    pdf = make_pdf(tmp_path / "paper.pdf")
    result = CliRunner().invoke(app, ["inspect", str(pdf)])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["parser_name"] == "pymupdf"
    assert payload["pages"][0]["blocks"][0]["bbox"] is not None



def test_parser_version_is_part_of_triage_cache_fingerprint(tmp_path):
    import yaml

    pdf = make_pdf(tmp_path / "paper.pdf")
    source = read_source(pdf)
    anchor = Anchor.model_validate(yaml.safe_load(resource("anchor.yaml")))
    engine = Engine(anchor, DemoRouter())
    first = engine.fingerprint_for(source)

    assert source.document is not None
    changed_document = source.document.model_copy(update={"parser_version": "changed-parser"})
    changed_source = Source(
        source.name,
        source.sha256,
        source.title,
        source.pages,
        changed_document,
    )
    assert engine.fingerprint_for(changed_source) != first
