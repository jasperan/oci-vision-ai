"""Terminal output. Colours on results match the overlay; everything else stays plain."""

from __future__ import annotations

from typing import Any

from rich.console import Console, Group, RenderableType
from rich.markup import escape
from rich.padding import Padding
from rich.segment import SegmentLines
from rich.table import Table
from rich.text import Text

from oci_vision.core.exports import resolve_source_image_path
from oci_vision.core.insights import review_flags
from oci_vision.core.marks import class_colors, percent
from oci_vision.core.models import AnalysisReport
from oci_vision.core.terminal_image import draw_preview
from oci_vision.gallery import find_entry
from oci_vision.workflows.receipts import parse_amount, reconcile

console = Console()


def _grid(*justify: str, header: list[str] | None = None) -> Table:
    table = Table(
        box=None, show_header=header is not None, header_style="dim", padding=(0, 2, 0, 0), pad_edge=False
    )
    for index, side in enumerate(justify):
        table.add_column(header[index] if header else "", justify=side, no_wrap=side == "right")
    return table


def _section(title: str, note: str, body: RenderableType) -> RenderableType:
    heading = Text.assemble((title, "bold"), ("  " + note if note else "", "dim"))
    return Group(heading, Padding(body, (0, 0, 1, 2), expand=False))


def _swatch(color: str) -> Text:
    return Text("■", style=color)


def _provenance(image: str) -> str:
    """Say where a replayed result came from. Every screen that shows demo data must."""
    entry = find_entry(image)
    return f"recorded from {entry['provenance']['source']}" if entry else "recorded"


def _header(image: str, note: str) -> Text:
    return Text.assemble((image, "bold"), ("  " + note, "dim"))


def _classification(report: AnalysisReport) -> RenderableType:
    labels = report.classification.labels
    table = _grid("left", "right")
    for label in labels[:8]:
        table.add_row(escape(label.name), percent(label.confidence))
    more = f"top 8 of {len(labels)}" if len(labels) > 8 else str(len(labels))
    return _section("Labels", more, table)


def _detection(report: AnalysisReport) -> RenderableType:
    colors = class_colors(report)
    table = _grid("left", "left", "right", "left")
    for obj in sorted(report.detection.objects, key=lambda o: o.confidence, reverse=True):
        table.add_row(
            _swatch(colors[obj.name]),
            escape(obj.name),
            percent(obj.confidence),
            Text(obj.bounding_polygon.position.replace("-", " "), style="dim"),
        )
    flags = [
        Text(flag, style="yellow") for flag in review_flags(report.detection) if flag.startswith("One box")
    ]
    return _section("Objects", str(len(report.detection.objects)), Group(table, *flags))


def _text(report: AnalysisReport) -> RenderableType:
    table = _grid("left", "right")
    for line in report.text.lines:
        table.add_row(escape(line.text), Text(percent(line.confidence), style="dim"))
    return _section("Text", f"{len(report.text.lines)} lines", table)


def _faces(report: AnalysisReport) -> RenderableType:
    table = _grid("left", "right", "left")
    for number, face in enumerate(report.faces.faces, 1):
        table.add_row(
            f"Face {number}", percent(face.confidence), Text(f"{len(face.landmarks)} landmarks", style="dim")
        )
    return _section("Faces", str(len(report.faces.faces)), table)


def _document(report: AnalysisReport) -> RenderableType:
    document = report.document
    fields = _grid("left", "left", "right")
    for item in document.fields:
        fields.add_row(
            Text(item.title, style="dim"), escape(item.value), Text(percent(item.confidence), style="dim")
        )
    parts: list[RenderableType] = [_section("Fields", str(len(document.fields)), fields)]
    for table in document.tables:
        header = table.header_rows or [""] * table.column_count
        numeric = [
            all(parse_amount(row[i]) is not None for row in table.body_rows if i < len(row))
            for i in range(len(header))
        ]
        rows = _grid(*("right" if n else "left" for n in numeric), header=[escape(name) for name in header])
        for row in table.body_rows:
            rows.add_row(*(escape(value) for value in row))
        parts.append(_section("Table", f"{table.row_count} × {table.column_count}", rows))
    if checks := reconcile(document):
        parts.append(_section("Arithmetic", "", checks_table(checks)))
    return Group(*parts)


