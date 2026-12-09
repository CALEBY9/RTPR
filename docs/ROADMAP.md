# RTPR roadmap

## v0.2.0: project-driven triage and evidence foundation

- [x] Preserve the original Anchor Card and two-stage screen/audit workflow.
- [x] Add a stable DocumentModel with page, block, coordinate, table, caption, and parse-quality metadata.
- [x] Add a PyMuPDF parser adapter and parser registry.
- [x] Add parser-aware cache identity.
- [x] Strengthen structured project-relevance assessment.
- [x] Make relevance evidence and vulnerability matching part of A/B/C tier admission.
- [x] Expand method transfer assessment with source context, target fit, required adaptations, failure conditions, expected benefit, and minimum validation.
- [x] Render project relevance and transfer conditions in reports and action digests.
- [x] Add regression tests for missing relevance, invalid gap IDs, non-transferable methods, and legacy reports.

## v0.3: experience quality

- Improve source-context and target-context comparison.
- Strengthen figure/table review locators where they materially affect a recommendation.
- Add representative real-paper benchmark cases reviewed by domain experts.
- Evaluate relevance precision, useful-experience recall, transferability judgments, evidence support, and actionability.

## v0.4: researcher decision loop

- Record adopt, adapt, test, defer, cite, and reject decisions separately from model output.
- Preserve reasons and target-project validation outcomes.
- Improve A/B action digest around unresolved decisions and follow-up tests.
- Keep original model drafts and human decisions immutable and versioned.

## Explicitly out of current scope

- Automated literature discovery or journal monitoring.
- Web crawling or automatic source acquisition.
- General-purpose multi-field scientific data extraction.
- Building a generic literature database or observation warehouse.

Any future extension must demonstrate a direct contribution to project relevance, research-experience quality, transfer assessment, or researcher decision-making before entering the core workflow.
