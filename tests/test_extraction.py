from __future__ import annotations

import json

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from papertriage.cli import app
from papertriage.extraction import (
    DomainProfile,
    EvidenceSpan,
    ExtractionBundle,
    FieldDefinition,
    FieldValue,
    Observation,
    PaperRecord,
    StudyEntity,
    load_profile,
    validate_extraction,
)
from papertriage.ingestion.document import DocumentTable, TableCell
from papertriage.source import read_source


def make_source(tmp_path):
    import pymupdf

    path = tmp_path / "source.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text(
            (72, 72),
            "Study type: empirical. Study area: Bohai Sea. Production: 250 t.",
        )
        pdf.save(path)
    return read_source(path)


def make_profile() -> DomainProfile:
    return DomainProfile(
        profile_id="environmental_science",
        version="1.0",
        description="Test profile",
        paper_fields={
            "study_type": FieldDefinition(
                label="Study type",
                description="Study design",
                data_type="enum",
                required=True,
                allowed_values=["empirical", "modelling"],
            )
        },
        entity_fields={
            "study_area": FieldDefinition(
                label="Study area",
                description="Named study area",
                data_type="text",
                required=True,
            )
        },
        observation_fields={
            "production": FieldDefinition(
                label="Production",
                description="Reported production",
                data_type="number",
                canonical_unit="t",
            )
        },
    )


def make_bundle(source, *, production_value=250, production_unit="t", area_quote="Study area: Bohai Sea."):
    document = source.document
    assert document is not None
    block = document.pages[0].blocks[0]
    evidence = [
        EvidenceSpan(
            evidence_id="EV1",
            document_sha256=document.sha256,
            page_number=1,
            block_id=block.block_id,
            quote="Study type: empirical.",
            section="abstract",
        ),
        EvidenceSpan(
            evidence_id="EV2",
            document_sha256=document.sha256,
            page_number=1,
            block_id=block.block_id,
            quote=area_quote,
            section="study area",
        ),
        EvidenceSpan(
            evidence_id="EV3",
            document_sha256=document.sha256,
            page_number=1,
            block_id=block.block_id,
            quote="Production: 250 t.",
            section="results",
        ),
    ]
    return ExtractionBundle(
        profile_id="environmental_science",
        profile_version="1.0",
        source_sha256=document.sha256,
        paper=PaperRecord(
            paper_id="P001",
            title="Synthetic coastal study",
            fields={
                "study_type": FieldValue(
                    raw_value="empirical",
                    status="reported",
                    evidence_ids=["EV1"],
                )
            },
        ),
        entities=[
            StudyEntity(
                entity_id="P001_E01",
                entity_type="study_area",
                label="Bohai Sea",
                fields={
                    "study_area": FieldValue(
                        raw_value="Bohai Sea",
                        status="reported",
                        evidence_ids=["EV2"],
                    )
                },
            )
        ],
        observations=[
            Observation(
                observation_id="P001_E01_O01",
                entity_id="P001_E01",
                observation_type="measurement",
                fields={
                    "production": FieldValue(
                        raw_value=production_value,
                        normalized_value=production_value,
                        unit=production_unit,
                        status="reported",
                        evidence_ids=["EV3"],
                    )
                },
            )
        ],
        evidence=evidence,
    )


def test_extraction_bundle_passes_profile_and_evidence_validation(tmp_path):
    source = make_source(tmp_path)
    report = validate_extraction(make_bundle(source), make_profile(), source.document)

    assert report.valid
    assert report.error_count == 0
    assert report.checked_fields == 3
    assert report.checked_evidence == 3
    assert report.warning_count == 0


def test_validator_rejects_wrong_quote_and_unknown_field(tmp_path):
    source = make_source(tmp_path)
    bundle = make_bundle(source, area_quote="Study area: Yellow Sea.")
    bundle.paper.fields["invented_field"] = FieldValue(
        raw_value="x",
        status="reported",
        evidence_ids=["EV1"],
    )

    report = validate_extraction(bundle, make_profile(), source.document)
    codes = {issue.code for issue in report.issues}

    assert not report.valid
    assert "EVIDENCE_LOCATION_INVALID" in codes
    assert "UNKNOWN_FIELD" in codes


def test_validator_checks_value_type_and_unit_without_silent_conversion(tmp_path):
    source = make_source(tmp_path)
    bundle = make_bundle(source, production_value="250", production_unit="kg")

    report = validate_extraction(bundle, make_profile(), source.document)
    codes = {issue.code for issue in report.issues}

    assert not report.valid
    assert "FIELD_TYPE_MISMATCH" in codes
    assert "UNIT_NORMALIZATION_REQUIRED" in codes


def test_conflicting_status_requires_two_evidence_ids():
    with pytest.raises(ValidationError, match="at least two distinct evidence IDs"):
        FieldValue(
            raw_value=[10, 12],
            status="conflicting",
            evidence_ids=["EV1"],
        )


def test_not_reported_is_distinct_from_zero_and_empty_value():
    value = FieldValue(status="not_reported")
    assert value.raw_value is None
    assert value.status == "not_reported"
    with pytest.raises(ValidationError, match="cannot contain values"):
        FieldValue(raw_value=0, status="not_reported")


def test_table_cell_evidence_is_located_by_table_row_and_column(tmp_path):
    source = make_source(tmp_path)
    document = source.document
    page = document.pages[0]
    table = DocumentTable(
        table_id="T001",
        page_number=1,
        row_count=2,
        column_count=2,
        cells=[
            TableCell(row_index=1, column_index=1, text="Scenario"),
            TableCell(row_index=1, column_index=2, text="Production"),
            TableCell(row_index=2, column_index=1, text="S1"),
            TableCell(row_index=2, column_index=2, text="250 t"),
        ],
    )
    updated_page = page.model_copy(update={
        "tables": [table],
        "quality": page.quality.model_copy(update={"table_count": 1}),
    })
    updated_document = document.model_copy(update={"pages": [updated_page]})
    bundle = make_bundle(source)
    bundle.evidence[2] = EvidenceSpan(
        evidence_id="EV3",
        document_sha256=document.sha256,
        page_number=1,
        table_id="T001",
        row_index=2,
        column_index=2,
        quote="250 t",
        locator_kind="table_cell",
    )

    report = validate_extraction(bundle, make_profile(), updated_document)
    assert report.valid


def test_validate_cli_reads_profile_and_extraction_json(tmp_path):
    source = make_source(tmp_path)
    bundle = make_bundle(source)
    extraction_path = tmp_path / "extraction.json"
    extraction_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")
    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text(
        """
profile_id: environmental_science
version: "1.0"
description: Test profile
paper_fields:
  study_type:
    label: Study type
    description: Study design
    data_type: enum
    required: true
    allowed_values: [empirical, modelling]
entity_fields:
  study_area:
    label: Study area
    description: Named study area
    data_type: text
    required: true
observation_fields:
  production:
    label: Production
    description: Reported production
    data_type: number
    canonical_unit: t
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        ["validate", str(tmp_path / "source.pdf"), str(extraction_path), "--profile", str(profile_path)],
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["valid"] is True



def test_starter_environmental_profile_loads():
    from pathlib import Path

    profile = load_profile(Path("profiles/environmental_science/profile.yaml"))
    assert profile.profile_id == "environmental_science"
    assert "study_type" in profile.paper_fields
    assert "value" in profile.observation_fields
    assert "unit" in profile.observation_fields
