from __future__ import annotations

import re
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


Tier = Literal["A", "B", "C", "D"]
Grade = Literal["high", "medium", "low", "unknown"]
RelationType = Literal[
    "direct_gap_evidence",
    "transferable_method",
    "counter_evidence",
    "conceptual_framing",
    "citation_support",
    "contextual_background",
    "irrelevant",
    "uncertain",
]
Transferability = Literal[
    "direct", "adaptable", "mechanism_only", "non_transferable", "unknown"
]
QuoteStatus = Literal[
    "exact_on_page", "exact_outside_context", "exact_elsewhere",
    "fragment_on_page", "similar_on_page", "not_found", "invalid_page",
]
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
ROLE_SECTIONS = {
    "framing_endorsement": {"Introduction"},
    "method_legitimacy": {"Methods"},
    "comparison_target": {"Discussion"},
    "boundary_guardrail": {"Limitations", "Discussion"},
}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    @field_validator("*", mode="after")
    @classmethod
    def nonempty_text(cls, value):
        if isinstance(value, str) and not value:
            raise ValueError("text must not be empty")
        return value


class Gap(Record):
    id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{0,15}$")
    description: str


class Pipeline(Record):
    data_granularity: str
    target_variable: str
    core_method: str
    key_metrics: list[str]
    constraints: list[str]


class Anchor(Record):
    project_id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,47}$")
    title: str
    target_journals: list[str]
    target_argument_style: str
    core_research_question: str
    hypothesis: str
    current_pipeline: Pipeline
    top_vulnerabilities: list[Gap] = Field(min_length=1, max_length=3)
    exclusion_rules: list[Gap]
    project_stage: Literal[
        "idea", "data_collection", "analysis", "validation", "writing", "revision", "other"
    ] | None = None
    open_decisions: list[Gap] = Field(default_factory=list)
    transfer_context: list[str] = Field(default_factory=list)

    @field_validator("project_id")
    @classmethod
    def portable_project_id(cls, slug: str) -> str:
        if re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", slug):
            raise ValueError("project ID is reserved on Windows")
        return slug

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [
            item.id
            for item in self.top_vulnerabilities + self.exclusion_rules + self.open_decisions
        ]
        if len(ids) != len(set(ids)):
            raise ValueError("vulnerability, exclusion, and open-decision IDs must be unique")
        return self


class Evidence(Record):
    verbatim_quote: str = Field(min_length=1, max_length=400)
    pdf_page: int = Field(ge=1, description="Physical PDF page, starting at 1")
    locator_detail: str | None = Field(description="Figure, table or section label if visible")
    evidence_type: Literal["observed", "simulated", "cited_secondary", "theoretical", "unknown"]
    inference_strength: Literal["causal", "correlational", "descriptive", "unknown"]

    @field_validator("verbatim_quote")
    @classmethod
    def check_length(cls, quote: str) -> str:
        han_count = len(HAN.findall(quote))
        other_words = len(WORD.findall(HAN.sub(" ", quote)))
        if not (han_count or other_words) or han_count > 40 or other_words > 25:
            raise ValueError("quote requires text and allows up to 25 non-Han words and 40 Han characters")
        return quote


class EvidenceManifest(Record):
    quotes: list[Evidence] = Field(min_length=1)


class ScreenDraft(Record):
    decision: Literal["review", "exclude"]
    rationale: str
    exclusion_id: str | None
    evidence: Evidence | None
    relevance_grade: Grade = "unknown"
    matched_vulnerability_ids: list[str] = Field(default_factory=list)
    potential_relations: list[RelationType] = Field(default_factory=list)
    relevance_rationale: str | None = None

    @model_validator(mode="after")
    def exclusion_needs_evidence(self):
        if self.decision == "exclude" and (self.exclusion_id is None or self.evidence is None):
            raise ValueError("an exclusion needs a rule ID and supporting quote")
        if len(self.matched_vulnerability_ids) != len(set(self.matched_vulnerability_ids)):
            raise ValueError("matched vulnerability IDs must be unique")
        return self


class ProjectRelevance(Record):
    relation_types: list[RelationType] = Field(min_length=1, max_length=4)
    matched_vulnerability_ids: list[str] = Field(default_factory=list)
    problem_fit: Grade
    context_fit: Grade
    method_transferability: Grade
    evidence_strength: Grade
    actionability: Grade
    incremental_value: Grade
    rationale: str
    evidence: list[Evidence] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def relation_consistency(self):
        if len(self.relation_types) != len(set(self.relation_types)):
            raise ValueError("relation_types must be unique")
        if len(self.matched_vulnerability_ids) != len(set(self.matched_vulnerability_ids)):
            raise ValueError("matched vulnerability IDs must be unique")
        if "irrelevant" in self.relation_types and len(self.relation_types) > 1:
            raise ValueError("irrelevant cannot be combined with positive relation types")
        if "uncertain" in self.relation_types and len(self.relation_types) > 1:
            raise ValueError("uncertain must be used on its own")
        if "direct_gap_evidence" in self.relation_types and not self.matched_vulnerability_ids:
            raise ValueError("direct gap evidence must identify at least one matched vulnerability")
        return self


