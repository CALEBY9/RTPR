# RTPR architecture

## Scope

RTPR keeps its original research-driven triage workflow and adds a reusable document-ingestion and field-extraction foundation. The new modules are additive: the existing `triage run`, `triage verify`, and `triage digest` commands remain available.

## Main layers

1. **Research configuration**: the Anchor Card describes the research question, current pipeline, vulnerabilities, and exclusion rules.
2. **Document ingestion**: parser adapters convert source files into a stable `DocumentModel` containing pages, text blocks, coordinates, table cells, figure captions, and page-level parse-quality flags.
3. **Triage**: the existing screen/audit engine evaluates a paper against the Anchor Card.
4. **Extraction contract**: `PaperRecord`, `StudyEntity`, `Observation`, and `FieldValue` represent multi-object, multi-record scientific data.
5. **Evidence and validation**: each field references one or more `EvidenceSpan` records. Validation checks source identity, locator integrity, profile fields, data types, enum constraints, and unit metadata.
6. **Human review and export**: validation issues are machine-readable. A later UI can consume the same contracts without changing the extraction model.

## Parser adapter contract

A parser implements `ParserAdapter.parse(path: Path) -> DocumentModel` and exposes a stable `name`. The built-in adapter is PyMuPDF. Third-party adapters can be registered programmatically or through the `rtpr.parsers` Python entry-point group.

The current release does not bundle MinerU, GROBID, Docling, or an OCR runtime. Their adapters can be added independently and should be benchmarked against the same real-PDF fixture set before becoming defaults.

## Data flow

```text
PDF
  -> ParserRegistry
  -> DocumentModel
      -> existing Triage Engine
      -> Field Extraction (profile-driven)
          -> ExtractionBundle
          -> EvidenceSpan references
          -> validate_extraction()
          -> ValidationReport
```

## Compatibility

The legacy `Source` interface is retained. It now carries a `DocumentModel` while preserving the `name`, `sha256`, `title`, `pages`, `blank_pages`, `snippets()`, and `context()` behavior used by the original triage engine and tests.

The legacy triage report schema remains unchanged in this release. Extraction bundles have their own `schema_version` and profile version so they can evolve independently.

## Design boundaries

- Parsing and model inference are separate. A parser failure must not be disguised as an LLM extraction result.
- Field values preserve raw and normalized representations separately.
- Missing, unreadable, ambiguous, conflicting, not-applicable, and inferred values have distinct statuses.
- Evidence verification proves that quoted text is present at a declared source location. It does not prove that the quote semantically supports the scientific claim.
- Unit mismatches are reported; this release does not perform automatic unit conversion.
- Model confidence is not treated as calibrated accuracy.
