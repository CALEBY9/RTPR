# RTPR extraction data contract

## Hierarchy

```text
PaperRecord
  ├── paper-level fields
  ├── StudyEntity[]
  │     └── entity-level fields
  └── Observation[]
        ├── entity_id
        ├── scenario / time metadata
        └── observation-level fields

FieldValue
  ├── raw_value
  ├── normalized_value
  ├── unit
  ├── status
  └── evidence_ids[] -> EvidenceSpan[]
```

A paper may contain multiple study entities. An entity may have multiple observations. This prevents values from different locations, scenarios, experiments, or time periods from being collapsed into one paper-level row.

## Field statuses

| Status | Meaning | Value/evidence requirements |
| --- | --- | --- |
| `reported` | Explicitly reported by the source | Raw value and at least one evidence ID |
| `not_reported` | Relevant material was checked; source did not report the field | No value or evidence ID |
| `ambiguous` | Source evidence admits multiple interpretations | At least one evidence ID |
| `conflicting` | Source locations report incompatible values | At least two evidence IDs |
| `not_applicable` | Field does not apply to this entity or observation | No value or evidence ID |
| `unreadable` | Source content could not be reliably read | Note required; no value |
| `inferred` | Value was derived from cited source information | Value, evidence, and derivation note |

Do not use zero, an empty string, or a guessed value to represent missing information.

## Domain profiles

A profile defines the allowed fields separately for papers, entities, and observations. Each field definition can specify:

- `data_type`: text, integer, number, boolean, enum, list, or object.
- `required`: whether the field key must be represented.
- `allowed_values`: controlled vocabulary for enum-like fields.
- `canonical_unit`: preferred unit label.
- `aliases`: alternate field labels found in source material.

The included `profiles/environmental_science/profile.yaml` is a starter profile, not a universal environmental-science codebook. The [extraction template](../examples/extraction_template.json) shows the expected JSON shape; replace its placeholders before validation. Researchers should version and freeze a profile before a formal extraction run.

## Validation

`triage validate` checks:

- profile ID and version;
- source PDF SHA-256;
- required and unknown fields;
- field value types and allowed values;
- entity and observation identifiers;
- evidence references and evidence IDs;
- page, block, table, row, and column locators;
- exact normalized quote presence at the declared locator;
- missing or non-canonical unit metadata.

A passing report indicates structural and lexical provenance checks passed. Scientific interpretation, causal strength, and semantic claim support still require independent review.
