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
from papertriage.output import save_result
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


def test_batched_demo_and_reuse(tmp_path):
    runner = CliRunner()
    flags = ["--workspace", str(tmp_path)]
    result = runner.invoke(app, ["demo", *flags])
    assert result.exit_code == 0, result.output
    assert "A=1 B=1 C=1 D=1 pending=1 errors=0 cached=0 exact_quote_checks=7/9" in result.output
    reports = {
        item["source_file"]: item
        for path in tmp_path.glob("reports/*/*.json")
        for item in [json.loads(path.read_text(encoding="utf-8"))]
    }
    assert reports["D.pdf"]["audit"] is None
    assert reports["pending.pdf"]["tier"] is None
    assert reports["pending.pdf"]["checks"]["citation"]["status"] == "similar_on_page"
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
