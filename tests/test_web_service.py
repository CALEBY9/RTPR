from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from papertriage.demo import DemoRouter, create_pdfs
from papertriage.engine import resource
from papertriage.source import read_source
from papertriage.schema import Anchor, Evidence
from papertriage.webapp.github import GitHubProjectError, ProjectDescriptor
from papertriage.webapp.schemas import (
    BorrowableInsight,
    DimensionComparison,
    LocalEvidence,
    ResearchComparison,
)
from papertriage.webapp.service import AnalysisError, AnalysisService, target_pdf_identity


class FakeGitHub:
    def __init__(self, error=None):
        self.error = error

    def inspect(self, url):
        if self.error:
            raise self.error
        return ProjectDescriptor(
            full_name="CALEBY9/RTPR",
            repository_url=url,
            description="RTPR",
            default_branch="main",
            commit_sha="b" * 40,
            remote_version="0.3.0",
            local_runtime_version="0.3.0",
            capabilities=("Anchor Card", "Screen/Audit", "Transfer assessment"),
        )


def _paper_evidence():
    return Evidence(
        verbatim_quote="We evaluated the classifier on stations excluded from calibration.",
        pdf_page=1,
        locator_detail="Abstract",
        evidence_type="observed",
        inference_strength="descriptive",
    )


class FakeRouter:
    config = DemoRouter.config

    def __init__(self, *, invalid_local_evidence=False, invalid_target_id=False):
        self.demo = DemoRouter()
        self.invalid_local_evidence = invalid_local_evidence
        self.invalid_target_id = invalid_target_id

    def ask(self, stage, prompt, payload, schema):
        if schema is Anchor:
            import yaml
            return Anchor.model_validate(yaml.safe_load(resource("anchor.yaml")))
        if schema is ResearchComparison:
            docs = payload["local_project_documents"]
            project = next(item for item in docs if item["name"] == "current_project.md")
            excerpt = project["excerpts"][0]
            source_id = project["source_id"]
            local_quote = (
                "Current validation randomly splits observations into training and test sets."
            )
            if self.invalid_local_evidence:
                local_quote = "The project uses a satellite imagery foundation model."
            local = LocalEvidence(
                source_id=source_id,
                source_name="current_project.md",
                locator=excerpt["locator"],
                quote=local_quote,
                supports="当前项目的验证设计。",
            )
            paper = _paper_evidence()
            methods = DimensionComparison(
                status="difference_found",
                paper_summary="论文按未参与校准的站点评估模型。",
                project_summary="当前项目采用随机观测记录划分。",
                difference="两种验证设计对空间外推能力的检验不同。",
                project_implication="可设计按完整站点留出的最小对照实验。",
                paper_evidence=[paper],
                local_evidence=[local],
            )
            not_reported = DimensionComparison(
                status="not_reported_in_paper",
                paper_summary="当前提供的论文文本不足以判断该维度。",
                project_summary="本地项目文件包含相关背景，但需结合完整手稿判断。",
                difference="证据不足以比较。",
                project_implication="暂不形成创新性或数据优劣结论。",
            )
            insight = BorrowableInsight(
                title="按完整监测站点留出验证",
                priority="high",
                transferability="adaptable",
                paper_contribution="在未参与校准的站点上评估模型。",
                relevance_to_project="可回应项目尚未检验未观测站点泛化能力的问题。",
                target_gap_or_decision="V1：未参与校准站点的外推能力尚未测试。",
                target_gap_ids=["V999" if self.invalid_target_id else "V1"],
                applicability_conditions=[
                    "数据中存在稳定的监测站点标识。",
                    "独立站点数量足以支持留出验证。",
                ],
                limitations_and_failure_conditions=[
                    "站点数量过少时估计可能不稳定。",
                    "留出站点不能代表目标应用区域时不能外推。",
                ],
                implementation_steps=[
                    "固定数据清洗、特征和模型设置。",
                    "按完整站点划分训练集与测试集。",
                    "与原随机划分结果进行配对比较。",
                ],
                minimum_validation="比较随机划分与站点留出下的平衡准确率和区间覆盖率。",
                success_criteria="站点留出结果稳定，且能揭示随机划分可能掩盖的泛化误差。",
                expected_project_value="更可信地评估模型在未参与校准站点上的表现。",
                paper_evidence=[paper],
                local_evidence=[local],
            )
            return ResearchComparison(
                analysis_target=payload["analysis_target"],
                executive_summary="该论文提供了可用于检验站点外推能力的验证经验；具体收益仍需在本项目中试验。",
                innovation=not_reported,
                data=not_reported,
                methods=methods,
                borrowable_insights=[insight],
                non_transferable_findings=["不能直接照搬原研究的空间分块尺度。"],
                uncertainties=["需核对独立站点数量和空间自相关尺度。"],
                overall_recommendation="test_first",
                recommendation_rationale="先完成站点留出对照，再决定是否纳入正式分析。",
            )
        return self.demo.ask(stage, prompt, payload, schema)


