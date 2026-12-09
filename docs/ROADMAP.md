# RTPR roadmap

## v0.2.0: document and extraction contracts

- [x] Stable document model with page, block, coordinate, table, caption, and parse-quality metadata.
- [x] PyMuPDF parser adapter and parser registry.
- [x] Paper/entity/observation/field extraction data contracts.
- [x] Field-level evidence spans and deterministic source-locator validation.
- [x] Domain profile and extraction validation CLI.
- [x] Unit tests and GitHub Actions CI workflow.

## v0.3: document intelligence

- Add and benchmark a MinerU adapter for layout-aware PDF parsing and OCR.
- Add XML/JATS and GROBID adapters for publisher-native article structure and metadata.
- Improve table header, footnote, multi-page table, and figure-caption association.
- Add reading-order and parse-quality benchmark fixtures.

## v0.4: model-assisted extraction

- Add entity detection and field extraction tasks driven by DomainProfile.
- Add targeted field retry and conflict-resolution policies.
- Add token-aware context budgeting and model-call telemetry.
- Preserve raw model responses and per-field extraction provenance.

## v0.5: human review and evaluation

- Add SQLite storage and resumable batch runs.
- Add a PDF/field side-by-side review UI with immutable review history.
- Create a manually annotated real-paper benchmark.
- Report field precision/recall, entity recall, evidence localization, claim-support rate, cost, and latency.

## v1.0: research intelligence platform

- Multi-project profile management.
- Optional PostgreSQL backend and API.
- Zotero integration and scheduled literature monitoring.
- Versioned exports for CSV, JSONL, and Parquet.

The roadmap is a plan, not a claim that later milestones are implemented.