class MethodTransfer(Record):
    minimal_unit: str
    target_vulnerability_id: str
    boundary_fit: Grade
    gain_source: Literal["data_feature", "domain_prior", "architecture", "evaluation", "unclear"]
    validation_and_limits: str
    ab_test_proposal: str
    evidence: Evidence
    transferability: Transferability = "unknown"
    source_context: str | None = None
    target_context_fit: str | None = None
    required_adaptations: list[str] = Field(default_factory=list)
    failure_conditions: list[str] = Field(default_factory=list)
    expected_benefit: str | None = None


class Perspective(Record):
    kind: Literal["framing", "limitation", "conflict"]
    argument: str
    action: str
    draft_sentence: str
    evidence: Evidence


class CitationSlot(Record):
    role: Literal["framing_endorsement", "method_legitimacy", "comparison_target", "boundary_guardrail"]
    manuscript_section: Literal["Introduction", "Methods", "Discussion", "Limitations"]
    draft_sentence: str
    caveat_check: str
    evidence: Evidence

    @model_validator(mode="after")
    def role_fits_section(self):
        if self.manuscript_section not in ROLE_SECTIONS[self.role]:
            raise ValueError("citation role does not match the manuscript section")
        if self.role == "framing_endorsement" and self.evidence.evidence_type == "cited_secondary":
            raise ValueError("framing citations require a primary source")
        return self


class Assessment(Record):
    grade: Grade
    rationale: str


class AuditDraft(Record):
    title: str
    year: int | None = Field(ge=1600, le=2200)
    proposed_tier: Tier | None
    tier_rationale: str
    decision_evidence: Evidence | None
    method_assessment: Assessment
    perspective_assessment: Assessment
    citation_assessment: Assessment
    method_transfers: list[MethodTransfer] = Field(max_length=3)
    perspective: Perspective | None
    citation_slot: CitationSlot | None
    relevance: ProjectRelevance | None = None

    def evidence_by_slot(self) -> dict[str, Evidence]:
        evidence = {
            f"method_{index}": item.evidence
            for index, item in enumerate(self.method_transfers, 1)
        }
        if self.decision_evidence:
            evidence["decision"] = self.decision_evidence
        if self.perspective:
            evidence["perspective"] = self.perspective.evidence
        if self.citation_slot:
            evidence["citation"] = self.citation_slot.evidence
        if self.relevance:
            evidence.update({
                f"relevance_{index}": item
                for index, item in enumerate(self.relevance.evidence, 1)
            })
        return evidence

    @model_validator(mode="after")
    def tier_requires_action(self):
        if self.proposed_tier is not None and self.decision_evidence is None:
            raise ValueError("a proposed tier requires a supporting quote")
        if self.proposed_tier == "A" and not any(
            item.boundary_fit in {"high", "medium"} for item in self.method_transfers
        ):
            raise ValueError("tier A requires a method with high or medium boundary fit")
        if self.proposed_tier == "B" and self.perspective is None:
            raise ValueError("tier B requires a perspective and a manuscript action")
        if self.proposed_tier == "C" and self.citation_slot is None:
            raise ValueError("tier C requires a primary citation slot")
        return self


class QuoteCheck(Record):
    status: QuoteStatus
    evidence: Evidence
    candidate_pages: list[int] = Field(default_factory=list)
    similarity: float | None = None


class Report(Record):
    version: Literal["0.1"]
    created_at: AwareDatetime
    project_id: str
    anchor_digest: str
    source_file: str
    source_sha256: str
    page_count: int
    blank_pages: list[int]
    source_title: str
    engine_version: str
    cache_fingerprint: str
    screen_model: str
    audit_model: str
    config_digest: str
    screen_prompt_digest: str
    audit_prompt_digest: str
    screen: ScreenDraft
    screen_check: QuoteCheck | None
    audit: AuditDraft | None
    tier: Tier | None
    checks: dict[str, QuoteCheck]
    notes: list[str]
    verification_policy: str | None = None

    @model_validator(mode="after")
    def bind_checks_to_draft(self):
        screen_evidence = self.screen_check.evidence if self.screen_check else None
        if screen_evidence != self.screen.evidence:
            raise ValueError("screen check must refer to the screen draft evidence")
        expected = self.audit.evidence_by_slot() if self.audit else {}
        actual = {slot: check.evidence for slot, check in self.checks.items()}
        if actual != expected:
            raise ValueError("audit checks must match the draft evidence by slot")
        return self
