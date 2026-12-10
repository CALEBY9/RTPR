from __future__ import annotations

import pymupdf
import pytest

from papertriage.webapp.materials import (
    MaterialError,
    list_local_files,
    load_material,
    material_context_coverage,
    read_local_paths,
    verify_local_evidence,
    verify_local_evidence_payload,
)


def test_reads_markdown_with_line_locators():
    material = load_material("project.md", b"# Project\nWe use spatial block cross-validation.\n")
    assert material.kind == "text"
    assert material.excerpts[0].locator.startswith("行 ")
    assert "spatial block" in material.text


def test_reads_pdf_with_physical_page_locator():
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "The study uses spatial block cross-validation.")
        content = pdf.tobytes()
    material = load_material("local-study.pdf", content)
    assert any("PDF 第 1 页" in item.locator for item in material.excerpts)


def test_rejects_unsupported_local_file():
    with pytest.raises(MaterialError) as error:
        load_material("archive.exe", b"not supported")
    assert error.value.code == "unsupported_local_file"


def test_rejects_oversized_local_file(monkeypatch):
    monkeypatch.setattr("papertriage.webapp.materials.MAX_FILE_BYTES", 4)
    with pytest.raises(MaterialError) as error:
        load_material("notes.md", b"12345")
    assert error.value.code == "local_file_too_large"


def test_local_evidence_requires_correct_source_and_quote():
    material = load_material("project.md", b"Current project uses random train-test splitting.")
    excerpt = material.excerpts[0]
    assert verify_local_evidence(
        [material], material.source_id, excerpt.locator, "Current project uses random train-test splitting."
    )
    assert not verify_local_evidence([material], material.source_id, excerpt.locator, "We use deep learning.")
    assert not verify_local_evidence([material], "L-not-a-real-id", excerpt.locator, "Current project")


def test_local_directory_selection_is_root_confined(tmp_path):
    root = tmp_path / "research"
    root.mkdir()
    (root / "draft.md").write_text("Research question and methods.", encoding="utf-8")
    (tmp_path / "outside.md").write_text("private", encoding="utf-8")
    listed = list_local_files(root)
    assert [item["path"] for item in listed] == ["draft.md"]
    loaded = read_local_paths(root, ["draft.md"])
    assert loaded[0][0] == "draft.md"
    with pytest.raises(MaterialError) as error:
        read_local_paths(root, ["../outside.md"])
    assert error.value.code == "local_path_invalid"


def test_local_directory_rejects_symlink_escape(tmp_path):
    root = tmp_path / "research"
    root.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("secret", encoding="utf-8")
    (root / "escape.md").symlink_to(outside)
    with pytest.raises(MaterialError):
        read_local_paths(root, ["escape.md"])



def test_context_coverage_flags_truncation():
    material = load_material("project.md", ("research evidence line\\n" * 20).encode("utf-8"))
    coverage = material_context_coverage([material], max_chars=25)
    assert coverage["context_truncated"] is True
    assert coverage["included_chars"] < coverage["available_chars"]


def test_material_marks_parser_excerpt_limit_as_possible_truncation():
    content = ("line\n" * (35 * 41)).encode("utf-8")
    material = load_material("long-project.md", content)
    assert material.possibly_truncated is True



def test_local_evidence_must_be_present_in_model_context_not_only_source_file():
    material = load_material("project.md", b"Visible evidence. Hidden but real evidence.")
    excerpt = material.excerpts[0]
    payload = [{
        "source_id": material.source_id,
        "name": "project.md",
        "excerpts": [{
            "locator": excerpt.locator,
            "text": "Visible evidence.",
        }],
    }]
    assert verify_local_evidence_payload(payload, material.source_id, "project.md", excerpt.locator, "Visible evidence.")
    assert not verify_local_evidence_payload(payload, material.source_id, "project.md", excerpt.locator, "Hidden but real evidence.")
