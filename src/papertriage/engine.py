from __future__ import annotations

from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files
from pathlib import Path

from .models import Router, digest
from .schema import Anchor, AuditDraft, QuoteCheck, Report, ScreenDraft
from .source import Source
from .verify import Verifier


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
        self.engine_version = version("papertriage")
        try:
            adapter_version = version("litellm")
        except PackageNotFoundError:
            adapter_version = "absent"
        self.fingerprint = digest("|".join((
            self.anchor_digest, self.config_digest, *self.prompt_digests.values(),
            self.engine_version, adapter_version, version("pymupdf"), version("rapidfuzz"),
        )))

    def run(self, source: Source) -> Report:
        verifier = Verifier(source)
        payload = {"anchor": self.anchor.model_dump(mode="json")}
        screen = self.router.ask(
            "screen", self.prompts["screen"],
            {**payload, "paper": source.context("screen", self.router.config.screen.context_chars)},
            ScreenDraft,
        )
        screen_check = verifier.check(screen.evidence) if screen.evidence else None
        rule_ids = {rule.id for rule in self.anchor.exclusion_rules}
        tier = None
        notes = []
        checks: dict[str, QuoteCheck] = {}
        audit = None
        if screen.decision == "exclude" and screen.exclusion_id in rule_ids and exact(screen_check):
            tier = "D"
        else:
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
            if audit.decision_evidence:
                checks["decision"] = verifier.check(audit.decision_evidence)
            for index, item in enumerate(audit.method_transfers, 1):
                checks[f"method_{index}"] = verifier.check(item.evidence)
            if audit.perspective:
                checks["perspective"] = verifier.check(audit.perspective.evidence)
            if audit.citation_slot:
                checks["citation"] = verifier.check(audit.citation_slot.evidence)
            gap_ids = {gap.id for gap in self.anchor.top_vulnerabilities}
            for item in audit.method_transfers:
                if item.target_vulnerability_id not in gap_ids:
                    notes.append(f"方法模块指向锚点卡中未定义的缺口 {item.target_vulnerability_id}。")
            primary_pass = {
                "A": any(
                    item.boundary_fit in {"high", "medium"}
                    and item.target_vulnerability_id in gap_ids
                    and exact(checks[f"method_{index}"])
                    for index, item in enumerate(audit.method_transfers, 1)
                ),
                "B": exact(checks.get("perspective")),
                "C": exact(checks.get("citation")),
                "D": True,
            }
            if exact(checks.get("decision")) and primary_pass.get(audit.proposed_tier, False):
                tier = audit.proposed_tier
            else:
                notes.append("分流待复核。请检查定级引文、主资产定位或缺口编号。")
        if source.blank_pages:
            notes.append("部分 PDF 页缺少可提取文本，可能影响审计覆盖。")
        return Report(
            version="0.1", created_at=datetime.now(UTC), project_id=self.anchor.project_id,
            anchor_digest=self.anchor_digest, source_file=source.name, source_sha256=source.sha256,
            page_count=len(source.pages), blank_pages=source.blank_pages, source_title=source.title,
            engine_version=self.engine_version, cache_fingerprint=self.fingerprint,
            screen_model=self.router.config.screen.model, audit_model=self.router.config.audit.model,
            config_digest=self.config_digest,
            screen_prompt_digest=self.prompt_digests["screen"],
            audit_prompt_digest=self.prompt_digests["audit"],
            screen=screen, screen_check=screen_check, audit=audit, tier=tier, checks=checks, notes=notes,
        )


def exact(check: QuoteCheck | None) -> bool:
    return check is not None and check.status == "exact_on_page"
