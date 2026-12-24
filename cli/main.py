"""justforuser command line interface (`jfu`)."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from engine import analyze
from engine.analyzer import Analysis

console = Console()
SEV_STYLE = {"high": "bold red", "medium": "yellow", "low": "dim"}
LAYER_STYLE = {"frontend": "cyan", "backend": "magenta", "database": "green", "config": "yellow"}


def _load(path: str, *, apply_baseline: bool = True) -> Analysis:
    t = time.perf_counter()
    with console.status(f"Analyzing [bold]{path}[/]..."):
        a = analyze(path, apply_baseline=apply_baseline)
    cov = a.coverage
    extra = f" · {cov['syntax_error_files']} syntax errors" if cov.get("syntax_error_files") else ""
    sup = f" · {cov['suppressed_clones']} suppressed clones" if cov.get("suppressed_clones") else ""
    console.print(
        f"[dim]Analyzed {cov['parsed_files']}/{cov['discovered_files']} files in {time.perf_counter() - t:.2f}s"
        f" ({cov['resolved_calls']} internal calls linked{extra}{sup})[/]"
    )
    return a


def _layer(layer: str | None) -> str:
    style = LAYER_STYLE.get(layer or "", "white")
    return f"[{style}]{layer or '-'}[/]"


def _short(node_id: str, a: Analysis) -> str:
    n = a.graph.nodes.get(node_id)
    if not n:
        return node_id
    loc = f"{n.file}:{n.line}" if n.file and n.line else (n.file or "")
    return f"{n.label} [dim]{loc}[/]" if loc and loc != n.label else n.label


@click.group(help="justforuser - cross-stack blast radius & structural clone analyzer.")
@click.version_option("0.4.0", prog_name="justforuser")
def cli() -> None:
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass


@cli.command(help="Scan a project and print a summary (warnings, clones, hotspots).")
@click.argument("path", type=click.Path(exists=True, file_okay=False), default=".")
@click.option("--json", "json_out", type=click.Path(dir_okay=False), help="Write full analysis JSON to a file.")
@click.option("--fail-on", type=click.Choice(["high", "medium", "low", "never"]), default="never",
              help="Exit with code 1 if a warning of this severity (or worse) exists. Useful in CI.")
def scan(path: str, json_out: str | None, fail_on: str) -> None:
    a = _load(path)
    s = a.stats()
    nodes = s["nodes"]
    summary = (
        f"[bold]{nodes.get('file', 0)}[/] files  ·  [bold]{nodes.get('func', 0)}[/] functions  ·  "
        f"[bold]{nodes.get('route', 0)}[/] routes  ·  [bold]{nodes.get('env', 0)}[/] env keys  ·  "
        f"[bold]{nodes.get('table', 0)}[/] tables  ·  [bold]{s['edges']}[/] links"
    )
    console.print(Panel(summary, title="justforuser", border_style="blue"))

    if a.graph.warnings:
        t = Table(title="Warnings", show_lines=False, expand=True)
        t.add_column("Severity", width=8)
        t.add_column("Kind", width=18)
        t.add_column("Message")
        order = {"high": 0, "medium": 1, "low": 2}
        for w in sorted(a.graph.warnings, key=lambda w: order[w.severity]):
            t.add_row(f"[{SEV_STYLE[w.severity]}]{w.severity}[/]", w.kind, w.message)
        console.print(t)

    _print_clones(a)

    hs = a.hotspots(10)
    if hs:
        t = Table(title="Hotspots (most things depend on these)", expand=True)
        t.add_column("Dependents", justify="right", width=10)
        t.add_column("Layer", width=10)
        t.add_column("Kind", width=8)
        t.add_column("Node")
        for h in hs:
            t.add_row(str(h["dependents"]), _layer(h["layer"]), h["kind"], _short(h["id"], a))
        console.print(t)

    if json_out:
        Path(json_out).write_text(json.dumps(a.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        console.print(f"[green]JSON written to {json_out}[/]")

    if fail_on != "never":
        levels = ["high", "medium", "low"]
        bad = set(levels[: levels.index(fail_on) + 1])
        if any(w.severity in bad for w in a.graph.warnings):
            sys.exit(1)


def _print_clones(a: Analysis) -> None:
    if not a.graph.clones:
        console.print("[green]No structural clones found.[/]")
        return
    t = Table(title="Structural twins (same logic, different names)", expand=True)
    t.add_column("Similarity", justify="right", width=10)
    t.add_column("Kind", width=15)
    t.add_column("Function A")
    t.add_column("Function B")
    for c in a.graph.clones:
        style = "bold red" if c.kind == "cross-language" else "yellow"
        t.add_row(f"{c.similarity * 100:.0f}%", f"[{style}]{c.kind}[/]", _short(c.a, a), _short(c.b, a))
    console.print(t)


@cli.command(help="List structural clones (exact, near and cross-language twins).")
@click.argument("path", type=click.Path(exists=True, file_okay=False), default=".")
@click.option("--write-baseline", is_flag=True, help="Record current clones to .jfu-baseline.json.")
@click.option("--no-baseline", is_flag=True, help="Ignore .jfu-baseline.json when listing clones.")
def clones(path: str, write_baseline: bool, no_baseline: bool) -> None:
    from engine.baseline import BASELINE_FILENAME, write_baseline as save_baseline
    root = Path(path).resolve()
    a = _load(path, apply_baseline=not (no_baseline or write_baseline))
    if write_baseline:
        out_p = save_baseline(a.graph, root / BASELINE_FILENAME)
        console.print(f"[green]Baseline written to {out_p} ({len(a.graph.clones)} clone pairs recorded)[/]")
        return
    _print_clones(a)


@cli.command(help="Show what breaks if TARGET changes. TARGET: function name, file path, 'GET /api/x', env key, table, table.column.")
@click.argument("path", type=click.Path(exists=True, file_okay=False))
@click.argument("target")
@click.option("--json", "as_json", is_flag=True, help="Print raw JSON.")
def impact(path: str, target: str, as_json: bool) -> None:
    a = _load(path)
    matches = a.find(target)
    if not matches:
        console.print(f"[red]Nothing matches '{target}'.[/]")
        sys.exit(2)
    if len(matches) > 1:
        exact = [m for m in matches if m.label == target]
        if len(exact) == 1:
            matches = exact
        else:
            console.print(f"[yellow]'{target}' is ambiguous. Use one of these ids:[/]")
            for m in matches:
                console.print(f"  {m.id}")
            sys.exit(2)
    r = a.impact(matches[0].id)
    if as_json:
        click.echo(json.dumps(r, indent=2, ensure_ascii=False))
        return

    tgt = r["target"]
    risk_style = {"high": "bold red", "medium": "yellow", "low": "green"}[r["risk"]]
    layers = "  ".join(f"{_layer(k)}: {v}" for k, v in r["by_layer"].items()) or "none"
    console.print(Panel(
        f"[bold]{tgt['label']}[/]  [dim]({tgt['kind']}, {tgt.get('file') or ''})[/]\n"
        f"Risk: [{risk_style}]{r['risk'].upper()}[/]   Affected: [bold]{len(r['affected'])}[/]   "
        f"Forgotten twins: [bold]{len(r['twins'])}[/]\nBy layer: {layers}",
        title="Blast radius", border_style=risk_style.split()[-1],
    ))
    if r["affected"]:
        t = Table(expand=True)
        t.add_column("Hop", justify="right", width=4)
        t.add_column("Layer", width=10)
        t.add_column("Node")
        t.add_column("Why", style="dim")
        t.add_column("Conf.", width=7)
        for x in r["affected"]:
            why = x["path"][0]["kind"] if x["path"] else ""
            t.add_row(str(x["depth"]), _layer(x["layer"]), _short(x["id"], a), why, x["confidence"])
        console.print(t)
    if r["twins"]:
        console.print("\n[bold red]Don't forget these twins[/] - same logic lives elsewhere and won't get your fix:")
        for tw in r["twins"]:
            console.print(f"  [red]•[/] {tw['similarity'] * 100:.0f}% {tw['kind']}: {_short(tw['twin'], a)}"
                          f"  [dim](+{tw['twin_dependents']} dependents)[/]")


@cli.command(help="Generate a single self-contained interactive HTML report.")
@click.argument("path", type=click.Path(exists=True, file_okay=False), default=".")
@click.option("-o", "--out", default="justforuser-report.html", show_default=True)
def report(path: str, out: str) -> None:
    from .report import build_report
    a = _load(path)
    try:
        p = build_report(a, Path(out))
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/]")
        sys.exit(1)
    console.print(f"[green]Report written to {p.resolve()}[/]")


@cli.command(help="Start the local web dashboard.")
@click.argument("path", type=click.Path(exists=True, file_okay=False), default=".")
@click.option("--port", default=8765, show_default=True)
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--no-auth", is_flag=True, help="Disable login requirement for quick local preview.")
def serve(path: str, port: int, host: str, no_auth: bool) -> None:
    import uvicorn
    from server.app import create_app
    app = create_app(path, require_auth=not no_auth)
    console.print(f"[bold green]justforuser dashboard:[/] http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="warning")


@cli.command(help="Analyze git diff blast radius and detect unupdated structural AST twins.")
@click.argument("path", type=click.Path(exists=True, file_okay=False), default=".")
@click.option("--base", default="HEAD~1", show_default=True, help="Git ref to diff against.")
@click.option("--json", "as_json", is_flag=True, help="Print raw JSON.")
@click.option("--markdown", "md_out", type=click.Path(dir_okay=False), default=None, help="Write PR comment Markdown to file (or '-' for stdout).")
@click.option("--no-baseline", is_flag=True, help="Ignore .jfu-baseline.json.")
@click.option("--fail-on-twins", is_flag=True, help="Exit with code 1 if a modified function has an unupdated twin.")
def diff(path: str, base: str, as_json: bool, md_out: str | None, no_baseline: bool, fail_on_twins: bool) -> None:
    from engine.diff_shield import analyze_diff, format_diff_markdown, run_git_diff
    a = _load(path, apply_baseline=not no_baseline)
    try:
        raw_diff = run_git_diff(Path(path).resolve(), base=base)
    except ValueError as e:
        console.print(f"[red]{e}[/]")
        sys.exit(2)
    res = analyze_diff(a, raw_diff)
    if md_out:
        md_text = format_diff_markdown(res, base=base)
        if md_out == "-":
            click.echo(md_text)
        else:
            Path(md_out).write_text(md_text, encoding="utf-8")
            console.print(f"[green]Markdown report written to {md_out}[/]")
    if as_json:
        click.echo(json.dumps(res, indent=2, ensure_ascii=False))
    elif md_out != "-":
        risk_style = {"high": "bold red", "medium": "yellow", "low": "green"}[res["risk"]]
        console.print(
            Panel(
                f"Changed files: [bold]{len(res['changed_files'])}[/]  ·  Touched symbols: [bold]{len(res['touched_nodes'])}[/]\n"
                f"Downstream affected: [bold]{len(res['affected'])}[/]  ·  Unupdated twins: [bold]{len(res['unupdated_twins'])}[/]  ·  "
                f"Risk: [{risk_style}]{res['risk'].upper()}[/]",
                title=f"Diff Shield ({base})",
                border_style=risk_style.split()[-1],
            )
        )
        for tw in res["unupdated_twins"]:
            console.print(
                f"  [bold red]![/] Modified [bold]{tw['modified_label']}[/] ({tw['modified_file']}) "
                f"but twin [bold]{tw['twin_label']}[/] ({tw['twin_file']}:{tw['twin_line']}, "
                f"{tw['similarity']*100:.0f}% {tw['kind']}) was NOT updated!"
            )
    if fail_on_twins and res["unupdated_twins"]:
        sys.exit(1)


@cli.command(help="Run Model Context Protocol (MCP) stdio server for VS Code / AI assistants.")
@click.argument("path", type=click.Path(exists=True, file_okay=False), default=".")
@click.option("--token", default=None, help="Personal Access Token (jfu_pat_...) for audit logging.")
def mcp(path: str, token: str | None) -> None:
    from engine.mcp_server import run_mcp_stdio
    run_mcp_stdio(Path(path), token=token)


if __name__ == "__main__":
    cli()
