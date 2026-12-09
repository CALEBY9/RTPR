from __future__ import annotations\n\n# ruff: noqa: I001

from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

import yaml

from .ingestion.document import BoundingBox, DocumentModel
from .schema import Record
from .verify import normalize


FieldStatus = Literal[
    "reported",
    "not_reported",
    "ambiguous",
    "conflicting",
    "not_applicable",
    "unreadable",
    "inferred",
]
FieldType = Literal["text", "integer", "number", "boolean", "enum", "list", "object"]


class FieldValue(Record):
    raw_value: Any = None
    normalized_value: Any = None
    unit: str | None = None
    status: FieldStatus
    evidence_ids: list[str] = Field(default_factory=list)
    note: str | None = None
    derivation_note: str | None = None

    @model_validator(mode="after")
    def status_has_consistent_provenance(self):
        has_value = self.raw_value is not None or self.normalized_value is not None
        if self.status == "reported" and (self.raw_value is None or not self.evidence_ids):
            raise ValueError("reported fields require a raw value and at least one evidence ID")
        if self.status == "inferred" and (
            self.raw_value is None or not self.evidence_ids or not self.derivation_note
        ):
            raise ValueError("inferred fields require a value, evidence, and derivation_note")
        if self.status == "ambiguous" and not self.evidence_ids:
            raise ValueError("ambiguous fields require supporting evidence")
        if self.status == "conflicting" and len(set(self.evidence_ids)) < 2:
            raise ValueError("conflicting fields require at least two distinct evidence IDs")
        if self.status in {"not_reported", "not_applicable"} and (has_value or self.evidence_ids):
            raise ValueError(f"{self.status} fields cannot contain values or evidence IDs")
        if self.status == "unreadable" and (has_value or not self.note):
            raise ValueError("unreadable fields require a note and cannot contain a value")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence IDs must be unique within a field")
        return self


class EvidenceSpan(Record):
    evidence_id: str
    document_sha256: str
    page_number: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=2000)
    section: str | None = None
    block_id: str | None = None
    table_id: str | None = None
    row_index: int | None = Field(default=None, ge=1)
    column_index: int | None = Field(default=None, ge=1)
    bbox: BoundingBox | None = None
    locator_kind: Literal["text_block", "table_cell", "page_region"] = "text_block"

    @model_validator(mode="after")
    def locator_is_complete(self):
        if self.locator_kind == "text_block" and not self.block_id:
            raise ValueError("text_block evidence requires block_id")
        if self.locator_kind == "table_cell" and not all(
            (self.table_id, self.row_index, self.column_index)
        ):
            raise ValueError("table_cell evidence requires table_id, row_index, and column_index")
        if self.locator_kind == "page_region" and self.bbox is None:
            raise ValueError("page_region evidence requires bbox")
        return self


class PaperRecord(Record):
    paper_id: str
    title: str
    doi: str | None = None
    year: int | None = Field(default=None, ge=1600, le=2200)
    fields: dict[str, FieldValue] = Field(default_factory=dict)


class StudyEntity(Record):
    entity_id: str
    entity_type: str
    label: str
    fields: dict[str, FieldValue] = Field(default_factory=dict)


class Observation(Record):
    observation_id: str
    entity_id: str
    observation_type: str = "measurement"
    scenario_id: str | None = None
    observed_at: str | None = None
    fields: dict[str, FieldValue] = Field(default_factory=dict)


class ExtractionBundle(Record):
    schema_version: str = "1.0"
    profile_id: str
    profile_version: str
    source_sha256: str
    paper: PaperRecord
    entities: list[StudyEntity] = Field(default_factory=list)
    observations: list[Observation] = Field(default_factory=list)
    evidence: list[EvidenceSpan] = Field(default_factory=list)


class FieldDefinition(Record):
    label: str
    description: str
    data_type: FieldType
    required: bool = False
    allowed_values: list[str] = Field(default_factory=list)
    canonical_unit: str | None = None
    aliases: list[str] = Field(default_factory=list)


class DomainProfile(Record):
    profile_id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,47}$")
    version: str
    description: str
    paper_fields: dict[str, FieldDefinition] = Field(default_factory=dict)
    entity_fields: dict[str, FieldDefinition] = Field(default_factory=dict)
    observation_fields: dict[str, FieldDefinition] = Field(default_factory=dict)


class ValidationIssue(Record):
    severity: Literal["error", "warning"]
    code: str
    message: str
    scope: str | None = None
    owner_id: str | None = None
    field_name: str | None = None
    evidence_id: str | None = None


class ValidationReport(Record):
    valid: bool
    profile_id: str
    profile_version: str
    source_sha256: str
    checked_fields: int
    checked_evidence: int
    error_count: int
    warning_count: int
    issues: list[ValidationIssue] = Field(default_factory=list)


