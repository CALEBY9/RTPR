from __future__ import annotations

import os
import re
import tempfile
from importlib.resources import files
from pathlib import Path
from collections.abc import Callable

import yaml
from pydantic import ValidationError

from ..engine import Engine, check_model_evidence
from ..models import LiteLLMRouter, Routing, load_yaml
from ..schema import Anchor
from ..source import Source, read_source
from ..verify import Verifier
from .github import GitHubProjectClient, GitHubProjectError
from .instruction import InstructionError, parse_instruction
from .materials import (
    LocalMaterial,
    MaterialError,
    load_materials,
    material_context_coverage,
    prompt_materials,
    verify_local_evidence_payload,
)
from .schemas import ResearchComparison


class AnalysisError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def prompt_resource(name: str) -> str:
    return files("papertriage").joinpath("webapp", "resources", name).read_text(encoding="utf-8")


def default_router_factory():
    models_path = Path(os.getenv("RTPR_MODELS_FILE", "config/models.yaml")).expanduser()
    if not models_path.is_file():
        raise AnalysisError(
            "models_config_missing",
            f"找不到模型路由配置：{models_path}。请设置 RTPR_MODELS_FILE 或提供 config/models.yaml。",
            503,
        )
    try:
        return LiteLLMRouter(load_yaml(models_path, Routing))
    except (ValueError, OSError) as error:
        raise AnalysisError("models_config_invalid", f"模型配置无法读取：{error}", 503) from None


def find_anchor(materials: list[LocalMaterial]) -> Anchor | None:
    for material in materials:
        stem = Path(material.name).stem.casefold().replace("-", "_").replace(" ", "_")
        if "anchor" not in stem:
            continue
        try:
            payload = yaml.safe_load(material.text)
            if not isinstance(payload, dict):
                raise TypeError("YAML 根节点必须是对象。")
            return Anchor.model_validate(payload)
        except (yaml.YAMLError, ValidationError, TypeError) as error:
            raise AnalysisError("anchor_invalid", f"本地 Anchor Card {material.name} 无法验证：{error}") from None
    return None


def _paper_evidence(comparison: ResearchComparison):
    items = []
    for name in ("innovation", "data", "methods"):
        dimension = getattr(comparison, name)
        items.extend((f"{name}.paper_evidence[{i}]", ev) for i, ev in enumerate(dimension.paper_evidence))
    for i, insight in enumerate(comparison.borrowable_insights):
        items.extend(
            (f"borrowable_insights[{i}].paper_evidence[{j}]", ev)
            for j, ev in enumerate(insight.paper_evidence)
        )
    return items


def _local_evidence(comparison: ResearchComparison):
    items = []
    for name in ("innovation", "data", "methods"):
        dimension = getattr(comparison, name)
        items.extend((f"{name}.local_evidence[{i}]", ev) for i, ev in enumerate(dimension.local_evidence))
    for i, insight in enumerate(comparison.borrowable_insights):
        items.extend(
            (f"borrowable_insights[{i}].local_evidence[{j}]", ev)
            for j, ev in enumerate(insight.local_evidence)
        )
    return items


