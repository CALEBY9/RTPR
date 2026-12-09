# RTPR evidence policy

## Evidence supports project recommendations

Evidence is attached to the paper-specific claims used in relevance assessment, method transfer, perspective analysis, citation placement, and tier decisions. Each quote records the verbatim text, physical PDF page (1-based), and a visible locator detail when available.

## Verification performed

The current verifier checks:

1. the quote is present on the declared physical PDF page;
2. the quote is present in the text snippets supplied to the corresponding model stage;
3. numeric signs, decimals, comparison operators, and scientific notation are not silently changed;
4. near matches, fragments, wrong pages, and quotes outside the model context are distinguished.

The DocumentModel additionally preserves page dimensions, block IDs, reading order, bounding boxes, table cells, and parser metadata for future source highlighting and more precise review.

## What verification does not establish

An exact quote match does not establish that:

- the quote semantically supports the model's interpretation;
- the paper's finding is methodologically valid;
- the finding is causal rather than correlational or descriptive;
- the source and target projects have comparable objects, data, scales, or constraints;
- a proposed method will improve the target project;
- a citation is sufficient to support the manuscript's full claim.

These questions require scientific reasoning, explicit transfer conditions, domain review, and where appropriate a target-project validation experiment.

## Evidence and transfer must remain separate

The report should distinguish:
- what the source paper explicitly reports;
- what the model infers from that evidence;
- what the model proposes for the target project;
- what remains unverified and requires researcher judgment.

Do not present a proposed target-project action as a result already demonstrated by the source paper. Do not infer missing methods, study conditions, or performance gains.

## Human review

Researchers should inspect the original page, tables, figures, units, study design, evidence type, inference strength, and transfer assumptions before adopting a recommendation or using a draft sentence in a manuscript. Model-generated tiers and sentences are drafts, not approvals.
