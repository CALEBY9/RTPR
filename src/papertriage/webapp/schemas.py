from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from ..schema import Evidence, Record, Transferability


DimensionStatus = Literal[
    "difference_found",
    "overlap",
    "complementary",
    "not_in_local_material",
    "not_reported_in_paper",
    "insufficient_evidence",
]


class LocalEvidence(Record):
    source_id: str
    source_name: str
    locator: str
    quote: str = Field(min_length=1, max_length=500)
    supports: str


class DimensionComparison(Record):
    status: DimensionStatus
    paper_summary: str
    project_summary: str
    difference: str
    project_implication: str
    paper_evidence: list[Evidence] = Field(default_factory=list, max_length=3)
    local_evidence: list[LocalEvidence] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def evidence_for_comparison(self):
        if (
            self.status in {"difference_found", "overlap", "complementary"}
            and (not self.paper_evidence or not self.local_evidence)
        ):
                raise ValueError(
                    "a substantive comparison requires both paper and local-project evidence"
                )
        if (
            self.status in {"not_in_local_material", "not_reported_in_paper", "insufficient_evidence"}
            and not self.project_implication.strip()
        ):
                raise ValueError("an evidence-limited comparison must explain the limitation")
        return self


class BorrowableInsight(Record):
    title: str
    priority: Literal["high", "medium", "low"]
    transferability: Transferability
    paper_contribution: str
    relevance_to_project: str
    target_gap_or_decision: str
    target_gap_ids: list[str] = Field(default_factory=list, max_length=3)
    target_decision_ids: list[str] = Field(default_factory=list, max_length=3)
    applicability_conditions: list[str] = Field(min_length=1, max_length=8)
    limitations_and_failure_conditions: list[str] = Field(min_length=1, max_length=8)
    implementation_steps: list[str] = Field(min_length=1, max_length=8)
    minimum_validation: str
    success_criteria: str
    expected_project_value: str
    paper_evidence: list[Evidence] = Field(min_length=1, max_length=3)
    local_evidence: list[LocalEvidence] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def target_reference_required(self):
        if not self.target_gap_ids and not self.target_decision_ids:
            raise ValueError("a borrowable insight must reference at least one Anchor Card gap or open-decision ID")
        if len(self.target_gap_ids) != len(set(self.target_gap_ids)):
            raise ValueError("target_gap_ids must be unique")
        if len(self.target_decision_ids) != len(set(self.target_decision_ids)):
            raise ValueError("target_decision_ids must be unique")
        return self


class ResearchComparison(Record):
    analysis_target: str
    executive_summary: str
    innovation: DimensionComparison
    data: DimensionComparison
    methods: DimensionComparison
    borrowable_insights: list[BorrowableInsight] = Field(max_length=5)
    non_transferable_findings: list[str] = Field(default_factory=list, max_length=8)
    uncertainties: list[str] = Field(default_factory=list, max_length=12)
    overall_recommendation: Literal[
        "adopt", "adapt", "test_first", "cite", "defer", "not_recommended", "insufficient_evidence"
    ]
    recommendation_rationale: str

    @model_validator(mode="after")
    def recommendation_consistency(self):
        if self.overall_recommendation in {"adopt", "adapt", "test_first"} and not self.borrowable_insights:
            raise ValueError("an adoption recommendation requires at least one evidence-backed insight")
        return self
