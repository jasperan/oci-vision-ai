"""The ``oci-vision`` command line."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, NoReturn, Optional, TypeVar

import typer
from PIL import Image as Pillow
from pydantic import BaseModel, ValidationError
from rich.markup import escape
from rich.padding import Padding

from oci_vision import __version__
from oci_vision.cli import formatters
from oci_vision.cli.formatters import console
from oci_vision.core.client import (
    DEFAULT_MAX_RESULTS,
    VisionClient,
    VisionError,
    load_oci_config,
    parse_document_type,
)
from oci_vision.core.exports import (
    build_json_report_payload,
    default_report_path,
    save_overlay_image,
    write_html_report,
    write_json_report,
)
from oci_vision.core.insights import compare_reports, summarize_batch
from oci_vision.core.models import (
    FEATURES,
    AnalysisReport,
    DetectionTruth,
    DocumentResult,
    TextDetectionResult,
)
from oci_vision.core.recording import record_fixture
from oci_vision.core.showcase import build_showcase_snapshot, write_showcase_bundle
from oci_vision.eval import (
    evaluate_detection_result,
    evaluate_document_result,
    line_accuracy,
    render_eval_report,
    text_similarity,
)
from oci_vision.gallery import get_gallery_path, load_manifest
from oci_vision.oracle import search_if_enabled, store_report_if_enabled
from oci_vision.viewer import load_truth
from oci_vision.workflows import (
    archive_search_workflow,
    inspection_workflow,
    receipt_workflow,
    shelf_audit_workflow,
)

app = typer.Typer(
    name="oci-vision",
    help="Run OCI Vision on images and see what it found, how sure it was, and where it was wrong. "
    "Add --demo to any command to replay bundled responses without an OCI account.",
    no_args_is_help=True,
    add_completion=False,
)


class Format(str, Enum):
    rich = "rich"
    json = "json"
    html = "html"


class DataFormat(str, Enum):
    rich = "rich"
    json = "json"


class Workflow(str, Enum):
    receipt = "receipt"
    shelf = "shelf"
    inspection = "inspection"
    archive_search = "archive-search"


def _document_type(name: str) -> str:
    try:
        return parse_document_type(name)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


Image = Annotated[
    str,
    typer.Argument(help="Local path, oci://bucket/object, or a gallery name with --demo", show_default=False),
]
Demo = Annotated[bool, typer.Option("--demo", help="Replay bundled responses; no OCI account needed")]
Features = Annotated[
    Optional[str],
    typer.Option("--features", help=f"Comma-separated: {', '.join(FEATURES)}", show_default="all"),
]
ModelId = Annotated[
    Optional[str],
    typer.Option("--model-id", help="Custom model OCID; needs one of classification or detection"),
]
MaxResults = Annotated[int, typer.Option("--max-results", min=1, help="Most labels or objects to ask for")]
Output = Annotated[Format, typer.Option("--output-format", "-f", help="Output format")]
DataOutput = Annotated[DataFormat, typer.Option("--output-format", "-f", help="Output format")]
OutFile = Annotated[
    Optional[Path], typer.Option("--output", "-o", help="Write JSON or HTML to this file", show_default=False)
]
Preview = Annotated[bool, typer.Option("--preview/--no-preview", help="Draw the image in the terminal")]

DocumentType = Annotated[
    str,
    typer.Option(
        "--document-type",
        callback=_document_type,
        help="Which keys to look for: invoice, receipt, passport, payslip…",
    ),
]

T = TypeVar("T")


def _version(show: bool) -> None:
    if show:
        print(f"oci-vision {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show the version and exit")
    ] = False,
) -> None:
    pass


# -- Helpers ---------------------------------------------------------------------------------------


def _fail(message: str) -> NoReturn:
    print_error = typer.style("Error:", fg=typer.colors.RED)
    typer.echo(f"{print_error} {message}", err=True)
    raise typer.Exit(code=1)


def _run(action: Callable[[], T]) -> T:
    """Run something that can fail for reasons the user can fix, and say what they are."""
    try:
        return action()
    except (VisionError, OSError, ValueError) as exc:
        _fail(str(exc))


def _check_target(path: Path) -> None:
    """Refuse a path that cannot be written. Runs before the analysis, which may cost money."""
    if path.is_dir():
        _fail(f"{path} is a folder. Give a file name.")
    existing = next(p for p in (path, *path.absolute().parents) if p.exists())
    if not os.access(existing, os.W_OK) or (existing != path and not existing.is_dir()):
        _fail(f"Cannot write to {path}.")


def _check_outputs(
    image: str, output_format: Format, output: Path | None, save_overlay: Path | None = None
) -> None:
    if output and output_format is Format.rich:
        _fail("--output needs --output-format json or html.")
    if output_format is Format.html:
        output = output or default_report_path(image, ".html")
    if output:
        _check_target(output)
    if save_overlay:
        _check_target(save_overlay)
        if Pillow.registered_extensions().get(save_overlay.suffix.lower()) not in Pillow.SAVE:
            _fail(f"Cannot save an image as {save_overlay.name}. Use a name ending in .png or .jpg.")
    if save_overlay or output_format is Format.html:
        if image.startswith("oci://"):
            _fail("Drawing needs a local copy of the image. Download it first, or use --output-format json.")
        if Path(image).suffix.lower() == ".pdf":
            _fail("PDF pages cannot be drawn. Use --output-format json.")


def _show_notices(*reports: AnalysisReport) -> None:
    for report in reports:
        for notice in report.notices:
            typer.echo(f"Note: {report.image_path}: {notice}", err=True)


def _print_json(data: Any) -> None:
    # Not through Rich: it wraps at the terminal width, which breaks strings when piped.
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _output_report(
    report: AnalysisReport, output_format: Format, demo: bool, output: Path | None, preview: bool
) -> None:
    if output_format is Format.json:
        if output:
            console.print(f"Wrote {escape(str(write_json_report(report, output)))}")
        else:
            _print_json(build_json_report_payload(report))
    elif output_format is Format.html:
        truth = load_truth(report.image_path) if demo and report.detection else None
        path = _run(lambda: write_html_report(report, output, demo=demo, truth=truth))
        console.print(f"Wrote {escape(str(path))}")
    else:
        formatters.format_report(report, demo=demo, preview=preview and console.is_terminal)
    _show_notices(report)


# -- Analysis --------------------------------------------------------------------------------------


@app.command(rich_help_panel="Analyse")
def analyze(
    image: Image,
    demo: Demo = False,
    features: Features = None,
    model_id: ModelId = None,
    document_type: DocumentType = "invoice",
    threshold: Annotated[
        float, typer.Option("--threshold", min=0, max=1, help="Hide detections below this confidence")
    ] = 0.0,
    max_results: MaxResults = DEFAULT_MAX_RESULTS,
    output_format: Output = Format.rich,
    output: OutFile = None,
    save_overlay: Annotated[
        Optional[Path], typer.Option("--save-overlay", help="Also save the image with results drawn on it")
    ] = None,
    preview: Preview = True,
) -> None:
    """Analyse an image with every feature, or the ones you pick."""
    _check_outputs(image, output_format, output, save_overlay)
    client = VisionClient(demo=demo)
    report = _run(
        lambda: client.analyze(
            image,
            features=features or "all",
            model_id=model_id,
            threshold=threshold,
            max_results=max_results,
            document_type=document_type,
        )
    )
    _output_report(report, output_format, demo, output, preview)
    run_id = _run(lambda: store_report_if_enabled(report))
    if run_id and output_format is Format.rich:
        console.print(f"[dim]Stored run {run_id} in Oracle.[/dim]")
    if save_overlay:
        path = _run(lambda: save_overlay_image(report, image, save_overlay))
        if output_format is not Format.json or output:
            console.print(f"Wrote {escape(str(path))}")


def _single(
    feature: str,
    image: str,
    demo: bool,
    output_format: Format,
    output: Path | None,
    preview: bool,
    model_id: str | None = None,
    max_results: int = DEFAULT_MAX_RESULTS,
    document_type: str = "invoice",
) -> None:
    _check_outputs(image, output_format, output)
    report = _run(
        lambda: VisionClient(demo=demo).analyze(
            image, [feature], model_id=model_id, max_results=max_results, document_type=document_type
        )
    )
    _output_report(report, output_format, demo, output, preview)


@app.command(rich_help_panel="Analyse")
def classify(
    image: Image,
    demo: Demo = False,
    model_id: ModelId = None,
    max_results: MaxResults = DEFAULT_MAX_RESULTS,
    output_format: Output = Format.rich,
    output: OutFile = None,
    preview: Preview = True,
) -> None:
    """Label the whole image."""
    _single("classification", image, demo, output_format, output, preview, model_id, max_results)


@app.command(rich_help_panel="Analyse")
def detect(
    image: Image,
    demo: Demo = False,
    model_id: ModelId = None,
    max_results: MaxResults = DEFAULT_MAX_RESULTS,
    output_format: Output = Format.rich,
    output: OutFile = None,
    preview: Preview = True,
) -> None:
    """Find objects and where they are."""
    _single("detection", image, demo, output_format, output, preview, model_id, max_results)


@app.command(rich_help_panel="Analyse")
def ocr(
    image: Image,
    demo: Demo = False,
    output_format: Output = Format.rich,
    output: OutFile = None,
    preview: Preview = True,
) -> None:
    """Read the text in an image."""
    _single("text", image, demo, output_format, output, preview)


@app.command(rich_help_panel="Analyse")
def faces(
    image: Image,
    demo: Demo = False,
    output_format: Output = Format.rich,
    output: OutFile = None,
    preview: Preview = True,
) -> None:
    """Find faces and their landmarks."""
    _single("faces", image, demo, output_format, output, preview)


@app.command(rich_help_panel="Analyse")
def document(
    image: Image,
    demo: Demo = False,
    output_format: Output = Format.rich,
    output: OutFile = None,
    preview: Preview = True,
    document_type: DocumentType = "invoice",
) -> None:
    """Read fields and tables from a document, and check its arithmetic."""
    _single("document", image, demo, output_format, output, preview, document_type=document_type)


@app.command(rich_help_panel="Analyse")
def compare(
    left: Image,
    right: Image,
    demo: Demo = False,
    features: Features = None,
    output_format: DataOutput = DataFormat.rich,
) -> None:
    """Show what differs between two images."""
    client = VisionClient(demo=demo)
    reports = [
        _run(lambda image=image: client.analyze(image, features=features or "all")) for image in (left, right)
    ]
    comparison = compare_reports(*reports)
    if output_format is DataFormat.json:
        _print_json(comparison)
    else:
        formatters.format_comparison(comparison, demo=demo)
    _show_notices(*reports)


@app.command(rich_help_panel="Analyse")
def batch(
    images: Annotated[
        list[str], typer.Argument(help="Image paths, oci:// objects or gallery names", show_default=False)
    ],
    demo: Demo = False,
    features: Features = None,
    max_results: MaxResults = DEFAULT_MAX_RESULTS,
    output_format: DataOutput = DataFormat.rich,
) -> None:
    """Analyse several images and total the results."""
    client = VisionClient(demo=demo)
    reports = [
        _run(lambda image=image: client.analyze(image, features=features or "all", max_results=max_results))
        for image in images
    ]
    summary = summarize_batch(reports)
    if output_format is DataFormat.json:
        _print_json(summary)
    else:
        formatters.format_batch(summary, demo=demo)
    _show_notices(*reports)


@app.command("workflow", rich_help_panel="Analyse")
def workflow_command(
    kind: Annotated[Workflow, typer.Argument(help="Which workflow to run", show_default=False)],
    image: Annotated[
        str, typer.Argument(help="Image, or a comma-separated list for archive-search", show_default=False)
    ],
    demo: Demo = False,
    query: Annotated[Optional[str], typer.Option("--query", help="What archive-search looks for")] = None,
    document_type: DocumentType = "invoice",
    output_format: DataOutput = DataFormat.rich,
) -> None:
    """Answer one question: does this receipt add up, what is on this shelf, which document says this."""
    client = VisionClient(demo=demo)
    images = [image]
    if kind is Workflow.archive_search:
        if not query:
            raise typer.BadParameter("--query is required for archive-search")
        images = [part.strip() for part in image.split(",") if part.strip()]
        summary = _run(
            lambda: archive_search_workflow(client, images, query=query, document_type=document_type)
        )
    elif kind is Workflow.receipt:
        summary = _run(lambda: receipt_workflow(client, image, document_type=document_type))
    else:
        run = {
            Workflow.shelf: shelf_audit_workflow,
            Workflow.inspection: inspection_workflow,
        }[kind]
        summary = _run(lambda: run(client, image))
    if output_format is DataFormat.json:
        _print_json(summary)
    else:
        formatters.format_workflow(kind.value, summary, images=images, demo=demo)


# -- Evaluation ------------------------------------------------------------------------------------

_EVAL_MODELS: dict[str, type[BaseModel]] = {
    "detection": DetectionTruth,
    "text": TextDetectionResult,
    "document": DocumentResult,
}


def _load_result(kind: str, path: Path) -> Any:
    """Read one result. A full report from ``analyze --output-format json`` works too."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "image_path" in data:
            if data.get(kind) is None:
                _fail(f"{path} is a report without {kind} results.")
            data = data[kind]
        return _EVAL_MODELS[kind].model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(map(str, first["loc"])) or "the top level"
        _fail(f"{path} is not a {kind} result: {first['msg']} at {where}")
    except (OSError, ValueError) as exc:  # ValueError covers bad JSON and bad UTF-8.
        _fail(f"Cannot read {path}: {exc}")