def load_profile(path: Path) -> DomainProfile:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
        return DomainProfile.model_validate(raw)
    except yaml.YAMLError as error:
        raise ValueError(f"invalid profile YAML in {path}: {type(error).__name__}") from None


def _matches_type(value: Any, data_type: FieldType) -> bool:
    if data_type == "text":
        return isinstance(value, str)
    if data_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if data_type == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if data_type == "boolean":
        return isinstance(value, bool)
    if data_type == "enum":
        return isinstance(value, str)
    if data_type == "list":
        return isinstance(value, list)
    if data_type == "object":
        return isinstance(value, dict)
    return False


def _contains_quote(quote: str, candidate: str) -> bool:
    return normalize(quote) in normalize(candidate)


def _boxes_overlap(first: BoundingBox, second: BoundingBox) -> bool:
    return not (
        first.x1 < second.x0
        or second.x1 < first.x0
        or first.y1 < second.y0
        or second.y1 < first.y0
    )


def _evidence_is_located(evidence: EvidenceSpan, document: DocumentModel) -> tuple[bool, str]:
    if evidence.document_sha256 != document.sha256:
        return False, "evidence document hash does not match the source PDF"
    if evidence.page_number > document.page_count:
        return False, "evidence page is outside the source PDF"
    page = document.pages[evidence.page_number - 1]
    if evidence.bbox is not None and page.width is not None and page.height is not None:
        box = evidence.bbox
        if box.x0 < 0 or box.y0 < 0 or box.x1 > page.width or box.y1 > page.height:
            return False, "evidence bounding box falls outside the referenced PDF page"

    if evidence.locator_kind == "text_block":
        block = document.block_index.get(evidence.block_id or "")
        if block is None:
            return False, "evidence block_id was not found in the parsed document"
        if block.page_number != evidence.page_number:
            return False, "evidence block_id belongs to a different page"
        if not _contains_quote(evidence.quote, block.text):
            return False, "quoted text was not found in the referenced text block"
        if evidence.bbox and block.bbox and not _boxes_overlap(evidence.bbox, block.bbox):
            return False, "evidence bounding box does not overlap the referenced text block"
        return True, ""

    if evidence.locator_kind == "table_cell":
        table = document.table_index.get(evidence.table_id or "")
        if table is None:
            return False, "evidence table_id was not found in the parsed document"
        if table.page_number != evidence.page_number:
            return False, "evidence table belongs to a different page"
        cell = next(
            (
                item for item in table.cells
                if item.row_index == evidence.row_index
                and item.column_index == evidence.column_index
            ),
            None,
        )
        if cell is None:
            return False, "evidence row/column does not exist in the referenced table"
        if not _contains_quote(evidence.quote, cell.text):
            return False, "quoted text was not found in the referenced table cell"
        if evidence.bbox and cell.bbox and not _boxes_overlap(evidence.bbox, cell.bbox):
            return False, "evidence bounding box does not overlap the referenced table cell"
        return True, ""

    block_matches = [
        block for block in page.blocks
        if _contains_quote(evidence.quote, block.text)
        and block.bbox is not None
        and _boxes_overlap(evidence.bbox, block.bbox)
    ]
    cell_matches = [
        cell for table in page.tables for cell in table.cells
        if _contains_quote(evidence.quote, cell.text)
        and cell.bbox is not None
        and _boxes_overlap(evidence.bbox, cell.bbox)
    ]
    if block_matches or cell_matches:
        return True, ""
    return False, "quoted text was not found inside the referenced page region"


