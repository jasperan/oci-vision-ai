"""Analyse the whole bundled gallery and publish it as a static copy of the web studio."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from oci_vision.core.client import VisionClient
from oci_vision.core.exports import save_overlay_image, write_json_report
from oci_vision.core.insights import compare_reports, report_insights, summarize_batch, summarize_report
from oci_vision.core.models import AnalysisReport
from oci_vision.eval.detection import evaluate_detection_result
from oci_vision.gallery import COMPARISON, DEFAULT_IMAGE, get_gallery_path, load_manifest
from oci_vision.workflows import (
    archive_search_workflow,
    inspection_workflow,
    receipt_workflow,
    shelf_audit_workflow,
)

_SOURCE = "https://github.com/jasperan/oci-vision-ai"
_HOME = "https://jasperan.github.io/oci-vision-ai/"


def build_showcase_snapshot(client: VisionClient) -> tuple[dict[str, Any], dict[str, AnalysisReport]]:
    """Return a JSON-ready summary of every bundled image, plus the reports behind it."""
    from oci_vision.viewer import load_truth

    root = get_gallery_path() / "images"
    entries = load_manifest()["images"]
    # Live mode needs real paths; demo mode resolves them by name, so both take the same route.
    reports = {
        e["filename"]: client.analyze(
            str(root / e["filename"]), features=e["features"], document_type="RECEIPT"
        )
        for e in entries
    }
    for filename, report in reports.items():
        report.image_path = filename

    gallery = []
    for entry in entries:
        report = reports[entry["filename"]]
        truth = load_truth(entry["filename"]) if report.detection else None
        gallery.append(
            {
                **{
                    key: entry[key]
                    for key in ("id", "filename", "title", "description", "features", "provenance")
                },
                "credit": entry.get("credit"),
                "summary": summarize_report(report),
                "insights": report_insights(report),
                "evaluation": evaluate_detection_result(report.detection, truth) if truth else None,
            }
        )

    scene, receipt = str(root / DEFAULT_IMAGE), str(root / "restaurant_bill.jpg")
    return {
        "demo": client.is_demo,
        "asset_count": len(entries),
        "gallery": gallery,
        "batch": summarize_batch(list(reports.values())),
        "comparison": compare_reports(*(reports[name] for name in COMPARISON)),
        "workflows": {
            "receipt": receipt_workflow(client, receipt, document_type="RECEIPT"),
            "shelf": shelf_audit_workflow(client, scene),
            "inspection": inspection_workflow(client, scene),
            "archive_search": archive_search_workflow(
                client, [receipt], query="biryani", document_type="RECEIPT"
            ),
        },
    }, reports


def write_showcase_bundle(
    snapshot: dict[str, Any], reports: dict[str, AnalysisReport], output_dir: str | Path
) -> Path:
    """Write the static studio and return its ``index.html``. It works from disk or any web host."""
    from oci_vision.viewer import STATIC_DIR, build_comparison, build_view, load_truth, render_page

    root = Path(output_dir)
    for folder in ("images", "thumbs", "data", "overlays"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    shutil.copytree(STATIC_DIR, root / "assets", dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.ttf"))

    entries = snapshot["gallery"]
    # The first image is the landing page; the rest are named after their id.
    pages = {e["filename"]: "index.html" if i == 0 else f"{e['id']}.html" for i, e in enumerate(entries)}
    links = {"inspect": "index.html", "compare": "compare.html", "source": _SOURCE}
    if (root / "learn" / "index.html").is_file():
        # The project site puts the explainer from interactive/ there before running this.
        links |= {"learn": "learn/", "home": _HOME}
    common = {"assets": "assets/", "links": links}

    views = {}
    for entry in entries:
        name, stem = entry["filename"], entry["id"]
        source = get_gallery_path() / "images" / name
        shutil.copy2(source, root / "images" / name)
        with Image.open(source) as image:
            ImageOps.fit(image.convert("RGB"), (168, 120)).save(root / "thumbs" / name, quality=82)
        write_json_report(reports[name], root / "data" / f"{stem}.json")
        save_overlay_image(reports[name], name, root / "overlays" / f"{stem}.jpg")
        truth = load_truth(name) if reports[name].detection else None
        views[name] = build_view(reports[name], src=f"images/{name}", demo=snapshot["demo"], truth=truth)

    for name, page in pages.items():
        nav = [
            {
                "href": pages[e["filename"]],
                "thumb": f"thumbs/{e['filename']}",
                "title": e["title"],
                "filename": e["filename"],
                "current": e["filename"] == name,
            }
            for e in entries
        ]
        (root / page).write_text(render_page(**common, view=views[name], nav=nav), encoding="utf-8")

    comparison = build_comparison(*(views[name] for name in COMPARISON))
    (root / "compare.html").write_text(render_page(**common, comparison=comparison), encoding="utf-8")
    (root / "summary.json").write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    return root / "index.html"
