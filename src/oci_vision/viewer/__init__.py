"""The inspector: one page used by the web studio, exported reports and the static site.

``build_view`` turns a report into the JSON the page draws. ``render_page`` puts it in HTML, with
assets either linked (server, static site) or inlined (a report you can email).
"""

from __future__ import annotations

import base64
import json
import re
import shlex
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from oci_vision.core.insights import compare_reports, review_items
from oci_vision.core.marks import build_marks
from oci_vision.core.models import FEATURES, AnalysisReport, DetectionTruth, DocumentResult
from oci_vision.core.recording import describe_source
from oci_vision.eval.detection import evaluated_indexes, match_detections
from oci_vision.gallery import find_entry, get_ground_truth
from oci_vision.workflows.receipts import reconcile

VIEWER_DIR = Path(__file__).parent
STATIC_DIR = VIEWER_DIR / "static"


def load_truth(image: str) -> DetectionTruth | None:
    """Hand labels for a bundled image, if there are any."""
    entry = find_entry(Path(image).name)
    raw = get_ground_truth(entry["id"]) if entry else None
    return DetectionTruth.model_validate(raw) if raw else None


def _judge(report: AnalysisReport, truth: DetectionTruth, marks: list[dict[str, Any]]) -> dict[str, Any]:
    """Attach a verdict to each detection, and record which one found each true object.

    Matching runs once, at no threshold. Dropping low scores cannot change the matches above them
    (see ``match_detections``), so the page can move the threshold without asking the server.
    """
    objects = {mark["index"]: mark for mark in marks if mark["kind"] == "object"}
    found: dict[int, str] = {}
    for match in match_detections(report.detection, truth):
        mark = objects[match.prediction]
        mark["verdict"] = "right" if match.truth is not None else "wrong"
        mark["actual"] = match.confused_with
        if match.truth is not None:
            found[match.truth] = mark["id"]
    return {
        "note": truth.note,
        "objects": [
            {
                "id": f"truth-{i}",
                "label": truth.objects[i].name,
                "polygon": [(v.x, v.y) for v in truth.objects[i].bounding_polygon.normalized_vertices],
                "found_by": found.get(i),
            }
            for i in evaluated_indexes(truth, truth)
        ],
    }