@app.command("eval", rich_help_panel="Measure")
def eval_results(
    kind: Annotated[str, typer.Argument(help="detection, text or document")] = "detection",
    prediction_json: Annotated[
        Optional[Path], typer.Argument(help="Results to score", show_default=False)
    ] = None,
    truth_json: Annotated[Optional[Path], typer.Argument(help="Ground truth", show_default=False)] = None,
    demo: Annotated[
        bool, typer.Option("--demo", help="Score the recorded waterhole response against its hand labels")
    ] = False,
    iou_threshold: Annotated[
        float, typer.Option("--iou-threshold", min=0, max=1, help="Overlap needed to count as found")
    ] = 0.5,
    output_format: Output = Format.rich,
    html_out: Annotated[
        Optional[Path], typer.Option("--html-out", help="Where to write the HTML report")
    ] = None,
) -> None:
    """Score results against ground truth: precision, recall, AP, and which labels were confused."""
    if kind not in _EVAL_MODELS:
        raise typer.BadParameter(f"Unknown kind: {kind}. Choose from {', '.join(_EVAL_MODELS)}.")
    if demo:
        if kind != "detection" or prediction_json:
            raise typer.BadParameter("--demo scores the bundled detection example and takes no files.")
        prediction: Any = VisionClient(demo=True).detect_objects("waterhole.jpg")
        truth: Any = load_truth("waterhole.jpg")
    elif prediction_json and truth_json:
        prediction, truth = _load_result(kind, prediction_json), _load_result(kind, truth_json)
    else:
        raise typer.BadParameter("Give a prediction file and a truth file, or use --demo.")

    if kind == "detection":
        metrics = _run(lambda: evaluate_detection_result(prediction, truth, iou_threshold=iou_threshold))
    elif kind == "text":
        metrics = {
            "text_similarity": text_similarity(prediction, truth),
            "line_accuracy": line_accuracy(prediction, truth),
        }
    else:
        metrics = evaluate_document_result(prediction, truth)

    if output_format is Format.json:
        _print_json(metrics)
    elif output_format is Format.html:
        path = html_out or Path(f"eval_{kind}.html")
        _check_target(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_eval_report(kind, metrics), encoding="utf-8")
        console.print(f"Wrote {escape(str(path))}")
    else:
        formatters.format_evaluation(kind, metrics)


