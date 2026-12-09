# Reverse Triage of Prior Research (RTPR)

RTPR uses the concrete gaps in an active research project to screen new papers, identify transferable method components, surface arguments that may change a manuscript, and nominate a primary citation position. Version 0.2 adds a stable document model and a profile-driven, evidence-linked extraction contract while retaining the original triage workflow.

## 30-second quick start

Use Python 3.11 or newer.

If you previously installed `papertriage`, use a fresh virtual environment so the old package does not share the `triage` command.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\triage demo
.\.venv\Scripts\triage digest --anchor workspace/demo/anchor.yaml --workspace workspace/demo
```

On macOS or Linux, replace `.\.venv\Scripts\` with `.venv/bin/`. The demo creates five synthetic PDFs and uses scripted model responses. One case deliberately changes 82 to 92 to test whether a near-match is incorrectly accepted. See [the sample outputs](examples/README.md).

## Research-driven triage

```powershell
.\.venv\Scripts\python -m pip install -e ".[models]"
.\.venv\Scripts\triage init --project coastal_monitoring
# Edit anchors/coastal_monitoring.yaml and config/models.yaml
.\.venv\Scripts\triage run ./workspace/inbox_pdfs --anchor ./anchors/coastal_monitoring.yaml
.\.venv\Scripts\triage digest --anchor ./anchors/coastal_monitoring.yaml --since 2026-11-01
```

`init` copies an editable [synthetic project anchor](src/papertriage/resources/anchor.yaml). Define the research question, hypothesis, data and metric conventions, manuscript argument requirements, and one to three major vulnerabilities. Exclusion rules have independent IDs. Existing anchor files are not overwritten.

`run` accepts one PDF or a folder of PDFs and processes files individually. The default [Ollama two-model configuration](config/models.yaml) requires the configured model service to be running. Use `--models` to select another LiteLLM routing file. Each stage has its own model, response mode, and input character budget. Supported response modes are `schema`, `json`, and `prompt`; all outputs are validated locally. Credentials are read from provider environment variables or `api_key_env`. When remote models are used, selected PDF text and the anchor are sent to the configured endpoint. See [LiteLLM structured-output documentation](https://docs.litellm.ai/docs/completion/json_mode).

Use `--prompts DIR` to supply custom `screen.md` and `audit.md`. The defaults are [screen](src/papertriage/resources/screen.md) and [audit](src/papertriage/resources/audit.md).

## Document Intelligence (v0.2)

RTPR now has a parser-adapter boundary and a stable `DocumentModel`. The built-in PyMuPDF adapter preserves:

- PDF SHA-256, title, parser name and parser version;
- physical page numbers, page dimensions and rotation;
- text block IDs, reading order, section hints and bounding boxes;
- detected table rows and cells, table IDs, row/column indexes and available cell coordinates;
- figure-caption references and page-level text/table parse-quality flags.

Inspect a PDF without invoking an LLM:

```powershell
.\.venv\Scripts\triage inspect paper.pdf --out document.json
```

The parser registry supports programmatic adapters and Python entry points in the `rtpr.parsers` group. MinerU, GROBID, and Docling are not bundled in this release. An adapter for one of those tools must be implemented and tested against the same document contract before use.

The current PyMuPDF adapter detects native text and tables. It does not perform OCR. Empty-text pages are marked as OCR candidates. Complex layouts, image-only figures, formula interpretation, and difficult table structures still require a specialized parser and/or human review.

## Profile-driven field extraction contract

RTPR v0.2 defines a structured data contract for multi-object, multi-record extraction:

`PaperRecord -> StudyEntity[] -> Observation[] -> FieldValue -> EvidenceSpan[]`

This separates paper-level metadata, study entities, and observations. Values from different locations, scenarios, experiments, or time periods should not be collapsed into one paper-level row.

A starter profile is provided at [profiles/environmental_science/profile.yaml](profiles/environmental_science/profile.yaml), with a matching [extraction JSON template](examples/extraction_template.json). Replace all source-hash, block-ID, quote, and example-value placeholders before validation. Adapt and version the field dictionary before a formal extraction run.

The extraction contract distinguishes:

- `reported`: source explicitly reports the value;
- `not_reported`: relevant content was checked but the source does not report it;
- `ambiguous`: evidence has multiple plausible interpretations;
- `conflicting`: source locations report incompatible values;
- `not_applicable`: field does not apply;
- `unreadable`: source content could not be read reliably;
- `inferred`: value is derived from cited evidence and has a derivation note.

Each reported or inferred field references one or more evidence IDs. Evidence records retain the PDF hash, page, quote, and a text-block, table-cell, or page-region locator.

Validate an extraction JSON against its original PDF and a profile:

```powershell
.\.venv\Scripts\triage validate paper.pdf extraction.json --profile profiles/environmental_science/profile.yaml
```

The validator checks source identity, profile/version compatibility, required and unknown fields, field types, controlled vocabularies, entity relationships, evidence references, page/block/table locators, and exact normalized quote presence. Unit mismatches are reported; automatic unit conversion is not performed.

A passing validation report means structural and lexical provenance checks passed. It does not prove that a quote semantically supports the field interpretation, that a value was assigned to the correct scenario, or that a causal claim is valid. Those still require domain rules and human review.

See [architecture](docs/ARCHITECTURE.md), [data schema](docs/DATA_SCHEMA.md), and [evidence policy](docs/EVIDENCE_POLICY.md).

## Browser-based ChatGPT drafts and local quote verification

Attach the project anchor and a paper PDF to a ChatGPT conversation, then use the [triage prompt](examples/README.md#web-chatgpt-example). The web analysis can produce a draft and `quotes.json`, which can be checked locally against the same PDF:

```powershell
.\.venv\Scripts\triage verify paper.pdf quotes.json
```

`verify` outputs the PDF SHA-256, verification-policy version, and per-quote status. It exits with code 0 if every quote is an exact match, 2 if any quote fails, and 1 for input or read errors. Evidence type, scientific inference, and claim support still require human review. See [ChatGPT Skills documentation](https://help.openai.com/en/articles/20001066-skills-in-chatgpt).

## Triage evidence and routing

```mermaid
flowchart LR
    A["Anchor Card + PDF"] --> S["Two-stage model screening"]
    S -->|Valid exclusion rule + quote gate| D["D: archive"]
    S -->|Otherwise| T["Method / perspective / citation audit"]
    T --> V["Schema + page-level quote checks"]
    V -->|Decision and primary asset pass| R["A / B / C / D draft"]
    V -->|Key evidence insufficient| P["Pending review"]
    R --> G["A/B action digest"]