def make_target_pdf(tmp_path: Path) -> bytes:
    path = create_pdfs(tmp_path / "paper")[0]
    return path.read_bytes()


def local_project_text() -> bytes:
    return (
        b"# Current project\n"
        b"The project estimates coastal habitat distribution across monitoring stations.\n"
        b"Data are site-level observations from coastal monitoring stations.\n"
        b"Current validation randomly splits observations into training and test sets.\n"
    )


def make_service(router=None, github=None):
    return AnalysisService(
        github_client=github or FakeGitHub(),
        router_factory=lambda: router or FakeRouter(),
    )


def test_analysis_returns_verified_innovation_data_method_comparison_and_actions(tmp_path):
    service = make_service()
    result = service.analyze(
        instruction=(
            "调用 https://github.com/CALEBY9/RTPR，"
            "分析 Spatial holdout 对我们研究的借鉴价值"
        ),
        target_pdf_name="Spatial holdout.pdf",
        target_pdf=make_target_pdf(tmp_path),
        local_items=[("current_project.md", local_project_text())],
        anchor_file_name="anchor.yaml",
        anchor_file=resource("anchor.yaml").encode("utf-8"),
    )

    assert result["status"] == "completed"
    assert result["instruction"]["repository"] == "CALEBY9/RTPR"
    assert result["comparison"]["methods"]["status"] == "difference_found"
    assert result["comparison"]["innovation"]["status"] == "not_reported_in_paper"
    assert len(result["comparison"]["borrowable_insights"]) == 1
    assert result["evidence_validation"]["failed"] == 0
    assert "创新性与研究贡献对比" in result["markdown"]
    assert "数据与研究材料对比" in result["markdown"]
    assert "研究方法与验证设计对比" in result["markdown"]
    assert "适用条件" in result["markdown"]
    assert "最小验证" in result["markdown"]


def test_generated_anchor_is_marked_unconfirmed_and_tier_is_pending(tmp_path):
    result = make_service().analyze(
        instruction="调用 https://github.com/CALEBY9/RTPR，分析 Spatial holdout 对我们研究的帮助",
        target_pdf_name="Spatial holdout.pdf",
        target_pdf=make_target_pdf(tmp_path),
        local_items=[("current_project.md", local_project_text())],
    )
    assert result["anchor_confirmed"] is False
    assert "Pending" in result["triage"]["tier"]
    assert "尚未由研究者确认" in result["markdown"]
    assert result["status"] == "needs_review"


def test_unverified_local_quote_removes_borrowable_insight(tmp_path):
    service = make_service(router=FakeRouter(invalid_local_evidence=True))
    result = service.analyze(
        instruction="调用 https://github.com/CALEBY9/RTPR，分析 Spatial holdout 对我们研究的借鉴价值",
        target_pdf_name="Spatial holdout.pdf",
        target_pdf=make_target_pdf(tmp_path),
        local_items=[("current_project.md", local_project_text())],
        anchor_file=resource("anchor.yaml").encode("utf-8"),
    )
    assert result["status"] == "needs_review"
    assert result["comparison"]["borrowable_insights"] == []
    assert result["evidence_validation"]["failed"] > 0
    assert "没有同时通过" in result["markdown"]