def validate_comparison_evidence(comparison, source, paper_context, local_documents):
    verifier = Verifier(source)
    valid = set()
    failures = []
    for path, evidence in _paper_evidence(comparison):
        check = check_model_evidence(verifier, evidence, paper_context)
        if check.status == "exact_on_page":
            valid.add(path)
        else:
            failures.append({"path": path, "source": "paper", "status": check.status})
    for path, evidence in _local_evidence(comparison):
        if verify_local_evidence_payload(
            local_documents,
            evidence.source_id,
            evidence.source_name,
            evidence.locator,
            evidence.quote,
        ):
            valid.add(path)
        else:
            failures.append({"path": path, "source": "local", "status": "not_found"})

    dimension_updates = {}
    for name in ("innovation", "data", "methods"):
        dimension = getattr(comparison, name)
        paths = (
            [f"{name}.paper_evidence[{i}]" for i in range(len(dimension.paper_evidence))]
            + [f"{name}.local_evidence[{i}]" for i in range(len(dimension.local_evidence))]
        )
        if any(path not in valid for path in paths):
            dimension_updates[name] = dimension.model_copy(update={
                "status": "insufficient_evidence",
                "paper_summary": "证据定位未通过，暂不形成可采信结论。",
                "project_summary": "证据定位未通过，暂不形成可采信结论。",
                "difference": "原文证据未能完整定位。",
                "project_implication": "需要研究者检查原始论文或本地研究文件后再判断。",
                "paper_evidence": [],
                "local_evidence": [],
            })
        else:
            dimension_updates[name] = dimension

    insights = []
    rejected = 0
    for i, insight in enumerate(comparison.borrowable_insights):
        paths = (
            [f"borrowable_insights[{i}].paper_evidence[{j}]" for j in range(len(insight.paper_evidence))]
            + [f"borrowable_insights[{i}].local_evidence[{j}]" for j in range(len(insight.local_evidence))]
        )
        if all(path in valid for path in paths):
            insights.append(insight)
        else:
            rejected += 1

    updates = {**dimension_updates, "borrowable_insights": insights}
    if comparison.borrowable_insights and not insights:
        updates["overall_recommendation"] = "insufficient_evidence"
        updates["recommendation_rationale"] = (
            "模型提出的借鉴建议未能通过论文和本地研究材料的双向证据核验，因此不输出可采纳建议。"
        )
    if failures:
        updates["uncertainties"] = [
            *comparison.uncertainties,
            "部分比较证据未通过原文定位核验，相关维度已降级为证据不足。",
        ]
    checked = comparison.model_copy(update=updates)
    total = len(_paper_evidence(comparison)) + len(_local_evidence(comparison))
    return checked, {
        "total": total,
        "passed": len(valid),
        "failed": len(failures),
        "rejected_insights": rejected,
        "failures": failures,
        "status": "passed" if not failures else "needs_review",
    }



def downgrade_absence_claims(comparison, paper_context, local_coverage):
    updates = {}
    reasons = []
    paper_partial = bool(paper_context.get("context_is_partial"))
    local_partial = bool(
        local_coverage.get("context_truncated")
        or local_coverage.get("source_extraction_truncated")
    )
    for name in ("innovation", "data", "methods"):
        dimension = getattr(comparison, name)
        changes = {}
        if paper_partial and dimension.status == "not_reported_in_paper":
            changes.update({
                "status": "insufficient_evidence",
                "paper_summary": "论文输入上下文不完整，当前片段不足以判断该内容是否在全文中报告。",
                "difference": "由于论文上下文被截断，暂不能确认论文是否报告该内容。",
                "project_implication": "请检查论文全文或补充相关章节后再比较。",
            })
            reasons.append("论文上下文被截断，已撤回基于未报告判断的结论。")
        if local_partial and dimension.status == "not_in_local_material":
            changes.update({
                "status": "insufficient_evidence",
                "project_summary": "本地研究材料输入不完整，当前片段不足以判断项目是否包含该内容。",
                "difference": "由于本地材料被截断，暂不能确认项目是否已有该内容。",
                "project_implication": "请补充相关手稿、方案、数据字典或方法文件后再比较。",
            })
            reasons.append("本地研究材料被截断，已撤回基于材料缺失判断的结论。")
        if changes:
            updates[name] = dimension.model_copy(update=changes)
    if not updates:
        return comparison, []
    uncertainties = list(comparison.uncertainties)
    for reason in dict.fromkeys(reasons):
        uncertainties.append(reason)
    updates["uncertainties"] = uncertainties
    return comparison.model_copy(update=updates), list(dict.fromkeys(reasons))


def target_pdf_identity(target: str, source: Source) -> str:
    if re.search(r"(?:doi\s*:\s*|https?://)", target, re.IGNORECASE):
        return "not_verifiable"
    first_page = " ".join(source.pages[0]) if source.pages else ""
    filename_stem = Path(source.name).stem.casefold()
    metadata_title = "" if source.title.casefold() == filename_stem else source.title
    haystack = f"{metadata_title} {first_page}".casefold()
    normalized_target = " ".join(target.casefold().split())
    if normalized_target and normalized_target in haystack:
        return "matched"
    tokens = set(re.findall(r"[a-z0-9]+|[\u3400-\u9fff]{2,}", normalized_target))
    if len(tokens) < 3:
        return "not_verifiable"
    source_tokens = set(re.findall(r"[a-z0-9]+|[\u3400-\u9fff]{2,}", haystack))
    overlap = len(tokens & source_tokens) / len(tokens)
    if overlap >= 0.5:
        return "matched"
    if len(tokens) >= 5 and overlap < 0.2:
        return "mismatch"
    return "not_verifiable"


