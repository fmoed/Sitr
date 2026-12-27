"""Typer CLI entry point for Sitr (سِتر)."""

from __future__ import annotations

import importlib.util
import json
import logging
from pathlib import Path
from typing import Annotated

import httpx
import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from sitr.api import create_app
from sitr.config import SitrSettings, get_settings
from sitr.pipeline import SecurityGateError, SitrPipeline

cli = typer.Typer(
    name="sitr",
    help="Sitr (سِتر) — Local-first Arabic/bilingual document redaction shield.",
    no_args_is_help=True,
)
console = Console()


def _build_settings(
    ocr: str | None = None,
    detectors: str | None = None,
    decision: str | None = None,
    review_log_mode: str | None = None,
) -> SitrSettings:
    base = get_settings()
    updates: dict = {}
    if ocr is not None:
        updates["ocr_backend"] = ocr
    if detectors is not None:
        updates["detector_backends"] = [d.strip() for d in detectors.split(",") if d.strip()]
    if decision is not None:
        updates["decision_backend"] = decision
    if review_log_mode is not None:
        updates["review_log_mode"] = review_log_mode
        if review_log_mode == "off":
            updates["review_log_enabled"] = False
    return base.model_copy(update=updates) if updates else base


@cli.command()
def serve(
    host: Annotated[str, typer.Option("--host", help="Bind host address.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Bind port.")] = 8000,
    ocr: Annotated[str | None, typer.Option("--ocr", help="OCR backend (docling, ollama_vlm, pypdfium, passthrough).")] = None,
    detectors: Annotated[str | None, typer.Option("--detectors", help="Comma-separated detector backends.")] = None,
    decision: Annotated[str | None, typer.Option("--decision", help="Decision backend (heuristic, laya).")] = None,
    review_log_mode: Annotated[str | None, typer.Option("--review-log-mode", help="Review log mode (full, overrides_only, anonymized, off).")] = None,
) -> None:
    """Start the local Sitr Web UI and REST API."""
    logging.basicConfig(
        level=logging.INFO,
        format="[%(levelname)s] %(name)s: %(message)s",
    )
    settings = _build_settings(ocr=ocr, detectors=detectors, decision=decision, review_log_mode=review_log_mode)
    application = create_app(settings)
    console.print(
        f"[bold green]Sitr (سِتر)[/bold green] running at [link=http://{host}:{port}]http://{host}:{port}[/link]\n"
        f"  OCR: [cyan]{settings.ocr_backend}[/cyan] | "
        f"Detectors: [cyan]{', '.join(settings.detector_backends)}[/cyan] | "
        f"Decision: [cyan]{settings.decision_backend}[/cyan] | "
        f"Review Log: [yellow]{settings.review_log_mode if settings.review_log_enabled else 'off'}[/yellow]"
    )
    uvicorn.run(application, host=host, port=port)