def test_analysis_fails_when_target_pdf_missing():
    with pytest.raises(AnalysisError) as error:
        make_service().analyze(
            instruction="调用 https://github.com/CALEBY9/RTPR，分析 Spatial holdout",
            target_pdf_name=None,
            target_pdf=None,
            local_items=[("current_project.md", local_project_text())],
        )
    assert error.value.code == "target_pdf_missing"


def test_analysis_fails_when_local_research_is_unavailable(tmp_path):
    with pytest.raises(AnalysisError) as error:
        make_service().analyze(
            instruction="调用 https://github.com/CALEBY9/RTPR，分析 Spatial holdout",
            target_pdf_name="Spatial holdout.pdf",
            target_pdf=make_target_pdf(tmp_path),
            local_items=[],
        )
    assert error.value.code == "local_research_unavailable"


def test_analysis_surfaces_github_repository_failure(tmp_path):
    service = make_service(github=FakeGitHub(GitHubProjectError("repository_not_found", "仓库不存在。", 404)))
    with pytest.raises(AnalysisError) as error:
        service.analyze(
            instruction="调用 https://github.com/CALEBY9/RTPR，分析 Spatial holdout",
            target_pdf_name="Spatial holdout.pdf",
            target_pdf=make_target_pdf(tmp_path),
            local_items=[("current_project.md", local_project_text())],
        )
    assert error.value.status_code == 404
    assert error.value.code == "repository_not_found"


def test_analysis_rejects_corrupt_target_pdf(tmp_path):
    with pytest.raises(AnalysisError) as error:
        make_service().analyze(
            instruction="调用 https://github.com/CALEBY9/RTPR，分析 Spatial holdout",
            target_pdf_name="bad.pdf",
            target_pdf=b"not a PDF",
            local_items=[("current_project.md", local_project_text())],
            anchor_file=resource("anchor.yaml").encode("utf-8"),
        )
    assert error.value.code == "analysis_execution_failed"



def test_analysis_rejects_unclear_instruction_before_any_model_call(tmp_path):
    with pytest.raises(AnalysisError) as error:
        make_service().analyze(
            instruction="调用 https://github.com/CALEBY9/RTPR，分析 xxx 对我们研究的有用内容",
            target_pdf_name="Spatial holdout.pdf",
            target_pdf=make_target_pdf(tmp_path),
            local_items=[("current_project.md", local_project_text())],
        )
    assert error.value.code == "analysis_target_unclear"


def test_analysis_rejects_invalid_anchor_card(tmp_path):
    with pytest.raises(AnalysisError) as error:
        make_service().analyze(
            instruction="调用 https://github.com/CALEBY9/RTPR，分析 Spatial holdout",
            target_pdf_name="Spatial holdout.pdf",
            target_pdf=make_target_pdf(tmp_path),
            local_items=[("current_project.md", local_project_text())],
            anchor_file_name="my-anchor.yml",
            anchor_file=b"not: [valid: yaml",
        )
    assert error.value.code == "anchor_invalid"


def test_default_router_factory_reports_missing_models_config(monkeypatch, tmp_path):
    from papertriage.webapp.service import default_router_factory

    monkeypatch.setenv("RTPR_MODELS_FILE", str(tmp_path / "missing-models.yaml"))
    with pytest.raises(AnalysisError) as error:
        default_router_factory()
    assert error.value.code == "models_config_missing"


def test_analysis_rejects_oversized_target_pdf(tmp_path):
    with pytest.raises(AnalysisError) as error:
        make_service().analyze(
            instruction="调用 https://github.com/CALEBY9/RTPR，分析 Spatial holdout",
            target_pdf_name="large.pdf",
            target_pdf=b"x" * (25 * 1024 * 1024 + 1),
            local_items=[("current_project.md", local_project_text())],
        )
    assert error.value.code == "target_pdf_too_large"



def test_analysis_rejects_non_github_repository_url(tmp_path):
    with pytest.raises(AnalysisError) as error:
        make_service().analyze(
            instruction="调用 https://gitlab.com/example/project，分析 Spatial holdout",
            target_pdf_name="Spatial holdout.pdf",
            target_pdf=make_target_pdf(tmp_path),
            local_items=[("current_project.md", local_project_text())],
        )
    assert error.value.code == "invalid_repository_url"