# -- Interfaces ------------------------------------------------------------------------------------


@app.command(rich_help_panel="Look")
def web(
    host: Annotated[
        str, typer.Option("--host", help="Address to listen on; 0.0.0.0 for every network this machine is on")
    ] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Port to listen on")] = 8000,
    allow_host: Annotated[
        Optional[list[str]],
        typer.Option(
            "--allow-host",
            help="Host name people may use to open the studio, such as studio.example.com. Repeatable. "
            "localhost and IP addresses always work.",
        ),
    ] = None,
    demo: Demo = False,
) -> None:
    """Open the studio in a browser."""
    import uvicorn

    from oci_vision.web.app import create_app

    console.print(
        f"OCI Vision studio on [bold]http://{host}:{port}[/bold], {'demo' if demo else 'live'} mode. Ctrl+C stops it."
    )
    if host not in {"127.0.0.1", "localhost", "::1"} and not demo:
        console.print(
            "[yellow]Anyone who can reach this address can run billed OCI calls. There is no login.[/yellow]"
        )
    uvicorn.run(
        create_app(demo=demo, allowed_hosts=[host, *(allow_host or [])]),
        host=host,
        port=port,
        log_level="warning",
    )


@app.command(rich_help_panel="Look")
def cockpit(
    demo: Demo = False,
    image: Annotated[Optional[str], typer.Option("--image", help="Image to start with")] = None,
    features: Features = None,
    workflow: Annotated[
        Optional[Workflow], typer.Option("--workflow", help="Workflow to run at start")
    ] = None,
    query: Annotated[Optional[str], typer.Option("--query", help="What archive-search looks for")] = None,
    document_type: DocumentType = "invoice",
    screenshot: Annotated[
        Optional[Path], typer.Option("--screenshot", help="Write an SVG screenshot and exit")
    ] = None,
) -> None:
    """Open the terminal inspector."""
    from oci_vision.tui.app import CockpitConfig, VisionCockpitApp, capture_cockpit_screenshot

    if screenshot and screenshot.suffix.lower() != ".svg":
        raise typer.BadParameter("Screenshots are SVG files. Use a path ending in .svg.")
    if workflow is Workflow.archive_search and not query:
        raise typer.BadParameter("--query is required for archive-search")
    if screenshot:
        _check_target(screenshot)

    config = CockpitConfig(
        demo=demo,
        image=image,
        features=features,
        workflow=workflow.value if workflow else None,
        query=query,
        document_type=document_type,
    )
    if screenshot:
        console.print(f"Wrote {escape(str(_run(lambda: capture_cockpit_screenshot(config, screenshot))))}")
    else:
        _run(lambda: VisionCockpitApp(config)).run()