def validate_extraction(
    bundle: ExtractionBundle,
    profile: DomainProfile,
    document: DocumentModel,
) -> ValidationReport:
    issues: list[ValidationIssue] = []
    checked_fields = 0

    def add(
        severity: Literal["error", "warning"],
        code: str,
        message: str,
        *,
        scope: str | None = None,
        owner_id: str | None = None,
        field_name: str | None = None,
        evidence_id: str | None = None,
    ) -> None:
        issues.append(ValidationIssue(
            severity=severity,
            code=code,
            message=message,
            scope=scope,
            owner_id=owner_id,
            field_name=field_name,
            evidence_id=evidence_id,
        ))

    if bundle.profile_id != profile.profile_id:
        add("error", "PROFILE_ID_MISMATCH", "extraction profile_id does not match the selected profile")
    if bundle.profile_version != profile.version:
        add("error", "PROFILE_VERSION_MISMATCH", "extraction profile_version does not match the selected profile")
    if bundle.source_sha256 != document.sha256:
        add("error", "SOURCE_HASH_MISMATCH", "extraction source hash does not match the parsed PDF")

    evidence_by_id: dict[str, EvidenceSpan] = {}
    for evidence in bundle.evidence:
        if evidence.evidence_id in evidence_by_id:
            add("error", "DUPLICATE_EVIDENCE_ID", "evidence_id must be unique", evidence_id=evidence.evidence_id)
        else:
            evidence_by_id[evidence.evidence_id] = evidence
        located, reason = _evidence_is_located(evidence, document)
        if not located:
            add("error", "EVIDENCE_LOCATION_INVALID", reason, evidence_id=evidence.evidence_id)

    referenced_evidence: set[str] = set()

    def validate_scope(
        scope: str,
        owner_id: str,
        values: dict[str, FieldValue],
        definitions: dict[str, FieldDefinition],
    ) -> None:
        nonlocal checked_fields
        for field_name, definition in definitions.items():
            if definition.required and field_name not in values:
                add(
                    "error",
                    "REQUIRED_FIELD_MISSING",
                    "required field is absent; represent an examined absence as not_reported",
                    scope=scope,
                    owner_id=owner_id,
                    field_name=field_name,
                )

        for field_name, field_value in values.items():
            checked_fields += 1
            definition = definitions.get(field_name)
            if definition is None:
                add(
                    "error",
                    "UNKNOWN_FIELD",
                    "field is not defined in the selected domain profile",
                    scope=scope,
                    owner_id=owner_id,
                    field_name=field_name,
                )
                continue

            for value_label, value in (
                ("raw_value", field_value.raw_value),
                ("normalized_value", field_value.normalized_value),
            ):
                if value is not None and not _matches_type(value, definition.data_type):
                    add(
                        "error",
                        "FIELD_TYPE_MISMATCH",
                        f"{value_label} does not match profile type {definition.data_type}",
                        scope=scope,
                        owner_id=owner_id,
                        field_name=field_name,
                    )

            comparable = (
                field_value.normalized_value
                if field_value.normalized_value is not None
                else field_value.raw_value
            )
            if (
                definition.allowed_values
                and comparable is not None
                and comparable not in definition.allowed_values
            ):
                    add(
                        "error",
                        "VALUE_OUTSIDE_ENUM",
                        f"value is not in allowed_values for {field_name}",
                        scope=scope,
                        owner_id=owner_id,
                        field_name=field_name,
                    )

            if definition.canonical_unit and field_value.unit:
                if field_value.unit != definition.canonical_unit:
                    add(
                        "warning",
                        "UNIT_NORMALIZATION_REQUIRED",
                        f"unit {field_value.unit!r} differs from canonical unit {definition.canonical_unit!r}; no conversion was performed",
                        scope=scope,
                        owner_id=owner_id,
                        field_name=field_name,
                    )
            elif definition.data_type in {"integer", "number"} and comparable is not None and not field_value.unit:
                add(
                    "warning",
                    "UNIT_NOT_RECORDED",
                    "numeric field has no recorded unit",
                    scope=scope,
                    owner_id=owner_id,
                    field_name=field_name,
                )

            for evidence_id in field_value.evidence_ids:
                referenced_evidence.add(evidence_id)
                if evidence_id not in evidence_by_id:
                    add(
                        "error",
                        "EVIDENCE_REFERENCE_MISSING",
                        "field references an evidence_id absent from the bundle",
                        scope=scope,
                        owner_id=owner_id,
                        field_name=field_name,
                        evidence_id=evidence_id,
                    )

    validate_scope("paper", bundle.paper.paper_id, bundle.paper.fields, profile.paper_fields)

    entity_ids = [entity.entity_id for entity in bundle.entities]
    if len(entity_ids) != len(set(entity_ids)):
        add("error", "DUPLICATE_ENTITY_ID", "entity_id values must be unique")
    for entity in bundle.entities:
        validate_scope("entity", entity.entity_id, entity.fields, profile.entity_fields)

    observation_ids = [item.observation_id for item in bundle.observations]
    if len(observation_ids) != len(set(observation_ids)):
        add("error", "DUPLICATE_OBSERVATION_ID", "observation_id values must be unique")
    known_entities = set(entity_ids)
    for observation in bundle.observations:
        if observation.entity_id not in known_entities:
            add(
                "error",
                "OBSERVATION_ENTITY_MISSING",
                "observation references an entity_id absent from the bundle",
                scope="observation",
                owner_id=observation.observation_id,
            )
        validate_scope(
            "observation",
            observation.observation_id,
            observation.fields,
            profile.observation_fields,
        )

    for evidence_id in evidence_by_id:
        if evidence_id not in referenced_evidence:
            add(
                "warning",
                "ORPHAN_EVIDENCE",
                "evidence is present in the bundle but is not referenced by a field",
                evidence_id=evidence_id,
            )

    error_count = sum(issue.severity == "error" for issue in issues)
    warning_count = sum(issue.severity == "warning" for issue in issues)
    return ValidationReport(
        valid=error_count == 0,
        profile_id=profile.profile_id,
        profile_version=profile.version,
        source_sha256=document.sha256,
        checked_fields=checked_fields,
        checked_evidence=len(bundle.evidence),
        error_count=error_count,
        warning_count=warning_count,
        issues=issues,
    )