def test_mismatched_uploaded_pdf_suppresses_borrowing_conclusions(tmp_path):
    result = make_service().analyze(
        instruction="调用 https://github.com/CALEBY9/RTPR，分析 A Completely Unrelated Remote Sensing Paper Title 2026 对我们研究的借鉴价值",
        target_pdf_name="Spatial holdout.pdf",
        target_pdf=make_target_pdf(tmp_path),
        local_items=[("current_project.md", local_project_text())],
        anchor_file=resource("anchor.yaml").encode("utf-8"),
    )
    assert result["triage"]["target_pdf_identity"] == "mismatch"
    assert result["triage"]["tier"].startswith("Pending")
    assert result["comparison"]["borrowable_insights"] == []
    assert result["comparison"]["overall_recommendation"] == "insufficient_evidence"
    assert result["status"] == "needs_review"
    assert result["evidence_validation"]["status"] == "blocked_target_mismatch"


def test_doi_target_is_flagged_for_manual_pdf_identity_check(tmp_path):
    result = make_service().analyze(
        instruction="调用 https://github.com/CALEBY9/RTPR，分析 DOI:10.1234/example.2026 对我们研究的借鉴价值",
        target_pdf_name="Spatial holdout.pdf",
        target_pdf=make_target_pdf(tmp_path),
        local_items=[("current_project.md", local_project_text())],
        anchor_file=resource("anchor.yaml").encode("utf-8"),
    )
    assert result["triage"]["target_pdf_identity"] == "not_verifiable"
    assert result["status"] == "needs_review"
    assert any("DOI/URL" in warning for warning in result["warnings"])



def test_unknown_anchor_gap_id_removes_borrowable_insight(tmp_path):
    service = make_service(router=FakeRouter(invalid_target_id=True))
    result = service.analyze(
        instruction="调用 https://github.com/CALEBY9/RTPR，分析 Spatial holdout 对我们研究的借鉴价值",
        target_pdf_name="Spatial holdout.pdf",
        target_pdf=make_target_pdf(tmp_path),
        local_items=[("current_project.md", local_project_text())],
        anchor_file=resource("anchor.yaml").encode("utf-8"),
    )
    assert result["comparison"]["borrowable_insights"] == []
    assert result["comparison"]["overall_recommendation"] == "insufficient_evidence"
    assert result["target_validation"]["status"] == "needs_review"
    assert result["target_validation"]["rejected_insights"][0]["unknown_gap_ids"] == ["V999"]
    assert result["status"] == "needs_review"


def test_pdf_filename_alone_cannot_confirm_analysis_target(tmp_path):
    path = tmp_path / "Spatial holdout.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "A completely different scientific article")
        path.write_bytes(pdf.tobytes())

    source = read_source(path)
    assert target_pdf_identity("Spatial holdout", source) != "matched"



def test_partial_source_context_downgrades_absence_claims():
    from papertriage.webapp.service import downgrade_absence_claims

    absent_from_project = DimensionComparison(
        status="not_in_local_material",
        paper_summary="论文描述了该方法。",
        project_summary="本地材料未提及该方法。",
        difference="项目可能没有采用该方法。",
        project_implication="需要进一步核对。",
    )
    absent_from_paper = DimensionComparison(
        status="not_reported_in_paper",
        paper_summary="论文未报告该指标。",
        project_summary="项目包含该指标。",
        difference="无法比较。",
        project_implication="需要检查论文全文。",
    )
    comparison = ResearchComparison(
        analysis_target="A research method",
        executive_summary="仅用于测试证据截断处理。",
        innovation=absent_from_project,
        data=absent_from_paper,
        methods=absent_from_project,
        borrowable_insights=[],
        overall_recommendation="insufficient_evidence",
        recommendation_rationale="证据不足。",
    )
    checked, reasons = downgrade_absence_claims(
        comparison,
        paper_context={"context_is_partial": True},
        local_coverage={"context_truncated": True, "source_extraction_truncated": False},
    )
    assert checked.innovation.status == "insufficient_evidence"
    assert checked.data.status == "insufficient_evidence"
    assert checked.methods.status == "insufficient_evidence"
    assert len(reasons) == 2