def suppress_unmatched_comparison(comparison: ResearchComparison) -> ResearchComparison:
    reason = (
        "上传 PDF 的标题或首页内容与指令中的分析对象不匹配，"
        "暂不输出创新性、数据、方法或迁移结论。"
    )
    dimensions = {}
    for name in ("innovation", "data", "methods"):
        dimensions[name] = getattr(comparison, name).model_copy(update={
            "status": "insufficient_evidence",
            "paper_summary": reason,
            "project_summary": "未进行可信对比。",
            "difference": "分析对象身份未确认。",
            "project_implication": "请核对并重新上传与指令对象一致的论文 PDF。",
            "paper_evidence": [],
            "local_evidence": [],
        })
    return comparison.model_copy(update={
        **dimensions,
        "borrowable_insights": [],
        "overall_recommendation": "insufficient_evidence",
        "recommendation_rationale": reason,
        "uncertainties": [*comparison.uncertainties, reason],
    })



def validate_insight_targets(comparison: ResearchComparison, anchor: Anchor):
    valid_gap_ids = {
        item.id
        for item in anchor.top_vulnerabilities
        if not any(marker in item.description for marker in ("未明确研究缺口", "需研究者确认", "不得用于自动分流"))
    }
    valid_decision_ids = {item.id for item in anchor.open_decisions}
    accepted = []
    rejected = []
    for insight in comparison.borrowable_insights:
        unknown_gaps = set(insight.target_gap_ids) - valid_gap_ids
        unknown_decisions = set(insight.target_decision_ids) - valid_decision_ids
        if unknown_gaps or unknown_decisions:
            rejected.append({
                "title": insight.title,
                "unknown_gap_ids": sorted(unknown_gaps),
                "unknown_decision_ids": sorted(unknown_decisions),
            })
        else:
            accepted.append(insight)

    updates = {"borrowable_insights": accepted}
    if rejected:
        updates["uncertainties"] = [
            *comparison.uncertainties,
            "部分借鉴建议引用了 Anchor Card 中不存在或未经确认的缺口/决策编号，已移除。",
        ]
        if not accepted and comparison.overall_recommendation in {"adopt", "adapt", "test_first"}:
            updates["overall_recommendation"] = "insufficient_evidence"
            updates["recommendation_rationale"] = (
                "模型提出的建议无法对应到已确认的项目缺口或开放决策，暂不输出采纳建议。"
            )
    return comparison.model_copy(update=updates), {
        "valid_gap_ids": sorted(valid_gap_ids),
        "valid_decision_ids": sorted(valid_decision_ids),
        "accepted_insights": len(accepted),
        "rejected_insights": rejected,
        "status": "passed" if not rejected else "needs_review",
    }