def checks_table(checks: list[dict[str, Any]]) -> Table:
    table = _grid("left", "left")
    for check in checks:
        result = (
            Text(f"{check['stated']} ✓", style="green")
            if check["ok"]
            else Text(f"comes to {check['computed']}, the page says {check['stated']}", style="bold red")
        )
        table.add_row(escape(check["check"]), result)
        if check["note"]:
            table.add_row("", Text(check["note"], style="dim"))
    return table


_SECTIONS = {
    "classification": _classification,
    "detection": _detection,
    "text": _text,
    "faces": _faces,
    "document": _document,
}


def report_body(report: AnalysisReport) -> RenderableType:
    """Every section of a report, for the terminal and the cockpit alike."""
    parts: list[RenderableType] = [Text(f"OCI reported: {error}", style="red") for error in report.errors]
    parts += [_SECTIONS[name](report) for name in report.available_features]
    return Group(*parts) if parts else Text("Nothing was recorded for the features you asked for.")


def format_report(report: AnalysisReport, *, demo: bool = False, preview: bool = False) -> None:
    """Print a report. ``preview`` draws the image first, which only makes sense in a real terminal."""
    console.print()
    console.print(
        _header(
            report.image_path,
            _provenance(report.image_path) if demo else f"live, {report.elapsed_seconds:.2f} s",
        )
    )
    if preview:
        try:
            path = resolve_source_image_path(report.image_path)
            columns, rows = min(console.width - 2, 100), max(12, min(console.height - 12, 28))
            console.print(SegmentLines(draw_preview(path, report, columns, rows), new_lines=True))
        except OSError:
            pass  # An Object Storage image or a PDF has no local pixels to show.
    console.print()
    console.print(report_body(report))


def comparison_body(comparison: dict[str, Any]) -> RenderableType:
    left, right = comparison["left_image"], comparison["right_image"]
    table = _grid("left", "left", "left", header=["", escape(left), escape(right)])
    for change in comparison["document_table_changes"]:
        table.add_row(
            f"{escape(change['row_label'])}: {escape(change['header'])}",
            escape(change["left"] or "absent"),
            escape(change["right"] or "absent"),
        )
    for change in comparison["document_field_changes"]:
        table.add_row(
            escape(change["title"]), escape(change["left"] or "absent"), escape(change["right"] or "absent")
        )
    for change in comparison["object_changes"]:
        table.add_row(
            change["where"].capitalize(),
            escape(change["left"] or "nothing"),
            escape(change["right"] or "nothing"),
        )
    for change in comparison["object_deltas"]:
        if change["delta"] and not comparison["object_changes"]:
            table.add_row(f"{escape(change['name'])} count", str(change["left"]), str(change["right"]))
    if "classification" in comparison["shared_features"] and comparison["top_label_change"]["changed"]:
        table.add_row(
            "Top label",
            escape(comparison["top_label_change"]["left"]),
            escape(comparison["top_label_change"]["right"]),
        )
    if "faces" in comparison["shared_features"] and comparison["face_count_delta"]:
        table.add_row(
            "Faces",
            str(comparison["left_summary"]["face_count"]),
            str(comparison["right_summary"]["face_count"]),
        )
    if comparison["ocr_similarity"] is not None:
        table.add_row("Text similarity", percent(comparison["ocr_similarity"]), "")
    shared = comparison["shared_features"]
    note = f"compared: {', '.join(shared)}" if shared else "no features in common"
    return _section("Differences", note, table if table.row_count else Text("Nothing to report."))


def _sources(images: list[str], demo: bool) -> None:
    console.print()
    if demo:
        for image in images:
            console.print(_header(image, _provenance(image)))
        console.print()


def format_comparison(comparison: dict[str, Any], *, demo: bool = False) -> None:
    _sources([comparison["left_image"], comparison["right_image"]], demo)
    console.print(comparison_body(comparison))


