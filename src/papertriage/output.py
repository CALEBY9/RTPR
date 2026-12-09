from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, date
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from .engine import Engine, admitted_tier, eligible_methods, exact
from .models import digest
from .schema import Anchor, QuoteCheck, Report, Tier
from .source import Source
from .verify import VERIFICATION_POLICY


STATUS = {
    "exact_on_page": "指定页精确命中",
    "exact_outside_context": "指定页精确命中，超出该模型阶段收到的文本",
    "exact_elsewhere": "指定页未命中，其他页精确命中",
    "fragment_on_page": "指定页含相同片段，但引文截断了词或数值",
    "similar_on_page": "指定页仅有相似文本",
    "not_found": "未命中",
    "invalid_page": "页码超出范围",
}
TIER_ACTION = {
    "A": "方法升级或补实验",
    "B": "重审引言或讨论",
    "C": "精准引用入位",
    "D": "归档备查",
}
RELATION_LABEL = {
    "direct_gap_evidence": "直接对应项目缺口",
    "transferable_method": "可迁移方法",
    "counter_evidence": "反面或冲突证据",
    "conceptual_framing": "理论或概念视角",
    "citation_support": "论证或方法引用支持",
    "contextual_background": "背景支持",
    "irrelevant": "实质关联不足",
    "uncertain": "证据不足，暂不能判断",
}


def plain(text: str) -> str:
    return re.sub(r"([\\`*_\[\]<>|!])", r"\\\1", " ".join(text.split()))


def quote_markdown(check: QuoteCheck) -> list[str]:
    item = check.evidence
    detail = f" · {plain(item.locator_detail)}" if item.locator_detail else ""
    warning = "，待人工复核" if not exact(check) else ""
    lines = [
        f"- PDF 第 {item.pdf_page} 页{detail} · {STATUS[check.status]}{warning}",
        f"- 模型标注的证据类型与推论强度 · {item.evidence_type} / {item.inference_strength}",
        "",
        f"> {plain(item.verbatim_quote)}",
    ]
    if check.candidate_pages:
        lines += ["", "候选页 " + ", ".join(map(str, check.candidate_pages))]
    if check.similarity is not None:
        lines += ["", f"相似度 {check.similarity:.1f}/100"]
    return lines


def report_markdown(report: Report) -> str:
    audit = report.audit
    title = audit.title if audit else report.source_title
    tier_label = f"{report.tier} · {TIER_ACTION[report.tier]}" if report.tier else "待复核"
    lines = [
        f"# {plain(title)}", "", f"**分流草稿 · {tier_label}**", "",
        "模型生成内容待人工复核。引文回查只覆盖指定 PDF 页文本。",
        "", f"- 课题 `{report.project_id}`",
        f"- 来源 {plain(report.source_file)} · {report.page_count} 页 · SHA-256 `{report.source_sha256}`",
        f"- 运行时间 {report.created_at.isoformat()}",
        "", "## 初筛", "",
        f"{report.screen.decision} · {plain(report.screen.rationale)}",
    ]
    if report.screen.exclusion_id:
        lines += ["", f"排除规则 {plain(report.screen.exclusion_id)}"]
    if report.screen_check:
        lines += ["", *quote_markdown(report.screen_check)]
    if audit:
        lines += [
            "", "## 分流与三维评估", "",
            f"建议等级 {audit.proposed_tier or '待定'} · {plain(audit.tier_rationale)}", "",
            f"- 方法 {audit.method_assessment.grade} · {plain(audit.method_assessment.rationale)}",
            f"- 视角 {audit.perspective_assessment.grade} · {plain(audit.perspective_assessment.rationale)}",
            f"- 引用 {audit.citation_assessment.grade} · {plain(audit.citation_assessment.rationale)}",
        ]
        if "decision" in report.checks:
            lines += ["", *quote_markdown(report.checks["decision"])]
        if audit.relevance:
            relevance = audit.relevance
            relations = "、".join(RELATION_LABEL[item] for item in relevance.relation_types)
            gaps = "、".join(relevance.matched_vulnerability_ids) or "未指定"
            lines += [
                "", "## 与在研项目的相关性", "",
                f"- 关系类型：{relations}",
                f"- 对应项目缺口：{gaps}",
                f"- 问题匹配：{relevance.problem_fit} · 情境匹配：{relevance.context_fit}",
                f"- 方法可迁移性：{relevance.method_transferability} · 证据强度：{relevance.evidence_strength}",
                f"- 可执行性：{relevance.actionability} · 增量价值：{relevance.incremental_value}",
                f"- 判断依据：{plain(relevance.rationale)}",
            ]
            for index, _ in enumerate(relevance.evidence, 1):
                check = report.checks.get(f"relevance_{index}")
                if check:
                    lines += ["", f"### 相关性证据 {index}", "", *quote_markdown(check)]
        for index, item in enumerate(audit.method_transfers, 1):
            lines += [
                "", f"### 方法组件 {plain(item.minimal_unit)}", "",
                f"- 锚点缺口 {plain(item.target_vulnerability_id)} · 边界匹配 {item.boundary_fit}",
                f"- 增益来源 {item.gain_source} · 迁移类型 {item.transferability}",
                f"- 原研究情境 {plain(item.source_context) if item.source_context else '未说明'}",
                f"- 目标项目匹配 {plain(item.target_context_fit) if item.target_context_fit else '未说明'}",
                f"- 预期收益 {plain(item.expected_benefit) if item.expected_benefit else '未说明'}",
                f"- 验证与局限 {plain(item.validation_and_limits)}",
                f"- 最小验证 {plain(item.ab_test_proposal)}",
                *(
                    ["- 必要调整：" + "；".join(plain(value) for value in item.required_adaptations)]
                    if item.required_adaptations else []
                ),
                *(
                    ["- 失效条件：" + "；".join(plain(value) for value in item.failure_conditions)]
                    if item.failure_conditions else []
                ),
                "", *quote_markdown(report.checks[f"method_{index}"]),
            ]
        if audit.perspective:
            item = audit.perspective
            lines += [
                "", "### 视角与改写", "", f"- {item.kind} · {plain(item.argument)}",
                f"- 修改动作 {plain(item.action)}",
                f"- 待复核落句 {plain(item.draft_sentence)}",
                "", *quote_markdown(report.checks["perspective"]),
            ]
        if audit.citation_slot:
            slot = audit.citation_slot
            lines += [
                "", "### 主引用位", "", f"- {slot.manuscript_section} · {slot.role}",
                f"- 待复核落句 {plain(slot.draft_sentence)}",
                f"- 入稿前核对 {plain(slot.caveat_check)}",
                "", *quote_markdown(report.checks["citation"]),
            ]
    if report.notes:
        lines += ["", "## 复核事项", "", *(f"- {plain(note)}" for note in report.notes)]
    return "\n".join(lines) + "\n"


