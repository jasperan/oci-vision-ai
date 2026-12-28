from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from oci_vision.cli.app import app
from oci_vision.core.models import BoundingPolygon, DetectedObject, DetectionResult, Vertex

runner = CliRunner()


def _box(x1: float, y1: float, x2: float, y2: float) -> BoundingPolygon:
    return BoundingPolygon(
        normalized_vertices=[
            Vertex(x=x1, y=y1),
            Vertex(x=x2, y=y1),
            Vertex(x=x2, y=y2),
            Vertex(x=x1, y=y2),
        ]
    )


def test_cli_eval_detection_json(tmp_path: Path):
    pred = DetectionResult(
        model_version="1.0",
        objects=[DetectedObject(name="Dog", confidence=0.95, bounding_polygon=_box(0.1, 0.1, 0.4, 0.4))],
    )
    truth = DetectionResult(
        model_version="1.0",
        objects=[DetectedObject(name="Dog", confidence=1.0, bounding_polygon=_box(0.1, 0.1, 0.4, 0.4))],
    )
    pred_path = tmp_path / "pred.json"
    truth_path = tmp_path / "truth.json"
    pred_path.write_text(pred.model_dump_json(indent=2))
    truth_path.write_text(truth.model_dump_json(indent=2))

    result = runner.invoke(
        app,
        [
            "eval",
            "detection",
            str(pred_path),
            str(truth_path),
            "--output-format",
            "json",
        ],
    )

    assert result.exit_code == 0
    assert '"precision": 1.0' in result.output


def test_cli_eval_accepts_a_full_report(tmp_path: Path):
    report = tmp_path / "report.json"
    assert (
        runner.invoke(
            app, ["analyze", "street_dogs.jpg", "--demo", "-f", "json", "-o", str(report)]
        ).exit_code
        == 0
    )

    result = runner.invoke(app, ["eval", "detection", str(report), str(report), "-f", "json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["f1"] == 1.0

    result = runner.invoke(app, ["eval", "text", str(report), str(report)])
    assert result.exit_code == 1
    assert "without text results" in result.output


def test_cli_eval_demo_needs_no_files():
    result = runner.invoke(app, ["eval", "--demo"])
    assert result.exit_code == 0
    assert "Dog called Bull at 95.5% confidence" in result.output


def test_cli_eval_html_shows_nested_metrics(tmp_path: Path):
    out = tmp_path / "eval.html"
    assert runner.invoke(app, ["eval", "--demo", "-f", "html", "--html-out", str(out)]).exit_code == 0
    html = out.read_text(encoding="utf-8")
    assert "<h2>Confusions</h2>" in html and "<td>Bull</td>" in html
