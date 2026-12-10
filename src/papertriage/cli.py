from __future__ import annotations

import ipaddress
import json
import os
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Annotated

import pymupdf
import typer
import yaml
from pydantic import ValidationError

from .demo import DemoRouter, create_pdfs
from .engine import Engine, exact, resource
from .ingestion.registry import DEFAULT_PARSER_REGISTRY
from .models import LiteLLMRouter, Routing, load_yaml, validation_hint
from .output import all_checks, digest_markdown, save_result
from .schema import Anchor, EvidenceManifest
from .source import read_source
from .verify import VERIFICATION_POLICY, Verifier


app = typer.Typer(
    help="Reverse Triage of Prior Research (RTPR)",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)
Workspace = Annotated[Path, typer.Option(help="Local workspace for generated reports.")]
AnchorFile = Annotated[Path, typer.Option(help="Project anchor YAML file.")]


def _fail(message: str) -> None:
    typer.echo(message, err=True)
    raise typer.Exit(1)


def _emit_json(content: str, out: Path | None) -> None:
    if out is None:
        typer.echo(content, nl=False)
        return
    with out.open("x", encoding="utf-8") as handle:
        handle.write(content)
        handle.write("\n")
    typer.echo(str(out))


@app.command()
def init(
    project: Annotated[str, typer.Option(help="Project slug, for example coastal_monitoring.")],
    directory: Annotated[Path, typer.Option(help="Directory for editable anchor files.")] = Path("anchors"),
) -> None:
    """Create an editable example anchor for a new project."""
    try:
        values = yaml.safe_load(resource("anchor.yaml"))
        values["project_id"] = project
        card = Anchor.model_validate(values)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{card.project_id}.yaml"
        with path.open("x", encoding="utf-8") as handle:
            yaml.safe_dump(card.model_dump(), handle, allow_unicode=True, sort_keys=False)
    except (ValueError, OSError) as error:
        _fail(str(error))
    typer.echo(str(path))


@app.command()
def run(
    source: Annotated[Path, typer.Argument(help="A PDF file or a folder of PDFs.")],
    anchor: AnchorFile,
    models: Annotated[Path, typer.Option(help="Model routing YAML.")] = Path("config/models.yaml"),
    workspace: Workspace = Path("workspace"),
    prompts: Annotated[Path | None, typer.Option(help="Optional folder with screen.md and audit.md.")] = None,
    refresh: Annotated[bool, typer.Option(help="Run again and write a new report.")] = False,
    parser: Annotated[str, typer.Option(help="Registered parser adapter name.")] = "pymupdf",
) -> None:
    """Evaluate a paper or batch against a project anchor."""
    try:
        if source.is_file() and source.suffix.lower() == ".pdf":
            paths = [source]
        elif source.is_dir():
            paths = sorted(
                path for path in source.iterdir()
                if path.is_file() and path.suffix.lower() == ".pdf"
            )
        else:
            raise ValueError(f"expected a PDF or a PDF directory: {source}")
        card = load_yaml(anchor, Anchor)
        router = LiteLLMRouter(load_yaml(models, Routing))
        engine = Engine(card, router, prompts)
    except (ValueError, OSError) as error:
        _fail(str(error))
    _run_paths(paths, engine, workspace, refresh, parser_name=parser)


@app.command()
def inspect(
    source: Annotated[Path, typer.Argument(help="A PDF file to parse into the RTPR document model.")],
    parser: Annotated[str, typer.Option(help="Registered parser adapter name.")] = "pymupdf",
    out: Annotated[Path | None, typer.Option(help="Write JSON to a new file.")] = None,
) -> None:
    """Parse a PDF and export page, block, table, figure-caption and quality metadata."""
    try:
        document = DEFAULT_PARSER_REGISTRY.parse(parser, source)
        _emit_json(document.model_dump_json(indent=2), out)
    except (ValueError, OSError, pymupdf.FileDataError, ValidationError) as error:
        _fail(str(error))