@app.command(rich_help_panel="Look")
def gallery() -> None:
    """List the images bundled for --demo."""
    console.print()
    for entry in load_manifest()["images"]:
        console.print(f"[bold]{entry['filename']}[/bold]  [dim]{', '.join(entry['features'])}[/dim]")
        console.print(Padding(escape(entry["description"]), (0, 0, 0, 2)))
        if photo := entry.get("credit"):
            credit = f"Photo: {photo['author']}, {photo['license']}, {photo['changes']}."
            console.print(f"  {escape(credit)}", style=f"dim link {photo['url']}")
    console.print("\n[dim]Try:[/dim] oci-vision analyze waterhole.jpg --demo\n")


@app.command(rich_help_panel="Look")
def showcase(
    demo: Demo = False,
    output_format: DataOutput = DataFormat.rich,
    output_dir: Annotated[
        Optional[Path], typer.Option("--output-dir", "-o", help="Write a static copy of the studio here")
    ] = None,
) -> None:
    """Analyse the whole gallery, and optionally publish it as a static site."""
    if output_dir:
        _check_target(output_dir / "index.html")
    snapshot, reports = _run(lambda: build_showcase_snapshot(VisionClient(demo=demo)))
    if output_format is DataFormat.json:
        _print_json(snapshot)
    else:
        formatters.format_showcase(snapshot)
    if output_dir:
        index = _run(lambda: write_showcase_bundle(snapshot, reports, output_dir))
        if output_format is DataFormat.rich:
            console.print(f"Wrote {escape(str(index))}")