def format_batch(batch: dict[str, Any], *, demo: bool = False) -> None:
    table = _grid(
        "left",
        "left",
        "right",
        "right",
        "right",
        "right",
        header=["Image", "Top label", "Objects", "Text lines", "Faces", "Fields"],
    )
    for item in batch["reports"]:
        counts = (
            item["object_count"],
            item["ocr_line_count"],
            item["face_count"],
            item["document_field_count"],
        )
        table.add_row(
            escape(item["image"]),
            escape(item["top_label"]),
            *(str(n) if n else Text("·", style="dim") for n in counts),
        )
    _sources([item["image"] for item in batch["reports"]], demo)
    console.print(_section("Batch", f"{batch['report_count']} images", table))
    if batch["object_counts"]:
        console.print(
            _section(
                "Objects across all images",
                "",
                ", ".join(f"{escape(name)} {n}" for name, n in batch["object_counts"].items()),
            )
        )


def _score(score: float | None) -> str:
    return "n/a" if score is None else percent(score)


def format_showcase(snapshot: dict[str, Any]) -> None:
    console.print()
    for item in snapshot["gallery"]:
        lines = [Text(line) for line in item["insights"]]
        if scores := item["evaluation"]:
            lines.append(
                Text(
                    f"Against ground truth: precision {_score(scores['precision'])}, recall {_score(scores['recall'])}"
                )
            )
        console.print(_section(item["filename"], _provenance(item["filename"]), Group(*lines)))


def workflow_body(kind: str, summary: dict[str, Any]) -> RenderableType:
    table = _grid("left", "left")
    for key, value in summary.items():
        if key in {
            "checks",
            "titles",
            "line_items",
            "reconciled",
            "field_count",
            "table_count",
            "page_count",
        } or value in ("", [], {}):
            continue
        if key == "matches":
            value = "\n".join(f"{match['image']}: {'; '.join(match['hits'])}" for match in value)
        elif isinstance(value, dict):
            titles = summary.get("titles", {})
            value = "\n".join(
                f"{titles.get(name, name)}: {percent(v) if isinstance(v, float) else v}"
                for name, v in value.items()
            )
        elif isinstance(value, list):
            value = "\n".join(map(str, value))
        table.add_row(Text(key.replace("_", " "), style="dim"), escape(str(value)))
    parts = [_section(kind.replace("-", " ").capitalize(), "", table)]
    if summary.get("checks"):
        verdict = "adds up" if summary["reconciled"] else "does not add up"
        parts.append(_section("Arithmetic", verdict, checks_table(summary["checks"])))
    return Group(*parts)


def format_workflow(
    kind: str, summary: dict[str, Any], *, images: list[str] | None = None, demo: bool = False
) -> None:
    _sources(images or [], demo)
    console.print(workflow_body(kind, summary))


def format_evaluation(kind: str, metrics: dict[str, Any]) -> None:
    console.print()
    if kind != "detection":
        table = _grid("left", "right")
        for key, value in metrics.items():
            table.add_row(key.replace("_", " "), f"{value:.3f}" if isinstance(value, float) else str(value))
        console.print(_section(f"{kind.capitalize()} evaluation", "", table))
        return
    table = _grid(
        "left",
        "right",
        "right",
        "right",
        "right",
        "right",
        "right",
        header=["Class", "Labelled", "Predicted", "Correct", "Precision", "Recall", "AP"],
    )
    for name, row in metrics["per_class"].items():
        # With nothing labelled there is no recall to speak of, only false alarms.
        recall = (
            [percent(row["recall"]), f"{row['average_precision']:.2f}"] if row["truth"] else ["n/a", "n/a"]
        )
        precision = percent(row["precision"]) if row["predicted"] else "n/a"
        table.add_row(
            escape(name),
            str(row["truth"]),
            str(row["predicted"]),
            str(row["true_positives"]),
            precision,
            *recall,
        )
    total = metrics["true_positives"] + metrics["false_negatives"]
    table.add_row(
        Text("All", style="bold"),
        str(total),
        str(metrics["true_positives"] + metrics["false_positives"]),
        str(metrics["true_positives"]),
        Text("n/a" if metrics["precision"] is None else percent(metrics["precision"]), style="bold"),
        Text(percent(metrics["recall"]), style="bold"),
        "",
    )
    console.print(_section("Detection against ground truth", f"IoU ≥ {metrics['iou_threshold']:g}", table))
    if metrics["confusions"]:
        lines = [
            Text(
                f"{c['actual']} called {c['predicted']} at {percent(c['confidence'])} confidence", style="red"
            )
            for c in metrics["confusions"]
        ]
        console.print(_section("Right box, wrong label", str(len(lines)), Group(*lines)))
