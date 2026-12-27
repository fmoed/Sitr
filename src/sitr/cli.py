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
    force: Annotated[bool, typer.Option("--force", help="Deprecated and ignored: the Fail-Closed Security Gate cannot be bypassed (unresolved REVIEW / leak warnings always reject). Kept for script compatibility.")] = False,
) -> None:
    """Ingest and redact a document into clean Markdown."""
    if force:
        console.print(
            "[yellow]Warning:[/yellow] `--force` is deprecated and ignored — "
            "the Fail-Closed Security Gate cannot be bypassed."
        )
    settings = _build_settings(ocr=ocr, detectors=detectors, decision=decision, review_log_mode=review_log_mode)
    pipeline = SitrPipeline(settings)

    console.print(f"[cyan]Ingesting[/cyan] {file} ...")
    try:
        doc = pipeline.ingest_file(file)
    except (ValueError, RuntimeError) as exc:
        # Empty input / scanned PDF with a text-layer backend / OCR failure:
        # fail closed with a clean message and write NO output files.
        console.print(f"[bold red]Ingestion blocked:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    console.print(f"Found [bold]{len(doc.spans)}[/bold] candidate spans.")

    if doc.ocr_warnings:
        for warning in doc.ocr_warnings:
            console.print(f"[bold yellow]OCR Warning:[/bold yellow] {warning}")

    try:
        output = pipeline.export_redacted(doc, force=force)
    except SecurityGateError as exc:
        # No output/mapping files are written on gate rejection.
        console.print(f"[bold red]Security Gate blocked export:[/bold red] {exc}\n"
                      "Resolve REVIEW spans / leak warnings in the Web UI (`sitr serve`) "
                      "and export again; for scanned/unreadable pages re-run with "
                      "`--ocr docling` or `--ocr ollama_vlm`. `--force` cannot override the gate.")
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


@cli.command("eval")
def evaluate(
    dataset: Annotated[Path, typer.Option("--dataset", "-d", help="Synthetic contracts JSON file (default), golden-set directory (JSON cases), or OCR pairs dir with --suite ocr.")] = Path("eval/synthetic_contracts.json"),
    suite: Annotated[str, typer.Option("--suite", help="detection | ocr")] = "detection",
    detectors: Annotated[str | None, typer.Option("--detectors", help="Comma-separated detectors override.")] = None,
    ocr_dir: Annotated[Path | None, typer.Option("--ocr-dir", help="OCR pairs dir: <name>.input.* + <name>.ref.md (implies --suite ocr).")] = None,
    out: Annotated[Path | None, typer.Option("--out", "-o", "--json-out", help="Write JSON report here.")] = None,
    baseline: Annotated[Path | None, typer.Option("--baseline", help="Baseline JSON report to diff against (golden detection only).")] = None,
    min_high_risk_recall: Annotated[float | None, typer.Option("--min-high-risk-recall", help="Exit 1 if high-risk recall is below this (synthetic: any-overlap high-risk recall; golden: exact HIGH-sensitivity recall).")] = None,
    fail_under_high_recall: Annotated[float | None, typer.Option("--fail-under-high-recall", help="Alias of --min-high-risk-recall.")] = None,
    fail_under_f1: Annotated[float | None, typer.Option("--fail-under-f1", help="Exit 1 if exact F1 is below this.")] = None,
    fail_under_recall: Annotated[float | None, typer.Option("--fail-under-recall", help="Exit 1 if exact overall recall is below this.")] = None,
) -> None:
    """Score detectors/OCR: synthetic contracts, frozen golden set, or OCR pairs.

    Dataset dispatch: a JSON file runs the synthetic-contract harness; a
    directory runs the frozen golden set. All gate failures are reported
    together and exit with code 1 (report JSON is still written first).
    """
    if ocr_dir is None and not dataset.exists():
        console.print(f"[bold red]Dataset not found:[/bold red] {dataset}")
        raise typer.Exit(code=1)
    if ocr_dir is not None and not ocr_dir.exists():
        console.print(f"[bold red]OCR pairs dir not found:[/bold red] {ocr_dir}")
        raise typer.Exit(code=1)

    settings = _build_settings(detectors=detectors, review_log_mode="off")
    high_gate_candidates = [v for v in (min_high_risk_recall, fail_under_high_recall) if v is not None]
    high_gate = max(high_gate_candidates) if high_gate_candidates else None

    if ocr_dir is not None or suite == "ocr":
        from sitr.evaluation import discover_ocr_pairs, run_ocr_eval, write_report
        from sitr.ocr import build_ocr_backend

        pairs = discover_ocr_pairs(ocr_dir or dataset)
        report = run_ocr_eval(pairs, build_ocr_backend(settings))
        table = Table(title=f"OCR eval — CER {report['mean_cer']} | WER {report['mean_wer']} | empty_rate {report['empty_rate']}")
        table.add_column("Case", style="cyan")
        table.add_column("CER")
        table.add_column("WER")
        table.add_column("Empty")
        for case in report["cases"]:
            table.add_row(case["case_id"], str(case["cer"]), str(case["wer"]), str(case["empty"]))
        console.print(table)
        if out is not None:
            write_report(report, out)
            console.print(f"[bold green]Wrote eval report:[/bold green] {out}")
        return

    if dataset.is_dir():
        from sitr.detectors import build_detectors
        from sitr.evaluation import compare_reports, load_golden_cases, run_detection_eval, write_report

        cases = load_golden_cases(dataset)
        report = run_detection_eval(cases, build_detectors(settings))
        exact = report["exact"]
        table = Table(
            title=(
                f"Detection eval ({', '.join(report['detectors'])}) — "
                f"P {exact['precision']} | R {exact['recall']} | F1 {exact['f1']} | "
                f"gold {report['num_gold_entities']} | recall_by_sensitivity {report['recall_by_sensitivity_exact']}"
            )
        )
        table.add_column("Type", style="cyan")
        table.add_column("P")
        table.add_column("R")
        table.add_column("F1")
        table.add_column("TP/FP/FN")
        for name, m in report["per_type"].items():
            table.add_row(name, str(m["precision"]), str(m["recall"]), str(m["f1"]), f"{m['tp']}/{m['fp']}/{m['fn']}")
        console.print(table)
        if baseline is not None:
            base = json.loads(baseline.read_text(encoding="utf-8"))
            console.print("[bold]Delta vs baseline:[/bold]", json.dumps(compare_reports(base, report), ensure_ascii=False))
        gate_failures: list[str] = []
        if high_gate is not None:
            high = report["recall_by_sensitivity_exact"].get("high")
            if high is None or high < high_gate:
                gate_failures.append(f"HIGH-sensitivity recall {high} < required {high_gate}")
        if fail_under_f1 is not None and exact["f1"] < fail_under_f1:
            gate_failures.append(f"exact F1 {exact['f1']} < required {fail_under_f1}")
        if fail_under_recall is not None and exact["recall"] < fail_under_recall:
            gate_failures.append(f"exact recall {exact['recall']} < required {fail_under_recall}")
        if gate_failures:
            console.print("[bold red]Evaluation gate FAILED:[/bold red] " + "; ".join(gate_failures))
            if out is not None:
                write_report(report, out)
            raise typer.Exit(code=1)
        if out is not None:
            write_report(report, out)
            console.print(f"[bold green]Wrote eval report:[/bold green] {out}")
        return

    # Synthetic contracts JSON file (default dataset).
    from sitr.eval import evaluate_dataset

    if baseline is not None:
        console.print("[yellow]--baseline is only supported for golden-dir datasets; ignoring.[/yellow]")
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

    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        console.print(f"[green]Saved eval report JSON:[/green] {out}")

    gate_failures = []
    if high_gate is not None and report.high_risk_recall < high_gate:
        gate_failures.append(f"high-risk recall {report.high_risk_recall:.3f} < required {high_gate:.3f}")
    if fail_under_f1 is not None and report.exact_f1 < fail_under_f1:
        gate_failures.append(f"exact F1 {report.exact_f1:.3f} < required {fail_under_f1:.3f}")
    if fail_under_recall is not None and report.exact_recall < fail_under_recall:
        gate_failures.append(f"exact recall {report.exact_recall:.3f} < required {fail_under_recall:.3f}")
    if gate_failures:
        console.print(
            f"[bold red]Eval threshold failed:[/bold red] " + "; ".join(gate_failures)
        )
        raise typer.Exit(code=1)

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


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
