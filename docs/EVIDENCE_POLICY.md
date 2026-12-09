# RTPR evidence policy

## Evidence is field-level

Every reported or inferred field must reference one or more `EvidenceSpan` records. An evidence span records the source PDF hash, physical page number (1-based), quote, and one locator:

- `text_block`: a stable parser block ID;
- `table_cell`: a table ID plus 1-based row and column;
- `page_region`: a bounding box on the source page.

Where available, evidence also records section, bounding box, table ID, row, and column metadata.

## Verification performed by this release

The extraction validator checks:

1. the evidence source hash equals the parsed document hash;
2. the page exists;
3. the referenced block/table/cell exists on that page;
4. the normalized quote appears in the referenced text block or table cell.

Normalization handles Unicode NFC, common ligatures, soft hyphens, whitespace, and line-break hyphenation through the existing RTPR normalizer.

## What verification does not establish

An exact quote match does not establish that:

- the field interpretation is scientifically correct;
- a number has been assigned to the correct scenario or denominator;
- the unit conversion is valid;
- a causal claim is identified;
- a secondary citation supports the original result;
- the selected table row or figure is interpreted correctly.

These questions require semantic review, deterministic domain rules, or human adjudication.

## Audit trail

Do not overwrite the model's raw output when a reviewer changes a value. Preserve the original extraction, validation report, reviewer decision, corrected value, reviewer identity, timestamp, and reason as separate versioned records. The current release defines the source and extraction contracts; a persistent review-history store is a later milestone.