def render_analysis_markdown(
    target, paper_title, repository, anchor, anchor_confirmed,
    triage_tier, comparison, evidence_validation, warnings,
):
    labels = {
        "adopt": "建议直接采纳（仍需研究者确认）",
        "adapt": "建议调整后借鉴",
        "test_first": "建议先做最小验证",
        "cite": "可作为论证或方法引用候选",
        "defer": "暂缓，等待更多证据",
        "not_recommended": "当前不建议迁移",
        "insufficient_evidence": "证据不足，暂不形成采纳建议",
    }
    dimension_labels = {
        "difference_found": "发现差异",
        "overlap": "存在重叠",
        "complementary": "互补关系",
        "not_in_local_material": "本地材料未说明",
        "not_reported_in_paper": "论文未报告",
        "insufficient_evidence": "证据不足",
    }
    lines = [
        f"# RTPR 研究对比报告：{target}", "",
        f"- 上传 PDF 标题：{paper_title}",
        f"- 调用项目：{repository.full_name} ({repository.repository_url})",
        f"- GitHub 分支/Commit：{repository.default_branch} / {repository.commit_sha[:12]}",
        f"- 远程版本：{repository.remote_version}；本地运行版本：{repository.local_runtime_version}",
        "- 执行方式：读取并核验 GitHub 项目能力，调用本地安装的 RTPR 引擎；未执行任意远程仓库代码。",
        f"- 在研项目：{anchor.title} ({anchor.project_id})",
        f"- Anchor Card：{'研究者提供' if anchor_confirmed else '模型从本地材料生成，尚未确认'}",
        f"- RTPR 分诊：{triage_tier}", "",
        "## 核心结论", "", comparison.executive_summary, "",
        f"**总体建议：{labels[comparison.overall_recommendation]}**", "",
        comparison.recommendation_rationale, "",
    ]
    for name, title in (
        ("innovation", "创新性与研究贡献对比"),
        ("data", "数据与研究材料对比"),
        ("methods", "研究方法与验证设计对比"),
    ):
        dimension = getattr(comparison, name)
        lines.extend([
            f"## {title}", "",
            f"**判断：{dimension_labels[dimension.status]}**", "",
            f"- 论文内容：{dimension.paper_summary}",
            f"- 在研项目：{dimension.project_summary}",
            f"- 对比结果：{dimension.difference}",
            f"- 对项目的意义：{dimension.project_implication}",
        ])
        for ev in dimension.paper_evidence:
            lines.extend([
                "", f"> {ev.verbatim_quote}",
                f"> 来源：PDF 第 {ev.pdf_page} 页 · {ev.locator_detail or ev.evidence_type}",
            ])
        for ev in dimension.local_evidence:
            lines.extend(["", f"> {ev.quote}", f"> 来源：{ev.source_name} · {ev.locator}"])

    lines.extend(["", "## 可借鉴的具体经验与落地建议", ""])
    if not comparison.borrowable_insights:
        lines.append("当前没有同时通过论文证据和本地研究证据核验的可借鉴经验。")
    for index, insight in enumerate(comparison.borrowable_insights, 1):
        lines.extend([
            f"### {index}. {insight.title}", "",
            f"- 优先级：{insight.priority} · 迁移类型：{insight.transferability}",
            f"- 论文贡献：{insight.paper_contribution}",
            f"- 对当前项目的价值：{insight.relevance_to_project}",
            f"- 对应缺口或待决策事项：{insight.target_gap_or_decision}",
            f"- Anchor Card 编号：缺口 {', '.join(insight.target_gap_ids) or '无'}；开放决策 {', '.join(insight.target_decision_ids) or '无'}",
            f"- 预期项目收益：{insight.expected_project_value}", "",
            "**适用条件**",
            *[f"- {item}" for item in insight.applicability_conditions], "",
            "**局限与失效条件**",
            *[f"- {item}" for item in insight.limitations_and_failure_conditions], "",
            "**落地步骤**",
            *[f"{i}. {item}" for i, item in enumerate(insight.implementation_steps, 1)], "",
            f"**最小验证：** {insight.minimum_validation}", "",
            f"**成功判据：** {insight.success_criteria}",
        ])
        for ev in insight.paper_evidence:
            lines.extend(["", f"> {ev.verbatim_quote}", f"> 来源：PDF 第 {ev.pdf_page} 页"])
        for ev in insight.local_evidence:
            lines.extend(["", f"> {ev.quote}", f"> 来源：{ev.source_name} · {ev.locator}"])
        lines.append("")

    lines.extend(["## 不建议直接迁移的内容", ""])
    lines.extend(
        [f"- {item}" for item in comparison.non_transferable_findings]
        or ["暂无经过证据支持的明确排除项。"]
    )
    lines.extend(["", "## 尚未解决的不确定性", ""])
    lines.extend([f"- {item}" for item in comparison.uncertainties] or ["暂无额外不确定性说明。"])
    lines.extend([
        "", "## 证据核验",
        f"- 状态：{evidence_validation['status']}",
        f"- 通过：{evidence_validation['passed']} / {evidence_validation['total']}",
        f"- 未通过：{evidence_validation['failed']}",
        f"- 因证据未通过而移除的借鉴建议：{evidence_validation['rejected_insights']}",
        "",
        "精确引文定位只证明文字出现在相应来源位置，不单独证明论文解释正确、创新性判断成立或方法能够迁移。",
    ])
    if not anchor_confirmed:
        lines.extend([
            "",
            "**重要提示：** Anchor Card 由模型根据本地材料生成，尚未由研究者确认；当前分诊等级仅供预览。",
        ])
    if warnings:
        lines.extend(["", "## 系统提示", "", *[f"- {warning}" for warning in warnings]])
    return "\n".join(lines) + "\n"


