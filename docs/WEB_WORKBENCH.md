# RTPR local web research-analysis workbench

## Start

Install the optional web stack and model adapter:

~~~bash
python -m pip install -e ".[web,models]"
~~~

Run from the repository root:

~~~bash
triage web
~~~

The server listens on 127.0.0.1:8765. To enable a selectable local research folder:

~~~bash
triage web --research-root /path/to/research
~~~

The command rejects non-loopback bind addresses. The browser can upload files directly without configuring a research root.

## Request contract

POST /api/analyze accepts multipart fields: instruction, target_pdf, local_files, optional anchor_file, and local_paths (a JSON array of relative paths inside RTPR_RESEARCH_ROOT).

GET /api/health reports model, GitHub-token and local-root configuration. GET /api/local-files lists supported files only under the configured research root. Arbitrary absolute paths are rejected.

## Runtime sequence

1. Parse one GitHub repository URL and one explicit analysis target.
2. Validate the remote RTPR contract using read-only GitHub API calls.
3. Check the local installed RTPR package version against the remote project version.
4. Load the target PDF and selected local research materials.
5. Load a researcher-provided Anchor Card or generate an explicitly unconfirmed draft.
6. Run the existing RTPR Screen/Audit engine.
7. Compare innovation, data and methods against local project evidence.
8. Verify paper quotes against physical PDF pages and model context; verify local quotes against exact source ID, filename, locator and model-supplied excerpt.
9. Validate every borrowing insight against a real Anchor Card gap or open-decision ID.
10. Remove unsupported recommendations, downgrade evidence failures, and render JSON plus Markdown.

Remote GitHub code is never executed. The local installed RTPR engine performs the analysis.

## Supported local materials and limits

PDF, DOCX, XLSX, TXT, Markdown, RST, TeX, BibTeX, CSV, TSV, YAML, JSON, Python/R source, Quarto Markdown and Jupyter Notebook.

Limits: 25 MB per file, 100 MB total local materials, and 40 files. PDF pages without extractable text require OCR. Spreadsheet reading is bounded to an initial range of rows and columns. Parser excerpt limits and model-context limits are reported; omitted material is not evidence of absence.

## Evidence and decision boundaries

Each actionable insight requires paper evidence and local-project evidence. Paper quotes must occur on the declared physical PDF page and in the model context. Local quotes must occur in the exact source ID, filename and locator supplied to the model.

Every insight must identify one or more exact gap/decision IDs from the supplied Anchor Card. Unknown IDs and placeholder gap IDs are rejected. If the uploaded PDF title does not align with the analysis target, borrowing conclusions are suppressed. DOI and URL targets require manual PDF identity confirmation.

A generated Anchor Card is explicitly unconfirmed. Its triage tier remains Pending and the analysis status remains needs_review until the researcher supplies a confirmed Anchor Card.

Exact quote location does not prove semantic support, scientific validity or transferability. Model recommendations remain drafts for researcher review.

## Privacy

Browser uploads are request-scoped. Server-side local access is restricted to RTPR_RESEARCH_ROOT. The web server binds only to localhost/loopback and rejects cross-origin analysis requests. Paper and local excerpts are sent to the configured model endpoint; use a local model for confidential materials.

## Tests

~~~bash
python -m pip install -e ".[test,dev,web]"
ruff check src/papertriage/webapp tests/test_web_instruction.py tests/test_web_github.py tests/test_web_materials.py tests/test_web_service.py tests/test_web_api.py
python -m pytest -q
~~~
