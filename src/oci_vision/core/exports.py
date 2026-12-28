"""Write reports to disk: JSON, a self-contained HTML inspector, or an annotated PNG."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from oci_vision.core.insights import report_insights
from oci_vision.core.models import AnalysisReport, DetectionTruth
from oci_vision.core.renderer import render_overlay
from oci_vision.gallery import find_entry, get_gallery_path

# Enough to read an invoice at 2x zoom, small enough to email.
_EMBED_EDGE = 2048


def _embed_image(path: Path) -> str:
    """Return the image as a JPEG data URL, scaled down if it is very large."""
    with Image.open(path) as image:
        ImageOps.exif_transpose(image, in_place=True)  # Results are in upright coordinates; see client.py.
        picture = (
            ImageOps.contain(image, (_EMBED_EDGE, _EMBED_EDGE)) if max(image.size) > _EMBED_EDGE else image
        )
        buffer = io.BytesIO()
        picture.convert("RGB").save(buffer, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def build_html_report(
    report: AnalysisReport, *, demo: bool = False, truth: DetectionTruth | None = None
) -> str:
    """Build one HTML file holding the image, the results and the interactive inspector."""
    from oci_vision.viewer import build_view, render_page

    source = _embed_image(resolve_source_image_path(report.image_path))
    return render_page(view=build_view(report, src=source, demo=demo, truth=truth))


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def default_report_path(image_path: str, suffix: str) -> Path:
    return Path(f"{Path(image_path).stem}_report{suffix}")


def write_html_report(
    report: AnalysisReport,
    output_path: str | Path | None = None,
    *,
    demo: bool = False,
    truth: DetectionTruth | None = None,
) -> Path:
    return _write(
        Path(output_path or default_report_path(report.image_path, ".html")),
        build_html_report(report, demo=demo, truth=truth),
    )


def build_json_report_payload(report: AnalysisReport) -> dict[str, Any]:
    payload = report.model_dump(mode="json")
    payload["insights"] = report_insights(report)
    return payload


def write_json_report(report: AnalysisReport, output_path: str | Path | None = None) -> Path:
    text = json.dumps(build_json_report_payload(report), indent=2, ensure_ascii=False)
    return _write(Path(output_path or default_report_path(report.image_path, ".json")), text)


def resolve_source_image_path(image_path: str | Path) -> Path:
    """Find the pixels for an analysed image: a local file, or a bundled one by its bare name."""
    source = Path(image_path).expanduser()
    if source.is_file():
        return source
    # Anything with a folder or bucket in it is some other image, even if the file name is the same.
    if source.name == str(image_path) and (entry := find_entry(image_path)):
        return get_gallery_path() / "images" / entry["filename"]
    raise FileNotFoundError(f"No local copy of {image_path}, so there is nothing to draw on.")


def save_overlay_image(report: AnalysisReport, image_path: str | Path, output_path: str | Path) -> Path:
    """Draw the report on its image and save it; the extension picks the format."""
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(resolve_source_image_path(image_path)) as image:
        render_overlay(image, report).save(out_path)
    return out_path
