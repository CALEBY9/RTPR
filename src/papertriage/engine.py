from __future__ import annotations

from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files
from pathlib import Path

from .models import Router, digest
from .schema import (
    Anchor,
    AuditDraft,
    Evidence,
    MethodTransfer,
    QuoteCheck,
    Report,
    ScreenDraft,
    Tier,
)
from .source import Source
from .verify import VERIFICATION_POLICY, Verifier


def resource(name: str) -> str:
    return files("papertriage").joinpath("resources", name).read_text(encoding="utf-8")


class Engine:
    def __init__(self, anchor: Anchor, router: Router, prompts: Path | None = None):
        self.anchor = anchor
        self.router = router
        self.prompts = {
            name: (prompts / f"{name}.md").read_text(encoding="utf-8-sig")
            if prompts else resource(f"{name}.md")
            for name in ("screen", "audit")
        }
        if any(not prompt.strip() for prompt in self.prompts.values()):
            raise ValueError("screen and audit prompts must contain text")
        self.anchor_digest = digest(anchor.model_dump_json())
        self.config_digest = digest(router.config.model_dump_json())
        self.prompt_digests = {stage: digest(text) for stage, text in self.prompts.items()}
        self.engine_version = version("rtpr")
        try:
            adapter_version = version("litellm")
        except PackageNotFoundError:
            adapter_version = "absent"
        self.fingerprint = digest("|".join((
            self.anchor_digest, self.config_digest, *self.prompt_digests.values(),
            self.engine_version, adapter_version, version("pymupdf"), version("rapidfuzz"),
            VERIFICATION_POLICY,
        )))

    def fingerprint_for(self, source: Source) -> str:
        document = source.document
        if document is None:
            return self.fingerprint
        return digest("|".join((
            self.fingerprint,
            document.schema_version,
            document.parser_name,
            document.parser_version,
        )))

    def run(self, source: Source) -> Report:
        verifier = Verifier(source)
        payload = {"anchor": self.anchor.model_dump(mode="json")}
        screen_context = source.context("screen", self.router.config.screen.context_chars)
        screen = self.router.ask(
            "screen", self.prompts["screen"],
            {**payload, "paper": screen_context},
            ScreenDraft,
        )
        screen_check = (
            check_model_evidence(verifier, screen.evidence, screen_context)
            if screen.evidence else None
        )
        notes = []
        checks: dict[str, QuoteCheck] = {}
        audit = None
        if not early_exclusion(self.anchor, screen, screen_check):
            if screen.decision == "exclude":
                notes.append("初筛排除条件未通过，已转入深审。")
            context = source.context("audit", self.router.config.audit.context_chars)
            if context["context_is_partial"]:
                notes.append("深审输入经过字符预算截取，原文回查仍覆盖所有可提取页。")
            audit = self.router.ask(
                "audit", self.prompts["audit"],
                {**payload, "paper": context},
                AuditDraft,
            )
            checks = {
                slot: check_model_evidence(verifier, evidence, context)
                for slot, evidence in audit.evidence_by_slot().items()
            }
            gap_ids = {gap.id for gap in self.anchor.top_vulnerabilities}
            for item in audit.method_transfers:
                if item.target_vulnerability_id not in gap_ids:
                    notes.append(f"方法模块指向锚点卡中未定义的缺口 {item.target_vulnerability_id}。")
            if audit.relevance is None:
                notes.append("缺少结构化项目相关性判断，不能自动通过 A/B/C 分流。")
            else:
                unknown_ids = set(audit.relevance.matched_vulnerability_ids) - gap_ids
                if unknown_ids:
                    notes.append(
                        "项目相关性判断引用了锚点卡中未定义的缺口："
                        + ", ".join(sorted(unknown_ids))
                    )
                if not relevance_evidence_exact(audit, checks):
                    notes.append("项目相关性证据未全部通过原文核验，分流需人工复核。")

        tier = admitted_tier(self.anchor, screen, screen_check, audit, checks)
        if tier is None:
            notes.append("分流待复核。请检查项目相关性、迁移边界、定级引文和缺口编号。")
        if source.blank_pages:
            notes.append("部分 PDF 页缺少可提取文本，可能影响审计覆盖。")
        if source.document is not None:
            if source.document.warnings:
                notes.extend(source.document.warnings)
            review_pages = [
                page.page_number for page in source.document.pages
                if page.quality.status == "review_required"
            ]
            if review_pages:
                notes.append(
                    "以下页面存在解析警告，需检查原 PDF：" + ", ".join(map(str, review_pages))
                )
        return Report(
            version="0.1", created_at=datetime.now(UTC), project_id=self.anchor.project_id,
            anchor_digest=self.anchor_digest, source_file=source.name, source_sha256=source.sha256,
            page_count=len(source.pages), blank_pages=source.blank_pages, source_title=source.title,
            engine_version=self.engine_version, cache_fingerprint=self.fingerprint_for(source),
            screen_model=self.router.config.screen.model, audit_model=self.router.config.audit.model,
            config_digest=self.config_digest,
            screen_prompt_digest=self.prompt_digests["screen"],
            audit_prompt_digest=self.prompt_digests["audit"],
            screen=screen, screen_check=screen_check, audit=audit, tier=tier, checks=checks, notes=notes,
            verification_policy=VERIFICATION_POLICY,
        )