@cli.command()
def redact(
    file: Annotated[Path, typer.Argument(exists=True, readable=True, help="Input file (.md, .txt, .pdf, .png, .jpg).")],
    out: Annotated[Path, typer.Option("--out", "-o", help="Output path for redacted Markdown.")],
    mapping_out: Annotated[Path | None, typer.Option("--mapping-out", help="Optional local path to save token mapping JSON.")] = None,
    ocr: Annotated[str | None, typer.Option("--ocr", help="OCR backend override.")] = None,
    detectors: Annotated[str | None, typer.Option("--detectors", help="Comma-separated detector backends override.")] = None,
    decision: Annotated[str | None, typer.Option("--decision", help="Decision backend override.")] = None,
    review_log_mode: Annotated[str | None, typer.Option("--review-log-mode", help="Review log mode override.")] = None,
    force: Annotated[bool, typer.Option("--force", help="Bypass Fail-Closed Security Gate (use with caution).")] = False,
) -> None:
    """Ingest and redact a document into clean Markdown."""
    settings = _build_settings(ocr=ocr, detectors=detectors, decision=decision, review_log_mode=review_log_mode)
    pipeline = SitrPipeline(settings)

    console.print(f"[cyan]Ingesting[/cyan] {file} ...")
    doc = pipeline.ingest_file(file)
    console.print(f"Found [bold]{len(doc.spans)}[/bold] candidate spans.")

    if doc.ocr_warnings:
        for warning in doc.ocr_warnings:
            console.print(f"[bold yellow]OCR Warning:[/bold yellow] {warning}")

    try:
        output = pipeline.export_redacted(doc, force=force)
    except SecurityGateError as exc:
        console.print(
            f"[bold red]Security Gate blocked export:[/bold red] {exc}\n"
            "Review unresolved spans in the Web UI (`sitr serve`), switch OCR backend (`--ocr docling` / `--ocr ollama_vlm`), or pass `--force` to override."
        )
        raise typer.Exit(code=2) from exc

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(output.redacted_markdown, encoding="utf-8")
    console.print(f"[bold green]Saved redacted Markdown:[/bold green] {out}")

    if mapping_out is not None:
        mapping_out.parent.mkdir(parents=True, exist_ok=True)
        mapping_out.write_text(
            json.dumps(output.mapping, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        console.print(f"[yellow]Saved local mapping (KEEP PRIVATE):[/yellow] {mapping_out}")

    if output.leak_warnings:
        console.print("[bold red]Leak check warnings:[/bold red]")
        for warning in output.leak_warnings:
            console.print(f"  - {warning}")
    else:
        console.print("[green]Redacted-span check: 0 residual matches for redacted values (does not guarantee zero undetected PII — manual review required).[/green]")


@cli.command("check-env")
def check_env() -> None:
    """Inspect active Sitr configuration, optional ML packages, and Ollama availability."""
    settings = get_settings()

    cfg_table = Table(title="Sitr (سِتر) Active Configuration")
    cfg_table.add_column("Setting", style="cyan")
    cfg_table.add_column("Value", style="white")
    cfg_table.add_row("OCR Backend", f"{settings.ocr_backend} (model: {settings.ocr_model})")
    cfg_table.add_row("Detector Backends", ", ".join(settings.detector_backends))
    cfg_table.add_row("Privacy Filter Model", settings.privacy_filter_model)
    cfg_table.add_row("Decision Backend", f"{settings.decision_backend} (model: {settings.laya_model})")
    cfg_table.add_row("Thresholds", f"keep < {settings.keep_threshold} | redact >= {settings.redact_threshold}")
    cfg_table.add_row("Ollama URL / Model", f"{settings.ollama_base_url} / {settings.ollama_model}")
    cfg_table.add_row(
        "Review Log",
        f"enabled={settings.review_log_enabled}, mode={settings.review_log_mode}, "
        f"format={settings.review_log_format}, path={settings.review_log_path}",
    )
    console.print(cfg_table)

    pkg_table = Table(title="Optional Packages & Services")
    pkg_table.add_column("Component", style="cyan")
    pkg_table.add_column("Status", style="white")
    pkg_table.add_column("Notes", style="dim")

    checks = [
        ("docling", "Docling OCR / Layout (MIT)"),
        ("transformers", "OpenAI Privacy Filter (Apache-2.0)"),
        ("torch", "PyTorch runtime"),
        ("laya", "Laya Decision Engine (Apache-2.0)"),
        ("presidio_analyzer", "Microsoft Presidio (MIT)"),
    ]
    for mod, note in checks:
        available = importlib.util.find_spec(mod) is not None
        status = "[green]installed[/green]" if available else "[yellow]not installed[/yellow]"
        pkg_table.add_row(mod, status, note)

    ollama_status = "[yellow]unreachable[/yellow]"
    ollama_note = settings.ollama_base_url
    try:
        resp = httpx.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=1.5)
        if resp.status_code == 200:
            models = [m.get("name", "") for m in resp.json().get("models", [])]
            ollama_status = "[green]online[/green]"
            ollama_note = f"{len(models)} model(s)" + (f": {', '.join(models[:4])}" if models else "")
    except Exception:
        pass
    pkg_table.add_row("ollama", ollama_status, ollama_note)

    console.print(pkg_table)


@cli.command("export-corrections")
def export_corrections(
    out: Annotated[Path, typer.Option("--out", "-o", help="Output JSONL path for fine-tuning corrections.")],
) -> None:
    """Export logged human review corrections as JSONL."""
    settings = get_settings()
    pipeline = SitrPipeline(settings)
    jsonl_text = pipeline.review_logger.export_finetuning_jsonl(out)
    line_count = len([line for line in jsonl_text.splitlines() if line.strip()])
    console.print(f"[bold green]Exported {line_count} event(s)[/bold green] to {out}")


@cli.command("eval")
def eval_cmd(
    dataset: Annotated[
        Path,
        typer.Option("--dataset", "-d", help="Path to annotated synthetic contracts JSON dataset."),
    ] = Path("eval/synthetic_contracts.json"),
    detectors: Annotated[
        str | None,
        typer.Option("--detectors", help="Comma-separated detector backends override."),
    ] = None,
    json_out: Annotated[
        Path | None,
        typer.Option("--json-out", help="Optional path to write full JSON evaluation report."),
    ] = None,
    min_high_risk_recall: Annotated[
        float | None,
        typer.Option("--min-high-risk-recall", help="Fail with exit code 1 if high-risk recall is below this threshold (0.0-1.0)."),
    ] = None,
) -> None:
    """Evaluate Sitr detection recall/precision on synthetic annotated contracts."""
    from sitr.eval import evaluate_dataset

    if not dataset.exists():
        console.print(f"[bold red]Dataset not found:[/bold red] {dataset}")
        raise typer.Exit(code=1)

    settings = _build_settings(detectors=detectors, review_log_mode="off")
    report = evaluate_dataset(dataset, settings=settings)

    table = Table(
        title=(
            f"Sitr Eval — {report.contract_count} synthetic contracts "
            f"(detectors: {', '.join(settings.detector_backends)})"
        )
    )
    table.add_column("Entity Type", style="cyan")
    table.add_column("Support", justify="right")
    table.add_column("Exact P", justify="right")
    table.add_column("Exact R", justify="right")
    table.add_column("Exact F1", justify="right")
    table.add_column("Overlap R", justify="right")
    table.add_column("Missed", justify="right")

    for row in report.per_entity:
        missed_style = "red" if row.missed_any_overlap > 0 else "green"
        table.add_row(
            row.entity_type,
            str(row.support),
            f"{row.exact_precision:.3f}",
            f"{row.exact_recall:.3f}",
            f"{row.exact_f1:.3f}",
            f"{row.overlap_recall:.3f}",
            f"[{missed_style}]{row.missed_any_overlap}[/{missed_style}]",
        )
    console.print(table)

    console.print(
        f"[bold]Overall Exact:[/bold] P={report.exact_precision:.3f} | "
        f"R={report.exact_recall:.3f} | F1={report.exact_f1:.3f} | "
        f"Overlap R={report.overlap_recall:.3f}\n"
        f"[bold]High-Risk Recall:[/bold] {report.high_risk_detected}/{report.high_risk_support} "
        f"({report.high_risk_recall:.3f}) | Leak Rate: {report.high_risk_leak_rate:.3f}"
    )

    if report.missed_high_risk:
        console.print("[yellow]Missed high-risk entities:[/yellow]")
        for item in report.missed_high_risk:
            console.print(f"  - [{item['contract_id']}] {item['entity_type']}: {item['text']}")

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        console.print(f"[green]Saved eval report JSON:[/green] {json_out}")

    if min_high_risk_recall is not None and report.high_risk_recall < min_high_risk_recall:
        console.print(
            f"[bold red]Eval threshold failed:[/bold red] "
            f"high_risk_recall {report.high_risk_recall:.3f} < {min_high_risk_recall:.3f}"
        )
        raise typer.Exit(code=1)


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
