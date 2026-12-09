from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from papertriage.cli import app
from papertriage.demo import DemoRouter, create_pdfs
from papertriage.engine import Engine, resource
from papertriage.models import load_yaml
from papertriage.output import digest_markdown, save_result
from papertriage.schema import Anchor, Evidence, ScreenDraft
from papertriage.source import Source, read_source
from papertriage.verify import Verifier


def evidence(quote: str, page: int = 1, **extra) -> Evidence:
    return Evidence(
        verbatim_quote=quote, pdf_page=page, locator_detail=None,
        evidence_type="unknown", inference_strength="unknown", **extra,
    )


@pytest.mark.parametrize("quote", ["word " * 26, "字" * 41])
def test_quote_limits(quote):
    with pytest.raises(ValidationError, match="up to 25"):
        evidence(quote)


def test_model_cannot_mark_a_quote_verified():
    with pytest.raises(ValidationError, match="verified_in_source"):
        evidence("Observed trial", verified_in_source=True)


@pytest.mark.parametrize("quote", ["Coverage reached 82", "Coverage reached 92.3 percent", "82.3 percent"])
def test_number_edits_and_fragments_do_not_pass(quote):
    source = Source("test.pdf", "hash", "test", (("Coverage reached 182.3 percent. Coverage reached 82.34 percent.",),))
    assert Verifier(source).check(evidence(quote)).status != "exact_on_page"


def test_checks_are_page_and_block_specific():
    source = Source("test.pdf", "hash", "test", (
        ("Stations excluded from", "calibration were visited."),
        ("Stations excluded from\ncalibration were visited.",),
    ))
    quote = "Stations excluded from calibration were visited."
    check = Verifier(source).check(evidence(quote))
    assert check.status == "exact_elsewhere"
    assert check.candidate_pages == [2]
    assert Verifier(source).check(evidence(quote, 2)).status == "exact_on_page"
    assert Verifier(source).check(evidence(quote, 3)).status == "invalid_page"


def test_exact_match_preserves_scientific_symbols():
    source = Source("test.pdf", "hash", "test", (("Water ﬂow was −0.7 m³. 使用RMSE衡量。",),))
    verifier = Verifier(source)
    assert verifier.check(evidence("Water flow was −0.7 m³")).status == "exact_on_page"
    assert verifier.check(evidence("Water flow was 0.7 m3")).status != "exact_on_page"
    assert verifier.check(evidence("RMSE")).status == "exact_on_page"


@pytest.mark.parametrize(("original", "fragment"), [
    ("The offset was -0.7 per station.", "0.7 per station."),
    ("The offset was −0.7 per station.", "0.7 per station."),
    ("The probability was .05 in all runs.", "05 in all runs."),
    ("The reported area was 1.2 × 10−3 m².", "The reported area was 1.2"),
    ("The filter was < 0.25 for each station.", "0.25 for each station."),
])
def test_numeric_fragment_preserves_sign_operator_and_scale(original, fragment):
    source = Source("test.pdf", "hash", "test", ((original,),))
    verifier = Verifier(source)
    assert verifier.check(evidence(original)).status == "exact_on_page"
    assert verifier.check(evidence(fragment)).status == "fragment_on_page"


def test_batched_demo_and_reuse(tmp_path):
    runner = CliRunner()
    flags = ["--workspace", str(tmp_path)]
    result = runner.invoke(app, ["demo", *flags])
    assert result.exit_code == 0, result.output
    assert "A=1 B=1 C=1 D=1 pending=1 errors=0 cached=0 exact_quote_checks=10/13" in result.output
    reports = {
        item["source_file"]: item
        for path in tmp_path.glob("reports/*/*.json")
        for item in [json.loads(path.read_text(encoding="utf-8"))]
    }
    assert reports["D.pdf"]["audit"] is None
    assert reports["pending.pdf"]["tier"] is None
    assert reports["pending.pdf"]["checks"]["citation"]["status"] == "similar_on_page"
    assert reports["pending.pdf"]["checks"]["relevance_1"]["status"] == "similar_on_page"
    assert reports["A.pdf"]["audit"]["relevance"]["matched_vulnerability_ids"] == ["V1"]
    rerun = runner.invoke(app, ["demo", *flags])
    assert rerun.exit_code == 0, rerun.output
    assert "cached=4" in rerun.output
    digest = runner.invoke(app, ["digest", "--anchor", str(tmp_path / "anchor.yaml"), *flags])
    assert digest.exit_code == 0, digest.output
    assert "按站点留出" in digest.output
    assert "界定现有评估" in digest.output
    assert "Coverage mismatch" not in digest.output


def make_engine(tmp_path: Path, router=None):
    yaml_path = tmp_path / "anchor.yaml"
    yaml_path.write_text(resource("anchor.yaml"), encoding="utf-8")
    return Engine(load_yaml(yaml_path, Anchor), router or DemoRouter())