@app.command()
def verify(
    source: Annotated[Path, typer.Argument(help="The source PDF.")],
    manifest: Annotated[Path, typer.Argument(help="JSON file containing a quotes array.")],
) -> None:
    """Check quoted PDF excerpts offline without invoking a model."""
    try:
        evidence = EvidenceManifest.model_validate_json(
            manifest.read_text(encoding="utf-8-sig")
        )
        paper = read_source(source)
    except ValidationError as error:
        _fail(validation_hint(error))
    except (ValueError, OSError, pymupdf.FileDataError) as error:
        _fail(str(error))

    verifier = Verifier(paper)
    checks = [verifier.check(item) for item in evidence.quotes]
    exact_count = sum(exact(check) for check in checks)
    typer.echo(json.dumps({
        "source_file": paper.name,
        "source_sha256": paper.sha256,
        "page_count": len(paper.pages),
        "verification_policy": VERIFICATION_POLICY,
        "exact_on_page": exact_count,
        "total": len(checks),
        "checks": [check.model_dump(mode="json") for check in checks],
    }, ensure_ascii=False, indent=2))
    if exact_count != len(checks):
        raise typer.Exit(2)


def _run_paths(
    paths: list[Path],
    engine: Engine,
    workspace: Path,
    refresh: bool,
    parser_name: str = "pymupdf",
) -> None:
    if not paths:
        _fail("No PDF files found.")
    tiers: Counter[str] = Counter()
    all_quotes = passed_quotes = failed = reused = 0
    for path in paths:
        try:
            report, output_path, cached = save_result(
                workspace, engine, read_source(path, parser_name), refresh
            )
        except (ValueError, OSError, pymupdf.FileDataError) as error:
            failed += 1
            typer.echo(f"{path.name}: {error}", err=True)
            continue
        label = report.tier or "pending"
        tiers[label] += 1
        checks = all_checks(report)
        all_quotes += len(checks)
        passed_quotes += sum(exact(check) for check in checks)
        reused += int(cached)
        typer.echo(f"{label} {path.name} {'(cached) ' if cached else ''}-> {output_path}")
    counts = " ".join(
        f"{tier}={tiers[tier]}" for tier in ("A", "B", "C", "D", "pending")
    )
    typer.echo(
        f"{counts} errors={failed} cached={reused} exact_quote_checks={passed_quotes}/{all_quotes}"
    )
    if failed:
        raise typer.Exit(1)


@app.command()
def demo(workspace: Workspace = Path("workspace") / "demo") -> None:
    """Run five synthetic papers locally with scripted model results."""
    try:
        workspace.mkdir(parents=True, exist_ok=True)
        card_path = workspace / "anchor.yaml"
        if not card_path.exists():
            with card_path.open("x", encoding="utf-8") as handle:
                handle.write(resource("anchor.yaml"))
        engine = Engine(load_yaml(card_path, Anchor), DemoRouter())
        paths = create_pdfs(workspace / "inbox")
    except (ValueError, OSError) as error:
        _fail(str(error))
    _run_paths(paths, engine, workspace, refresh=False)


@app.command()
def digest(
    anchor: AnchorFile,
    workspace: Workspace = Path("workspace"),
    since: Annotated[str | None, typer.Option(help="First UTC run date, inclusive (YYYY-MM-DD).")] = None,
    out: Annotated[Path | None, typer.Option(help="Write to a new Markdown file.")] = None,
) -> None:
    """Summarize recent reports and page-checked A/B actions."""
    try:
        start = date.fromisoformat(since) if since else None
        text = digest_markdown(workspace, load_yaml(anchor, Anchor), start)
        if out:
            with out.open("x", encoding="utf-8") as handle:
                handle.write(text)
            typer.echo(str(out))
        else:
            typer.echo(text, nl=False)
    except (ValueError, OSError) as error:
        _fail(str(error))



@app.command()
def web(
    host: Annotated[str, typer.Option(help="Local web host. Only loopback addresses are allowed.")]="127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535, help="Local web port.")]=8765,
    research_root: Annotated[Path | None, typer.Option(help="Optional local research directory exposed to this local web app.")]=None,
) -> None:
    """Start the local RTPR research-analysis workbench."""
    if host != "localhost":
        try:
            if not ipaddress.ip_address(host).is_loopback:
                _fail("For safety, the RTPR web workbench only binds to localhost/loopback.")
        except ValueError:
            _fail("Host must be localhost or a loopback IP address.")
    if research_root is not None:
        root = research_root.expanduser().resolve()
        if not root.is_dir():
            _fail(f"Research root is not an accessible directory: {root}")
        os.environ["RTPR_RESEARCH_ROOT"] = str(root)
    try:
        import uvicorn
    except ImportError:
        _fail('Install the web extra first: pip install ".[web]"')
    from .webapp.main import app as web_app

    typer.echo(f"RTPR workbench: http://{host}:{port}")
    typer.echo("Only this local machine can access the web server.")
    uvicorn.run(web_app, host=host, port=port, reload=False)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
