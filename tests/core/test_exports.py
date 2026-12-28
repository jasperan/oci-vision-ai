from __future__ import annotations

import base64
import io
import json
import re
import shlex

import pytest
from PIL import Image

from oci_vision import VisionClient
from oci_vision.core.exports import (
    resolve_source_image_path,
    save_overlay_image,
    write_html_report,
    write_json_report,
)
from oci_vision.core.models import AnalysisReport, ClassificationLabel, ClassificationResult
from oci_vision.core.terminal_image import draw_preview
from oci_vision.viewer import build_view


def _report(image_path: str, label: str = "Dog") -> AnalysisReport:
    return AnalysisReport(
        image_path=image_path,
        classification=ClassificationResult(
            model_version="1", labels=[ClassificationLabel(name=label, confidence=0.98)]
        ),
    )


def _page_data(html: str) -> dict:
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)[1])


def test_html_report_is_one_file_with_nothing_to_fetch(tmp_path):
    report = VisionClient(demo=True).analyze("restaurant_bill.jpg")
    html = write_html_report(report, tmp_path / "deep" / "report.html", demo=True).read_text(encoding="utf-8")

    assert not re.findall(r'(?:src|href)="(?!data:|#)[^"]*"', html.split('id="data"')[0])
    assert not re.findall(r"url\((?!data:)[^)]*\)", html)
    data = _page_data(html)
    assert data["src"].startswith("data:image/jpeg;base64,")
    assert data["provenance"]["source"].startswith("OCI Document Understanding")
    assert data["credit"]["license"] == "CC0"


def test_html_report_cannot_be_broken_out_of(tmp_path):
    Image.new("RGB", (20, 20)).save(tmp_path / "a.png")
    hostile = "</script><script>alert(1)</script><!--"
    html = write_html_report(_report(str(tmp_path / "a.png"), hostile), tmp_path / "r.html").read_text(
        encoding="utf-8"
    )

    assert "<script>alert" not in html
    assert _page_data(html)["labels"][0][0] == hostile


def test_json_report_keeps_text_readable(tmp_path):
    report = VisionClient(demo=True).analyze("departures_board.jpg")
    report.text.lines[0].text = "Zürich HB"
    text = write_json_report(report, tmp_path / "r.json").read_text(encoding="utf-8")

    assert "Zürich HB" in text
    assert json.loads(text)["insights"] == ["58 text lines"]


def test_overlay_is_saved_at_the_source_size(tmp_path):
    source = tmp_path / "sample.png"
    Image.new("RGB", (200, 120)).save(source)
    with Image.open(save_overlay_image(_report(str(source)), source, tmp_path / "overlay.png")) as rendered:
        assert rendered.size == (200, 120)


def test_rotated_photos_are_drawn_upright_everywhere(tmp_path):
    source = tmp_path / "phone.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (200, 100)).save(source, exif=exif)
    report = _report(str(source))

    with Image.open(save_overlay_image(report, source, tmp_path / "overlay.png")) as overlay:
        assert overlay.size == (100, 200)
    data = _page_data(write_html_report(report, tmp_path / "r.html").read_text(encoding="utf-8"))
    assert Image.open(io.BytesIO(base64.b64decode(data["src"].partition(",")[2]))).size == (100, 200)
    lines = draw_preview(source, None, 40, 20)
    assert (sum(len(segment.text) for segment in lines[0]), len(lines)) == (20, 20)


def test_only_a_bare_name_finds_a_bundled_image():
    assert resolve_source_image_path("waterhole.jpg").is_file()
    for other in ("oci://bucket/waterhole.jpg", "missing/waterhole.jpg"):
        with pytest.raises(FileNotFoundError):
            resolve_source_image_path(other)


def test_the_command_to_copy_is_safe_to_paste():
    name = "holiday photo; touch pwned.jpg"
    assert shlex.split(build_view(_report(name))["command"]) == ["oci-vision", "analyze", name]


def test_overlay_without_local_pixels_says_so(tmp_path):
    with pytest.raises(FileNotFoundError, match="No local copy of oci://bucket/a.png"):
        save_overlay_image(_report("oci://bucket/a.png"), "oci://bucket/a.png", tmp_path / "overlay.png")