def exact(check: QuoteCheck | None) -> bool:
    return check is not None and check.status == "exact_on_page"


def check_model_evidence(verifier: Verifier, evidence: Evidence, context: dict) -> QuoteCheck:
    excerpts = (
        item["text"] for item in context["snippets"]
        if item["pdf_page"] == evidence.pdf_page
    )
    return verifier.check(evidence, excerpts=excerpts)


def early_exclusion(anchor: Anchor, screen: ScreenDraft, check: QuoteCheck | None) -> bool:
    return (
        screen.decision == "exclude"
        and exact(check)
        and any(rule.id == screen.exclusion_id for rule in anchor.exclusion_rules)
    )


def relevance_evidence_exact(audit: AuditDraft, checks: dict[str, QuoteCheck]) -> bool:
    if audit.relevance is None:
        return False
    return all(
        exact(checks.get(f"relevance_{index}"))
        for index, _ in enumerate(audit.relevance.evidence, 1)
    )


def eligible_methods(
    anchor: Anchor,
    audit: AuditDraft,
    checks: dict[str, QuoteCheck],
) -> list[MethodTransfer]:
    gap_ids = {gap.id for gap in anchor.top_vulnerabilities}
    return [
        item for index, item in enumerate(audit.method_transfers, 1)
        if item.boundary_fit in {"high", "medium"}
        and item.transferability in {"direct", "adaptable", "mechanism_only"}
        and item.target_vulnerability_id in gap_ids
        and exact(checks.get(f"method_{index}"))
    ]


def relevance_supports_tier(
    anchor: Anchor,
    audit: AuditDraft,
    checks: dict[str, QuoteCheck],
) -> bool:
    relevance = audit.relevance
    if relevance is None or not relevance_evidence_exact(audit, checks):
        return False

    valid_gap_ids = {gap.id for gap in anchor.top_vulnerabilities}
    if set(relevance.matched_vulnerability_ids) - valid_gap_ids:
        return False

    relations = set(relevance.relation_types)
    if audit.proposed_tier == "A":
        return (
            bool(relations & {"direct_gap_evidence", "transferable_method"})
            and bool(set(relevance.matched_vulnerability_ids) & valid_gap_ids)
            and relevance.problem_fit in {"high", "medium"}
            and relevance.context_fit in {"high", "medium"}
            and relevance.actionability in {"high", "medium"}
            and relevance.method_transferability in {"high", "medium"}
        )
    if audit.proposed_tier == "B":
        return (
            bool(relations & {"counter_evidence", "conceptual_framing"})
            and relevance.problem_fit in {"high", "medium"}
            and relevance.incremental_value in {"high", "medium"}
        )
    if audit.proposed_tier == "C":
        return (
            bool(relations & {"citation_support", "contextual_background"})
            and relevance.problem_fit in {"high", "medium"}
            and relevance.incremental_value in {"high", "medium"}
        )
    if audit.proposed_tier == "D":
        return "irrelevant" in relations
    return False


def admitted_tier(
    anchor: Anchor,
    screen: ScreenDraft,
    screen_check: QuoteCheck | None,
    audit: AuditDraft | None,
    checks: dict[str, QuoteCheck],
) -> Tier | None:
    if audit is None:
        return "D" if early_exclusion(anchor, screen, screen_check) else None
    tier = audit.proposed_tier
    if not exact(checks.get("decision")):
        return None
    if not relevance_supports_tier(anchor, audit, checks):
        return None
    if tier == "A" and not eligible_methods(anchor, audit, checks):
        return None
    if tier == "B" and not exact(checks.get("perspective")):
        return None
    if tier == "C" and not exact(checks.get("citation")):
        return None
    return tier