def _locate_checks(document: DocumentResult, marks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Name the marks behind each check. The last one holds the stated amount."""
    fields = {mark["index"]: mark["id"] for mark in marks if mark["kind"] == "field"}
    cells = {tuple(mark["cell"]): mark["id"] for mark in marks if mark["kind"] == "cell"}
    located = []
    for check in reconcile(document):
        ids = [cells.get(tuple(cell)) for cell in check["cells"]] + [fields.get(i) for i in check["fields"]]
        located.append({**check, "marks": [i for i in ids if i], "stated_mark": ids[-1] if ids else None})
    return located


def _locate_flags(report: AnalysisReport, marks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Contested boxes only: a low score is already plain from the list and the plot."""
    objects = {mark["index"]: mark["id"] for mark in marks if mark["kind"] == "object"}
    return [
        {"text": item["text"], "marks": [objects[i] for i in item["objects"]]}
        for item in review_items(report.detection)
        if item["kind"] == "contested"
    ]


def build_view(
    report: AnalysisReport, *, src: str = "", demo: bool = False, truth: DetectionTruth | None = None
) -> dict[str, Any]:
    """Describe *report* for the page. ``src`` is the image URL, or empty if the browser has it."""
    name = Path(report.image_path).name
    entry = (find_entry(name) if demo else None) or {}
    marks = [mark.to_dict() for mark in build_marks(report)]
    results = {feature: getattr(report, feature) for feature in FEATURES if getattr(report, feature)}
    return {
        "name": name,
        "title": entry.get("title", name),
        "description": entry.get("description", ""),
        "src": src,
        "provenance": entry.get("provenance")
        or {
            "kind": "live",
            "source": describe_source({feature: r.model_version for feature, r in results.items()}),
        },
        "command": f"oci-vision analyze {shlex.quote(name)}" + (" --demo" if demo else ""),
        "credit": entry.get("credit"),
        "elapsed": report.elapsed_seconds,
        "features": report.available_features,
        "labels": [(label.name, label.confidence) for label in report.classification.labels]
        if report.classification
        else [],
        "marks": marks,
        "truth": _judge(report, truth, marks) if truth and report.detection else None,
        "review": _locate_flags(report, marks),
        "checks": _locate_checks(report.document, marks) if report.document else [],
        "errors": report.errors,
        "notices": report.notices,
        "report": report.model_dump(mode="json"),
    }


def build_comparison(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Diff two views, listing the marks that changed so the page can point at them."""
    summary = compare_reports(
        AnalysisReport.model_validate(left["report"]), AnalysisReport.model_validate(right["report"])
    )

    def field(view: dict[str, Any], index: int | None) -> list[str]:
        return [m["id"] for m in view["marks"] if m["kind"] == "field" and m["index"] == index]

    def cells(side: str, view: dict[str, Any], change: dict[str, Any]) -> list[str]:
        # An added or removed row or table is one change with many cells.
        wanted = {
            "table": (change[f"{side}_table"],),
            "row": (change[f"{side}_table"], change[f"{side}_row"]),
        }.get(change["kind"], (change[f"{side}_table"], change[f"{side}_row"], change["column"]))
        return [
            m["id"]
            for m in view["marks"]
            if m["kind"] == "cell" and tuple(m["cell"][: len(wanted)]) == wanted
        ]

    def objects(view: dict[str, Any], name: str) -> list[str]:
        return [m["id"] for m in view["marks"] if m["kind"] == "object" and m["label"] == name]

    changes = []
    for change in summary["document_table_changes"]:
        where = f"Row {change['row'] + 1}, column {change['column'] + 1}"
        named = change["row_label"] and change["header"]
        changes.append(
            {
                "what": f"{change['row_label']}: {change['header']}" if named else where,
                "left": change["left"],
                "right": change["right"],
                "left_marks": cells("left", left, change),
                "right_marks": cells("right", right, change),
            }
        )
    for change in summary["document_field_changes"]:
        changes.append(
            {
                "what": change["title"],
                "left": change["left"],
                "right": change["right"],
                "left_marks": field(left, change["left_index"]),
                "right_marks": field(right, change["right_index"]),
            }
        )

    def boxes(view: dict[str, Any], indexes: list[int]) -> list[str]:
        return [m["id"] for m in view["marks"] if m["kind"] == "object" and m["index"] in indexes]

    for change in summary["object_changes"]:
        changes.append(
            {
                "what": change["where"].capitalize(),
                "left": change["left"],
                "right": change["right"],
                "left_marks": boxes(left, change["left_indexes"]),
                "right_marks": boxes(right, change["right_indexes"]),
            }
        )
    for change in summary["object_deltas"]:
        if change["delta"] and not summary["object_changes"]:
            changes.append(
                {
                    "what": f"{change['name']} count",
                    "left": change["left"],
                    "right": change["right"],
                    "left_marks": objects(left, change["name"]),
                    "right_marks": objects(right, change["name"]),
                }
            )
    return {
        "left": left,
        "right": right,
        "changes": changes,
        "shared": summary["shared_features"],
        "ocr_similarity": summary["ocr_similarity"],
    }


# -- HTML ------------------------------------------------------------------------------------------

_env = Environment(loader=FileSystemLoader(VIEWER_DIR), autoescape=select_autoescape(["html"]))


def _json_script(data: Any) -> Markup:
    # "<" is the only character that can close the script element or open a comment inside it.
    return Markup(json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"))


@lru_cache(maxsize=1)
def _inline_assets() -> dict[str, Markup]:
    def embed(match: re.Match[str]) -> str:
        data = base64.b64encode((STATIC_DIR / match["path"]).read_bytes()).decode()
        return f"url(data:font/woff2;base64,{data})"

    css = (STATIC_DIR / "viewer.css").read_text(encoding="utf-8")
    return {
        "css": Markup(re.sub(r'url\("(?P<path>fonts/[^"]+)"\)', embed, css)),
        "js": Markup((STATIC_DIR / "viewer.js").read_text(encoding="utf-8")),
    }


def render_page(
    *,
    view: dict[str, Any] | None = None,
    comparison: dict[str, Any] | None = None,
    assets: str | None = None,
    nav: list[dict[str, Any]] | None = None,
    links: dict[str, str] | None = None,
    upload: bool = False,
    pickers: list[dict[str, Any]] | None = None,
    message: str = "",
) -> str:
    """Render the page. ``assets`` is the URL prefix of the static files; ``None`` inlines them."""
    title = view["title"] if view else "Compare" if comparison or pickers else "Inspect"
    return _env.get_template("page.html").render(
        title=title,
        data=_json_script(comparison or view) if comparison or view else None,
        mode="compare" if comparison or pickers else "inspect",
        inline=_inline_assets() if assets is None else None,
        assets=assets,
        nav=nav or [],
        links=links or {},
        upload=upload,
        pickers=pickers,
        features=FEATURES,
        message=message,
    )