# -- Setup -----------------------------------------------------------------------------------------


@app.command(rich_help_panel="Set up")
def config(
    demo: Demo = False,
    profile: Annotated[Optional[str], typer.Option("--profile", help="Profile in ~/.oci/config")] = None,
) -> None:
    """Check that OCI credentials are ready for live mode."""
    if demo:
        console.print("Demo mode needs no credentials. Try: oci-vision analyze waterhole.jpg --demo")
        return
    settings = _run(lambda: load_oci_config(profile))
    console.print(
        f"OCI configuration is valid.\n  Region   {settings['region']}\n  Tenancy  {settings['tenancy']}\n  User     {settings.get('user', 'n/a')}"
    )


@app.command("record-demo", rich_help_panel="Set up")
def record_demo(
    image: Annotated[Path, typer.Argument(help="Image to add to the gallery", show_default=False)],
    feature: Annotated[str, typer.Option("--feature", help=f"One of: {', '.join(FEATURES)}")],
    response_json: Annotated[
        Optional[Path],
        typer.Option("--response-json", help="Use this saved OCI response instead of calling OCI"),
    ] = None,
    image_id: Annotated[
        Optional[str], typer.Option("--image-id", help="Gallery id", show_default="file name")
    ] = None,
    description: Annotated[Optional[str], typer.Option("--description", help="Gallery description")] = None,
    gallery_root: Annotated[
        Optional[Path],
        typer.Option("--gallery-root", help="Write to this gallery instead of the bundled one"),
    ] = None,
    document_type: DocumentType = "invoice",
) -> None:
    """Record a real OCI response so --demo can replay it."""
    if feature not in FEATURES:
        raise typer.BadParameter(f"Unknown feature: {feature}. Choose from {', '.join(FEATURES)}.")
    if not image.is_file():
        _fail(f"Image file not found: {image}")
    if image_id and Path(image_id).name != image_id:
        raise typer.BadParameter("--image-id becomes part of a file name, so it cannot contain a folder.")
    if response_json:
        payload = _run(lambda: json.loads(response_json.read_text(encoding="utf-8")))
    else:
        _check_target((gallery_root or get_gallery_path()) / "manifest.json")
        payload = _run(lambda: VisionClient().raw(str(image), [feature], document_type=document_type))[
            feature
        ]
    try:
        entry = record_fixture(
            image_path=image,
            feature=feature,
            response_payload=payload,
            gallery_root=gallery_root,
            image_id=image_id,
            description=description,
        )
    except (AttributeError, KeyError, TypeError, ValidationError) as exc:
        _fail(f"That is not an OCI {feature} response: {exc}")
    except OSError as exc:
        _fail(str(exc))
    console.print(f"Recorded {feature} for {escape(entry['id'])}.")


@app.command("search-runs", rich_help_panel="Set up")
def search_runs_command(
    query: Annotated[str, typer.Argument(help="Words to look for", show_default=False)],
    limit: Annotated[int, typer.Option("--limit", min=1, max=100, help="Most results to return")] = 5,
) -> None:
    """Search runs stored in Oracle Database, as JSON. Empty unless storage is enabled."""
    results = _run(lambda: search_if_enabled(query, limit=limit))
    _print_json(results)
    if not results:
        print(
            "No stored runs. Set OCI_VISION_ENABLE_ORACLE=1 and the OCI_VISION_ORACLE_* variables to store them.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    app()