```

| Tier | Intended action |
| --- | --- |
| A | Identify a method or validation component that addresses an anchor vulnerability |
| B | Extract a framing, limitation, or conflict that may change the manuscript argument |
| C | Nominate one primary citation slot with an editable draft sentence and applicability caveat |
| D | Record a specific exclusion or contribution mismatch |
| Pending | Review key evidence, page location, or anchor-gap mapping |

- Triage quotes are limited to 25 non-Han words and 40 Han characters. Pages are physical PDF pages, starting at 1. Exact matching is block-specific and preserves numeric signs, decimals, comparison operators, and scientific notation while normalizing whitespace and common ligatures.
- A `run` quote must also occur in the text snippets provided to that model stage. A source-page match outside the model's input is flagged. An initial-screen failure routes to audit; a key audit-evidence failure leaves the tier pending.
- The model labels evidence as observed, simulated, secondary citation, theoretical, or unknown, and assigns an inference strength. Human review must still check figures, tables, units, evidence type, causal strength, and whether the quote supports the claim.
- Scanned PDFs need OCR before the existing triage model workflow. Complex two-column layouts, figures, and formulas require inspection of the original page.
- The `run` summary's `exact_quote_checks` denominator counts evidence checks in newly generated or reused reports. A quote used for both tier decision and an asset is counted twice.
- Fully gated reports can be reused. Cache identity includes PDF content, anchor, model configuration, prompts, engine version, and verification policy. Use `--refresh` to request a new model result.
- `digest` summarizes the latest report per PDF content hash for the current anchor version. `--since` uses UTC run dates. Use `--out` to write a new Markdown file.

## Development

```powershell
.\.venv\Scripts\python -m pip install -e ".[test,dev]"
.\.venv\Scripts\ruff check src/papertriage/ingestion src/papertriage/extraction.py src/papertriage/source.py src/papertriage/cli.py tests/test_document_model.py tests/test_extraction.py
.\.venv\Scripts\python -m pytest
```

Version 0.2 retains single-machine triage and adds a document model, parser registry, extraction schemas, profile validation, and CLI inspection/validation commands. It does not yet include a built-in MinerU/OCR runtime, LLM extraction agent, persistent review UI, or a calibrated real-paper benchmark. Those are separate follow-on milestones.

The project source uses [MIT](LICENSE). See [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright).