def test_screening_requires_a_real_rule_and_correct_page(tmp_path):
    class InvalidExclusionRouter(DemoRouter):
        def ask(self, stage, prompt, payload, schema):
            answer = super().ask(stage, prompt, payload, schema)
            if stage == "screen":
                return ScreenDraft(decision="exclude", rationale="scope mismatch", exclusion_id="E1",
                                   evidence=evidence("We studied only the recognition of handwritten digits.", 2))
            return answer

    engine = make_engine(tmp_path, InvalidExclusionRouter())
    source = read_source(create_pdfs(tmp_path / "inbox")[0])
    result = engine.run(source)
    assert result.screen_check.status == "invalid_page"
    assert result.tier == "A"
    assert result.audit is not None


def test_screening_cannot_cite_unseen_methods(tmp_path):
    quote = "Only handwriting was tested."

    class OutOfScopeRouter(DemoRouter):
        def ask(self, stage, prompt, payload, schema):
            if stage == "screen":
                assert all(quote not in snippet["text"] for snippet in payload["paper"]["snippets"])
                return ScreenDraft(
                    decision="exclude", rationale="scope mismatch", exclusion_id="E1", evidence=evidence(quote),
                )
            return super().ask(stage, prompt, payload, schema)

    source = Source("test.pdf", "hash", "Spatial holdout", ((
        "Abstract\nWe evaluated the classifier on stations excluded from calibration.",
        f"Methods\n{quote}",
    ),))
    result = make_engine(tmp_path, OutOfScopeRouter()).run(source)
    assert result.screen_check.status == "exact_outside_context"
    assert result.audit is not None
    assert result.tier == "A"


def test_audit_cannot_use_unseen_evidence_to_assign_tier(tmp_path):
    class ShortAuditRouter(DemoRouter):
        config = DemoRouter.config.model_copy(update={
            "audit": DemoRouter.settings.model_copy(update={"context_chars": 500}),
        })

    source = Source("test.pdf", "hash", "Spatial holdout", ((
        "Methods\n" + "Description. " * 50,
        "We evaluated the classifier on stations excluded from calibration.",
    ),))
    result = make_engine(tmp_path, ShortAuditRouter()).run(source)
    assert result.checks["decision"].status == "exact_outside_context"
    assert result.checks["method_1"].status == "exact_outside_context"
    assert result.checks["relevance_1"].status == "exact_outside_context"
    assert result.tier is None


@pytest.mark.parametrize("edit", ["different_quote", "missing_checks"])
def test_rejects_reports_with_checks_detached_from_drafts(tmp_path, edit):
    engine = make_engine(tmp_path)
    source = read_source(create_pdfs(tmp_path / "inbox")[0])
    _, first, _ = save_result(tmp_path, engine, source, refresh=False)
    path = first.with_suffix(".json")
    report = json.loads(path.read_text(encoding="utf-8"))
    if edit == "different_quote":
        report["audit"]["method_transfers"][0]["evidence"]["verbatim_quote"] = "Fabricated evidence."
        report["audit"]["method_transfers"][0]["ab_test_proposal"] = "FABRICATED ACTION"
    else:
        report["checks"] = {}
    path.write_text(json.dumps(report), encoding="utf-8")

    summary = digest_markdown(tmp_path, engine.anchor, None)
    assert "另有 1 份" in summary
    assert "Spatial holdout" not in summary
    assert "FABRICATED ACTION" not in summary
    _, updated, reused = save_result(tmp_path, engine, source, refresh=False)
    assert not reused and updated != first and path.is_file()


@pytest.mark.parametrize("edit", ["legacy", "wrong_tier"])
def test_digest_treats_old_or_inconsistent_tiers_as_pending(tmp_path, edit):
    engine = make_engine(tmp_path)
    source = read_source(create_pdfs(tmp_path / "inbox")[0])
    _, first, _ = save_result(tmp_path, engine, source, refresh=False)
    path = first.with_suffix(".json")
    report = json.loads(path.read_text(encoding="utf-8"))
    if edit == "legacy":
        del report["verification_policy"]
    else:
        report["tier"] = "B"
    path.write_text(json.dumps(report), encoding="utf-8")

    summary = digest_markdown(tmp_path, engine.anchor, None)
    assert "A 0 · B 0 · C 0 · D 0 · pending 1" in summary
    assert "Spatial holdout" not in summary
    if edit == "legacy":
        assert "1 份报告使用旧版或未知的核验规则" in summary