def load_report(path: Path) -> Report | None:
    try:
        return Report.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValidationError):
        return None


def all_checks(report: Report) -> list[QuoteCheck]:
    return ([report.screen_check] if report.screen_check else []) + list(report.checks.values())


def current_tier(report: Report, anchor: Anchor) -> Tier | None:
    if report.verification_policy != VERIFICATION_POLICY:
        return None
    tier = admitted_tier(anchor, report.screen, report.screen_check, report.audit, report.checks)
    return tier if report.tier == tier else None


def save_result(root: Path, engine: Engine, source: Source, refresh: bool) -> tuple[Report, Path, bool]:
    folder = root / "reports" / f"project-{engine.anchor.project_id}"
    folder.mkdir(parents=True, exist_ok=True)
    fingerprint = engine.fingerprint_for(source)
    prefix = f"{source.sha256[:16]}-{fingerprint[:16]}"
    if not refresh:
        for path in sorted(folder.glob(f"{prefix}-*.json"), reverse=True):
            report = load_report(path)
            if (
                report is None
                or report.source_sha256 != source.sha256
                or report.cache_fingerprint != fingerprint
            ):
                continue
            if (
                current_tier(report, engine.anchor)
                and all(exact(check) for check in all_checks(report))
                and path.with_suffix(".md").is_file()
            ):
                return report, path.with_suffix(".md"), True
            # A newer pending rerun supersedes an earlier result for this configuration.
            break

    report = engine.run(source)
    stamp = report.created_at.strftime("%Y%m%dT%H%M%S%fZ")
    base = folder / f"{prefix}-{stamp}-{uuid4().hex[:8]}"
    md = base.with_suffix(".md")
    md.write_text(report_markdown(report), encoding="utf-8")
    temporary = base.with_suffix(".tmp")
    temporary.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    temporary.replace(base.with_suffix(".json"))
    return report, md, False


def digest_markdown(root: Path, anchor: Anchor, since: date | None) -> str:
    folder = root / "reports" / f"project-{anchor.project_id}"
    anchor_digest = digest(anchor.model_dump_json())
    latest: dict[str, tuple[Report, Path]] = {}
    invalid_reports = 0
    for path in folder.glob("*.json"):
        report = load_report(path)
        if report is None:
            invalid_reports += 1
            continue
        if report.anchor_digest != anchor_digest or report.project_id != anchor.project_id:
            continue
        if since and report.created_at.astimezone(UTC).date() < since:
            continue
        previous = latest.get(report.source_sha256)
        if previous is None or report.created_at > previous[0].created_at:
            latest[report.source_sha256] = (report, path)

    entries = [
        (report, path, current_tier(report, anchor))
        for report, path in sorted(latest.values(), key=lambda entry: entry[0].created_at, reverse=True)
    ]
    counts = Counter(tier or "pending" for _, _, tier in entries)
    legacy_reports = sum(report.verification_policy != VERIFICATION_POLICY for report, _, _ in entries)
    lines = [
        f"# {anchor.project_id} · 分诊汇总", "",
        "候选动作待人工复核。页级精确命中只确认引文文本。",
        "", f"当前锚点版本 · 按 PDF 内容去重后的报告共 {len(latest)} 份",
        "", " · ".join(f"{tier} {counts[tier]}" for tier in ("A", "B", "C", "D", "pending")),
    ]
    if invalid_reports:
        lines += ["", f"另有 {invalid_reports} 份无法读取或证据绑定不一致的 JSON 报告。"]
    if legacy_reports:
        lines += ["", f"{legacy_reports} 份报告使用旧版或未知的核验规则，已计入待复核。"]
    for report, path, tier in entries:
        audit = report.audit
        if tier not in {"A", "B"} or audit is None:
            continue
        lines += ["", f"## {tier} · {plain(audit.title)}", "", f"报告文件 `{path.name}`"]
        if tier == "A":
            for item in eligible_methods(anchor, audit, report.checks):
                lines += [
                    "",
                    (
                        f"- {plain(item.target_vulnerability_id)} · {item.transferability} · "
                        f"{plain(item.expected_benefit or item.ab_test_proposal)}"
                    ),
                    f"  最小验证：{plain(item.ab_test_proposal)}",
                ]
        elif audit.perspective:
            lines += ["", f"- {audit.perspective.kind} · {plain(audit.perspective.action)}"]
    return "\n".join(lines) + "\n"
