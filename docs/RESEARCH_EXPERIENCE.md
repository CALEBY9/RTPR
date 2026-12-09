# Research Experience Card and Transfer Assessment

RTPR's main analysis object is a paper's incremental value to an active project. The report should help a researcher decide what to learn from a paper and what, if anything, to change in the project.

## Project relevance

Every deep-reviewed paper should state its relationship to the Anchor Card:

- `direct_gap_evidence`: directly addresses a named vulnerability;
- `transferable_method`: offers a method or validation design that may transfer;
- `counter_evidence`: challenges an assumption or interpretation;
- `conceptual_framing`: provides a useful theory, mechanism, or framing;
- `citation_support`: supports a specific manuscript claim or method;
- `contextual_background`: useful context without a direct project change;
- `irrelevant`: no substantive relation;
- `uncertain`: the available evidence is insufficient.

Relevance is assessed across six dimensions: problem fit, context fit, method transferability, evidence strength, actionability, and incremental value. These grades are qualitative and are not calibrated probabilities.

## Method experience card

For a proposed method transfer, the report should capture:

| Element | Question |
| --- | --- |
| Minimal unit | What is the smallest reproducible method component? |
| Target vulnerability | Which exact Anchor Card gap does it address? |
| Source context | Under what object, data, scale, and constraints was it used? |
| Target fit | Which source conditions match the active project? |
| Transferability | Direct, adaptable, mechanism-only, non-transferable, or unknown? |
| Required adaptations | What must change before use in the target project? |
| Failure conditions | Under what conditions could it fail or mislead? |
| Expected benefit | What project capability or inference may improve? |
| Validation and limits | What evidence supports the original method, and what are its limits? |
| Minimum test | What is the smallest fair comparison in the target project? |
| Evidence | Which source passage supports the experience? |

A novel method is not automatically transferable. The model must compare assumptions and conditions, not infer suitability from the paper's reported success.

## Transferability categories

- **Direct**: source and target conditions are sufficiently similar for direct adoption.
- **Adaptable**: useful after explicit changes to data, scale, parameters, or evaluation.
- **Mechanism-only**: the exact procedure is unsuitable, but its underlying mechanism or design principle is useful.
- **Non-transferable**: material differences make adoption inappropriate.
- **Unknown**: source or target conditions are not sufficiently documented.

## Perspective and counter-evidence

A perspective assessment should state whether the paper changes, qualifies, or challenges a current project assumption. It should identify the comparison conditions needed to interpret conflicting results and keep unresolved differences explicit.

## Project action proposal

Every A/B recommendation should answer:

1. Which project vulnerability or decision does it address?
2. What does the paper contribute beyond current project knowledge?
3. What change is proposed?
4. What data, resources, or conditions are required?
5. What minimum experiment or analysis can test the idea?
6. What result would justify adoption, adaptation, or rejection?

RTPR provides a proposal, not an automatic project decision. The researcher records whether to adopt, adapt, test, defer, cite, or reject it.

## Tier logic

- **A**: actionable method or validation experience tied to a named project vulnerability.
- **B**: a perspective, limitation, or counter-finding that could change project reasoning or manuscript argument.
- **C**: a primary citation that supports a specific existing argument.
- **D**: a documented scope or contribution mismatch.
- **Pending**: evidence or transfer conditions are insufficient for an automatic decision.