def test_verify_command_checks_web_draft_json_offline(tmp_path):
    pdf = create_pdfs(tmp_path / "inbox")[0]
    quote = evidence("We evaluated the classifier on stations excluded from calibration.")
    altered = evidence("We evaluated the classifier on stations included in calibration.")
    manifest = tmp_path / "quotes.json"
    manifest.write_text(json.dumps({"quotes": [quote.model_dump(), altered.model_dump()]}), encoding="utf-8")
    runner = CliRunner()

    result = runner.invoke(app, ["verify", str(pdf), str(manifest)])
    assert result.exit_code == 2, result.output
    output = json.loads(result.output)
    assert output["source_sha256"] == read_source(pdf).sha256
    assert output["exact_on_page"] == 1 and output["total"] == 2
    assert output["checks"][0]["status"] == "exact_on_page"
    manifest.write_text(json.dumps({"quotes": [quote.model_dump()]}), encoding="utf-8")
    assert runner.invoke(app, ["verify", str(pdf), str(manifest)]).exit_code == 0


def test_refresh_and_prompt_change_create_new_reports(tmp_path):
    engine = make_engine(tmp_path)
    source = read_source(create_pdfs(tmp_path / "inbox")[0])
    _, first, _ = save_result(tmp_path, engine, source, refresh=False)
    _, repeated, cached = save_result(tmp_path, engine, source, refresh=False)
    assert cached and repeated == first
    _, refreshed, cached = save_result(tmp_path, engine, source, refresh=True)
    assert not cached and refreshed != first and first.is_file()
    for stage in ("screen", "audit"):
        (tmp_path / f"{stage}.md").write_text(resource(f"{stage}.md") + "\nchanged", encoding="utf-8")
    changed = Engine(engine.anchor, DemoRouter(), prompts=tmp_path)
    _, modified, cached = save_result(tmp_path, changed, source, refresh=False)
    assert not cached and modified != refreshed



def test_a_tier_requires_transferability_not_just_a_novel_method(tmp_path):
    class NonTransferableRouter(DemoRouter):
        def ask(self, stage, prompt, payload, schema):
            answer = super().ask(stage, prompt, payload, schema)
            if stage == "audit" and answer.method_transfers:
                method = answer.method_transfers[0].model_copy(
                    update={"transferability": "non_transferable"}
                )
                return answer.model_copy(update={"method_transfers": [method]})
            return answer

    engine = make_engine(tmp_path, NonTransferableRouter())
    source = read_source(create_pdfs(tmp_path / "inbox")[0])
    report = engine.run(source)

    assert report.audit is not None
    assert report.audit.method_transfers[0].transferability == "non_transferable"
    assert report.tier is None


def test_missing_project_relevance_cannot_receive_an_automatic_tier(tmp_path):
    class MissingRelevanceRouter(DemoRouter):
        def ask(self, stage, prompt, payload, schema):
            answer = super().ask(stage, prompt, payload, schema)
            if stage == "audit":
                return answer.model_copy(update={"relevance": None})
            return answer

    engine = make_engine(tmp_path, MissingRelevanceRouter())
    source = read_source(create_pdfs(tmp_path / "inbox")[0])
    report = engine.run(source)

    assert report.audit is not None
    assert report.audit.relevance is None
    assert report.tier is None
    assert any("缺少结构化项目相关性判断" in note for note in report.notes)


def test_unknown_gap_id_in_relevance_cannot_receive_an_automatic_tier(tmp_path):
    class UnknownGapRouter(DemoRouter):
        def ask(self, stage, prompt, payload, schema):
            answer = super().ask(stage, prompt, payload, schema)
            if stage == "audit" and answer.relevance is not None:
                relevance = answer.relevance.model_copy(
                    update={"matched_vulnerability_ids": ["V999"]}
                )
                return answer.model_copy(update={"relevance": relevance})
            return answer

    engine = make_engine(tmp_path, UnknownGapRouter())
    source = read_source(create_pdfs(tmp_path / "inbox")[0])
    report = engine.run(source)

    assert report.tier is None
    assert any("V999" in note for note in report.notes)


def test_report_explains_project_relevance_and_transfer_conditions(tmp_path):
    engine = make_engine(tmp_path)
    source = read_source(create_pdfs(tmp_path / "inbox")[0])
    report, markdown_path, _ = save_result(tmp_path, engine, source, refresh=True)
    markdown = markdown_path.read_text(encoding="utf-8")

    assert report.tier == "A"
    assert "与在研项目的相关性" in markdown
    assert "直接对应项目缺口" in markdown
    assert "迁移类型 adaptable" in markdown
    assert "必要调整" in markdown
    assert "失效条件" in markdown
    assert "最小验证" in markdown


def test_legacy_report_without_relevance_remains_readable_but_pending(tmp_path):
    engine = make_engine(tmp_path)
    source = read_source(create_pdfs(tmp_path / "inbox")[0])
    _, markdown_path, _ = save_result(tmp_path, engine, source, refresh=True)
    json_path = markdown_path.with_suffix(".json")
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    payload["audit"].pop("relevance", None)
    payload["checks"].pop("relevance_1", None)
    json_path.write_text(json.dumps(payload), encoding="utf-8")

    summary = digest_markdown(tmp_path, engine.anchor, None)
    assert "pending 1" in summary
    assert "Spatial holdout" not in summary
