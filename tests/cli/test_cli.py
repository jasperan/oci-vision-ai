from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest
from click import unstyle
from PIL import Image
from typer.testing import CliRunner

from oci_vision.cli.app import app

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def run(*args: str, code: int = 0) -> str:
    result = runner.invoke(app, list(args))
    assert result.exit_code == code, result.output
    return unstyle(result.output)  # Typer adds colour on GitHub Actions, even without a terminal.


@pytest.mark.parametrize(
    ("command", "image", "expected"),
    [
        ("classify", "waterhole.jpg", "Springbok"),
        ("detect", "waterhole.jpg", "One box, two labels: Deer 90.3% and Giraffe 81.5%"),
        ("ocr", "departures_board.jpg", "KUALA LUMPUR"),
        ("faces", "apollo11_crew.jpg", "5 landmarks"),
        ("document", "restaurant_bill.jpg", "missing from the line items"),
    ],
)
def test_single_feature_commands_show_their_result(command, image, expected):
    assert expected in run(command, image, "--demo")


def test_output_names_the_service_that_was_recorded():
    assert "recorded from OCI Vision" in run("analyze", "waterhole.jpg", "--demo")
    assert "recorded from OCI Document Understanding" in run("analyze", "restaurant_bill.jpg", "--demo")


def test_json_survives_narrow_terminals(monkeypatch):
    """Rich would wrap long strings at the terminal width and break the JSON."""
    monkeypatch.setenv("COLUMNS", "20")
    for args in (
        ["analyze", "departures_board.jpg", "--demo", "-f", "json"],
        ["workflow", "inspection", "waterhole.jpg", "--demo", "-f", "json"],
        ["compare", "waterhole.jpg", "waterhole_small.jpg", "--demo", "-f", "json"],
        ["batch", "waterhole.jpg", "restaurant_bill.jpg", "--demo", "-f", "json"],
        ["showcase", "--demo", "-f", "json"],
    ):
        assert json.loads(run(*args))


def test_html_report_defaults_to_the_image_name():
    run("analyze", "waterhole.jpg", "--demo", "-f", "html")
    assert '"verdict":"wrong"' in Path("waterhole_report.html").read_text(encoding="utf-8")


def test_saving_an_overlay_keeps_json_output_clean():
    assert json.loads(run("analyze", "waterhole.jpg", "--demo", "-f", "json", "--save-overlay", "o.png"))
    assert Path("o.png").exists()


def test_threshold_hides_detections():
    data = json.loads(run("analyze", "waterhole.jpg", "--demo", "-f", "json", "--threshold", "0.9"))
    assert len(data["detection"]["objects"]) == 2


def test_mistakes_are_explained_without_a_traceback():
    assert "Bundled images: apollo11_crew.jpg" in run("analyze", "missing.png", "--demo", code=1)
    assert "Image file not found: missing.png" in run("analyze", "missing.png", code=1)
    assert "Unknown feature: colour" in run(
        "analyze", "waterhole.jpg", "--demo", "--features", "colour", code=1
    )
    assert "'yaml' is not one of" in run("analyze", "waterhole.jpg", "--demo", "-f", "yaml", code=2)
    assert "--query is required" in run("workflow", "archive-search", "restaurant_bill.jpg", "--demo", code=2)


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["a.jpg", "-o", "r.json"], "needs --output-format"),
        (["a.jpg", "-f", "html", "-o", "folder"], "is a folder"),
        (["a.jpg", "-f", "json", "-o", "a.jpg/r.json"], "Cannot write"),
        (["a.jpg", "--save-overlay", "o.xyz"], "ending in .png"),
        (["oci://bucket/a.jpg", "-f", "html"], "local copy"),
        (["a.pdf", "-f", "html"], "PDF"),
    ],
)
def test_bad_outputs_are_refused_before_the_billed_call(monkeypatch, args, message):
    def billed(*_, **__):
        raise AssertionError("OCI was called")

    monkeypatch.setattr("oci_vision.core.client.VisionClient.analyze", billed)
    Path("folder").mkdir()
    Path("a.jpg").touch()
    assert message in run("analyze", *args, code=1)


def test_unreadable_eval_files_are_explained():
    Path("bad.json").write_bytes(b"\xff\xfe")
    assert "Cannot read bad.json" in run("eval", "detection", "bad.json", "bad.json", code=1)
    Path("list.json").write_text("[]")
    assert "not a detection result" in run("eval", "detection", "list.json", "list.json", code=1)
    assert "above 0" in run("eval", "--demo", "--iou-threshold", "0", code=1)
    run("eval", "--demo", "-f", "html", "--html-out", "new/folder/e.html")
    assert Path("new/folder/e.html").exists()


def test_the_result_cap_is_noted_without_touching_json():
    result = runner.invoke(app, ["detect", "waterhole.jpg", "--demo", "--max-results", "3", "-f", "json"])
    assert len(json.loads(result.stdout)["detection"]["objects"]) == 3
    assert "Stopped at 3 objects" in result.stderr


def test_document_type_reaches_the_cockpit(monkeypatch):
    seen = []
    monkeypatch.setattr(
        "oci_vision.tui.app.capture_cockpit_screenshot", lambda config, path: seen.append(config) or path
    )
    run("cockpit", "--demo", "--document-type", "receipt", "--screenshot", "c.svg")
    assert seen[0].document_type == "RECEIPT"
    assert "Unknown document type" in run(
        "document", "restaurant_bill.jpg", "--demo", "--document-type", "grocery", code=2
    )


def test_live_mode_without_credentials_says_what_to_do():
    # conftest points every test at a config file that does not exist.
    Image.new("RGB", (8, 8)).save("a.jpg")
    assert "add --demo" in run("classify", "a.jpg", code=1)
    assert "OCI credentials are not usable" in run("config", code=1)


def test_web_binds_to_this_machine_by_default(monkeypatch):
    seen = {}
    monkeypatch.setattr("uvicorn.run", lambda app, **options: seen.update(options))
    run("web", "--demo")
    assert (seen["host"], seen["port"]) == ("127.0.0.1", 8000)
    assert "no login" in run("web", "--host", "0.0.0.0")


def test_search_without_oracle_is_empty_json(monkeypatch):
    monkeypatch.delenv("OCI_VISION_ENABLE_ORACLE", raising=False)
    result = runner.invoke(app, ["search-runs", "invoice"])
    assert json.loads(result.stdout) == []


def test_every_demo_command_in_the_readme_works():
    """The README is the first thing people paste from, so its commands run as written."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```(?:bash|console)\n(.*?)```", readme, re.S)
    commands = [
        shlex.split(line.removeprefix("$ "), comments=True)[1:]
        for block in blocks
        for line in block.replace("\\\n", " ").splitlines()
        if line.removeprefix("$ ").startswith("oci-vision ") and "--demo" in line
    ]
    interactive = {"web", "cockpit"}
    assert {command[0] for command in commands} >= {"analyze", "eval", "compare", "web", "showcase"}
    for command in commands:
        if command[0] not in interactive:
            run(*command)
