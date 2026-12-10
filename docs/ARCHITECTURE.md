# RTPR architecture

## Product purpose

RTPR is a project-driven literature triage and research-experience transfer tool. A researcher supplies an active-project Anchor Card and one or more new-paper PDFs. RTPR assesses substantive relevance, extracts evidence-backed research experience, evaluates transfer conditions, and proposes concrete project actions.

The primary output is a reasoned project-improvement recommendation. Generic paper summaries, exhaustive variable extraction, and paper counts are not product goals.

## Core flow

1. **Anchor Card** describes the active research question, current pipeline, project stage, vulnerabilities, open decisions, and transfer context.
2. **Screen** makes a conservative initial relevance assessment and applies only explicit, evidence-supported exclusion rules.
3. **Audit** assesses project relevance across problem fit, context fit, method transferability, evidence strength, actionability, and incremental value.
4. **Experience and transfer assessment** describes the source method or insight, its original conditions, target-project fit, required adaptations, failure conditions, expected benefit, and minimum validation.
5. **Perspective and citation assessment** identifies counter-evidence, conceptual framing, limitations, and one primary citation slot.
6. **Evidence gate** checks that cited text appears on the declared physical PDF page and in the model's supplied context.
7. **Researcher decision** determines whether to adopt, adapt, test, cite, defer, or reject the recommendation.

## Main software layers

- `core/triage`: existing two-stage screen/audit orchestration and A/B/C/D decision gate.
- `ingestion`: parser adapters and the stable DocumentModel used for source-grounded reading.
- `schema.py`: Anchor Card, relevance assessment, method-transfer, perspective, citation, and report contracts.
- `verify.py`: lexical and page-level evidence checks.
- `output.py`: readable single-paper report, immutable JSON result, and A/B action digest.
- `models.py`: model routing and local structured-output validation.

## Relevance and tier gates

A relevance assessment is required for automatic A/B/C tier admission. It must include one or more evidence quotes. Unknown vulnerability IDs, unsupported relation types, missing relevance evidence, and weak or non-transferable methods keep the paper pending.

- A requires a high/medium project problem fit, context fit, method-transferability and actionability, a real matched vulnerability, a verified method component, and a direct/adaptable/mechanism-only transfer route.
- B requires a verified perspective tied to counter-evidence or conceptual framing and meaningful incremental value.
- C requires a verified citation slot tied to citation support or relevant background and meaningful incremental value.
- D requires a verified explicit exclusion rule or an audited irrelevant relation.

These are conservative admission gates, not calibrated probability scores.

## Document parser contract

A parser implements `ParserAdapter.parse(path: Path) -> DocumentModel` and exposes a stable name. The built-in adapter is PyMuPDF. Third-party parser adapters can be registered programmatically or through the `rtpr.parsers` Python entry-point group.

The current release does not bundle MinerU, GROBID, Docling, or an OCR runtime. Their adapters should be added only when they improve source reading and evidence localization on representative real papers.

## Evidence boundaries

Exact quote verification establishes lexical source location, not semantic claim support or project transferability. A separate relevance assessment and explicit transfer conditions are therefore required. Human review remains necessary for figure interpretation, causal inference, context comparability, and actual project adoption.

## Scope exclusions

This release does not include automated literature discovery, journal monitoring, web crawling, general-purpose multi-field extraction, or a generic scientific database. Those capabilities are outside RTPR's core product workflow.


## Local web research-analysis workbench

The optional FastAPI workbench parses one GitHub repository URL and one explicit analysis target, validates the remote RTPR project contract through read-only GitHub API calls, and invokes the locally installed RTPR Engine. It never executes arbitrary code fetched from GitHub.

The workflow loads a researcher-supplied target PDF and local project materials, uses a supplied Anchor Card or generates an explicitly unconfirmed draft, runs the existing Screen/Audit engine, compares innovation/data/methods, verifies paper and local evidence, validates every insight against a real Anchor Card gap or open-decision ID, and renders JSON plus Markdown.

Browser uploads are request-scoped. Optional server-side directory access is confined to RTPR_RESEARCH_ROOT. The server binds only to localhost/loopback. Paper and local excerpts are sent to the configured model endpoint; users should use a local model for confidential materials.

Paper quotes must occur on the declared physical PDF page and in the model context. Local quotes must occur in the exact source ID, filename and locator supplied to the model. Context/parser truncation is surfaced; omitted material is not evidence of absence. If the uploaded PDF does not match the requested title, borrowing conclusions are suppressed. DOI/URL targets require manual identity confirmation. A generated Anchor Card remains unconfirmed and its triage tier remains Pending until researcher review.