class AnalysisService:
    def __init__(self, github_client=None, router_factory: Callable | None = None):
        self.github_client = github_client or GitHubProjectClient(token=os.getenv("GITHUB_TOKEN"))
        self.router_factory = router_factory or default_router_factory

    def analyze(
        self,
        instruction: str,
        target_pdf_name: str | None,
        target_pdf: bytes | None,
        local_items: list[tuple[str, bytes]],
        anchor_file_name: str | None = None,
        anchor_file: bytes | None = None,
    ) -> dict:
        try:
            parsed = parse_instruction(instruction)
        except InstructionError as error:
            raise AnalysisError(error.code, error.message, 422) from None

        if not target_pdf or not target_pdf_name:
            raise AnalysisError(
                "target_pdf_missing",
                "没有提供待分析论文 PDF。请上传目标论文原始 PDF，并在指令中写明其标题或 DOI。",
            )
        if len(target_pdf) > 25 * 1024 * 1024:
            raise AnalysisError("target_pdf_too_large", "待分析论文 PDF 超过 25 MB 限制。", 413)
        if anchor_file is not None:
            local_items = [*local_items, ("anchor.yaml", anchor_file)]
        try:
            materials = load_materials(local_items)
        except MaterialError as error:
            raise AnalysisError(error.code, error.message, 422) from None

        try:
            repository = self.github_client.inspect(parsed.repository.url)
        except GitHubProjectError as error:
            raise AnalysisError(error.code, error.message, error.status_code) from None

        try:
            router = self.router_factory()
        except AnalysisError:
            raise
        except Exception as error:  # noqa: BLE001
            raise AnalysisError(
                "models_unavailable",
                f"模型服务或配置无法初始化（{type(error).__name__}）。请检查 config/models.yaml 和模型服务状态。",
                503,
            ) from None

        anchor = find_anchor(materials)
        anchor_confirmed = anchor is not None
        warnings = []
        if anchor is None:
            anchor_budget = min(30_000, router.config.audit.context_chars)
            anchor_materials = prompt_materials(materials, max_chars=anchor_budget)
            anchor_coverage = material_context_coverage(materials, anchor_budget)
            try:
                anchor = router.ask(
                    "audit",
                    prompt_resource("project_anchor.md"),
                    {
                        "analysis_target": parsed.analysis_target,
                        "local_material_coverage": anchor_coverage,
                        "local_project_documents": anchor_materials,
                    },
                    Anchor,
                )
            except (ValueError, ValidationError) as error:
                raise AnalysisError(
                    "project_anchor_generation_failed",
                    f"无法从本地材料可靠生成项目 Anchor Card：{error}。请上传现有 Anchor Card 或补充研究方案/手稿。",
                    502,
                ) from None
            if "材料未说明" in anchor.core_research_question:
                raise AnalysisError(
                    "project_context_insufficient",
                    "本地材料不足以确定在研项目的核心科学问题。请补充研究方案、手稿或 Anchor Card。",
                    422,
                )
            warnings.append("Anchor Card 由模型从本地文件生成，建议研究者确认研究问题、缺口和方法描述。")
            if anchor_coverage["context_truncated"] or anchor_coverage["source_extraction_truncated"]:
                warnings.append("生成 Anchor Card 时本地材料存在截断；未提供给模型的内容不能被视为不存在。")

        try:
            with tempfile.TemporaryDirectory(prefix="rtpr-target-") as directory:
                paper_path = Path(directory) / Path(target_pdf_name).name
                paper_path.write_bytes(target_pdf)
                source: Source = read_source(paper_path)
                paper_context = source.context("audit", min(router.config.audit.context_chars, 24_000))
                if paper_context["context_is_partial"]:
                    warnings.append("目标论文深审上下文不完整；未输入模型的页面或片段不用于形成否定性判断。")
                local_budget = min(24_000, router.config.audit.context_chars)
                local_documents = prompt_materials(materials, max_chars=local_budget)
                local_coverage = material_context_coverage(materials, local_budget)
                if local_coverage["context_truncated"] or local_coverage["source_extraction_truncated"]:
                    warnings.append("本地研究材料存在上下文或文件解析截断；未提供给模型的内容不能被视为不存在。")
                triage_report = Engine(anchor, router).run(source)
                comparison = router.ask(
                    "audit",
                    prompt_resource("project_comparison.md"),
                    {
                        "analysis_target": parsed.analysis_target,
                        "anchor": anchor.model_dump(mode="json"),
                        "triage_report": triage_report.model_dump(mode="json"),
                        "paper": paper_context,
                        "local_material_coverage": local_coverage,
                        "local_project_documents": local_documents,
                    },
                    ResearchComparison,
                )
        except AnalysisError:
            raise
        except (ValueError, OSError, ValidationError) as error:
            raise AnalysisError("analysis_execution_failed", f"RTPR 分析执行失败：{error}", 502) from None
        except Exception as error:  # noqa: BLE001
            raise AnalysisError(
                "analysis_execution_failed",
                f"RTPR 分析执行失败（{type(error).__name__}）。请检查模型服务、PDF 和本地配置。",
                502,
            ) from None

        if comparison.analysis_target.strip().casefold() != parsed.analysis_target.strip().casefold():
            warnings.append("模型返回的分析对象与指令不完全一致，报告按原始指令标记。")
            comparison = comparison.model_copy(update={"analysis_target": parsed.analysis_target})

        identity_status = target_pdf_identity(parsed.analysis_target, source)
        if identity_status == "mismatch":
            warnings.append("上传 PDF 的标题或首页内容与指令中的分析对象不匹配，已停止输出借鉴结论。")
            comparison = suppress_unmatched_comparison(comparison)
        elif identity_status == "not_verifiable":
            warnings.append("分析对象为 DOI/URL，无法仅凭 PDF 标题自动确认论文身份，请人工核对上传文件。")

        comparison, target_validation = validate_insight_targets(comparison, anchor)
        if target_validation["rejected_insights"]:
            warnings.append("部分借鉴建议无法对应到 Anchor Card 中已定义的缺口或开放决策，已移除。")
        comparison, absence_warnings = downgrade_absence_claims(
            comparison, paper_context, local_coverage
        )
        warnings.extend(absence_warnings)
        comparison, evidence_validation = validate_comparison_evidence(
            comparison, source, paper_context, local_documents
        )
        if identity_status == "mismatch":
            evidence_validation["status"] = "blocked_target_mismatch"
        if evidence_validation["failed"]:
            warnings.append("部分比较结论未通过原文定位核验，相关维度已降级，未验证的借鉴建议已移除。")

        triage_tier = triage_report.tier or "Pending"
        if not anchor_confirmed:
            triage_tier = "Pending（Anchor Card 尚未确认）"
        if identity_status != "matched":
            triage_tier = "Pending（待确认上传 PDF 与分析对象一致）"
        if target_validation["status"] != "passed":
            triage_tier = "Pending（借鉴建议缺口编号待复核）"

        markdown = render_analysis_markdown(
            parsed.analysis_target,
            source.title,
            repository,
            anchor,
            anchor_confirmed,
            triage_tier,
            comparison,
            evidence_validation,
            warnings,
        )
        return {
            "status": (
                "completed"
                if not evidence_validation["failed"] and identity_status == "matched" and anchor_confirmed and target_validation["status"] == "passed"
                else "needs_review"
            ),
            "instruction": {
                "repository_url": parsed.repository.url,
                "repository": parsed.repository.full_name,
                "analysis_target": parsed.analysis_target,
            },
            "repository": {
                "full_name": repository.full_name,
                "url": repository.repository_url,
                "default_branch": repository.default_branch,
                "commit_sha": repository.commit_sha,
                "remote_version": repository.remote_version,
                "local_runtime_version": repository.local_runtime_version,
                "execution_mode": repository.execution_mode,
                "capabilities": list(repository.capabilities),
            },
            "anchor": anchor.model_dump(mode="json"),
            "anchor_confirmed": anchor_confirmed,
            "triage": {
                "tier": triage_tier,
                "screen_decision": triage_report.screen.decision,
                "source_title": source.title,
                "target_pdf_identity": identity_status,
                "rationale": (
                    triage_report.audit.tier_rationale
                    if triage_report.audit else triage_report.screen.rationale
                ),
                "notes": triage_report.notes,
                "report": triage_report.model_dump(mode="json"),
            },
            "comparison": comparison.model_dump(mode="json"),
            "local_material_coverage": local_coverage,
            "target_validation": target_validation,
            "evidence_validation": evidence_validation,
            "warnings": warnings,
            "markdown": markdown,
        }
