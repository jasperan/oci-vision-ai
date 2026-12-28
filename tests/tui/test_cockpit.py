from __future__ import annotations

import json
from pathlib import Path

import pytest
from click import unstyle
from textual.widgets import Input, OptionList, Select, SelectionList, Static
from typer.testing import CliRunner

from oci_vision.cli.app import app as cli
from oci_vision.tui.app import CockpitConfig, Preview, VisionCockpitApp, capture_cockpit_screenshot


async def _settle(app: VisionCockpitApp, pilot) -> None:
    while any(not worker.is_finished for worker in app.workers):
        await pilot.pause(0.02)
    await pilot.pause()


def _text(app: VisionCockpitApp, selector: str) -> str:
    from rich.console import Console

    console = Console(width=200)
    with console.capture() as captured:
        console.print(app.query_one(selector, Static).content)
    return captured.get()


async def test_demo_opens_with_the_first_image_analysed_and_drawn():
    app = VisionCockpitApp(CockpitConfig(demo=True))
    async with app.run_test(size=(150, 44)) as pilot:
        await _settle(app, pilot)
        assert "Deer 90.3% and Giraffe 81.5%" in _text(app, "#results")
        assert "Recorded OCI response" in _text(app, "#status")
        drawn = app.query_one(Preview).lines
        assert len(drawn) > 15 and any("▌" in line.text for line in drawn)


async def test_moving_through_the_gallery_analyses_and_compares():
    app = VisionCockpitApp(CockpitConfig(demo=True, image="waterhole.jpg"))
    async with app.run_test(size=(150, 44)) as pilot:
        await _settle(app, pilot)
        app.query_one("#gallery", OptionList).focus()
        await pilot.press("down")
        await _settle(app, pilot)
        assert app.current_report.image_path == "waterhole_small.jpg"
        assert "Horse 85.2%, Camel 78.9%" in _text(app, "#changes")
        assert "Recorded" in _text(app, "#status")


async def test_threshold_keys_hide_and_restore_detections():
    app = VisionCockpitApp(CockpitConfig(demo=True))
    async with app.run_test(size=(150, 44)) as pilot:
        await _settle(app, pilot)
        # The lowest score is 80.7%, so the first press already hides something.
        await pilot.press("right_square_bracket")
        assert "Tree" not in _text(app, "#results")
        app.action_threshold(0.09)
        await pilot.pause()
        assert "Camel" not in _text(app, "#results") and "Deer" in _text(app, "#results")
        assert "below 90%" in " ".join(_text(app, "#status").split())
        app.action_threshold(-0.09)
        await pilot.press("left_square_bracket")
        assert app.threshold == 0 and "Tree" in _text(app, "#results")


async def test_clearing_every_feature_asks_for_one():
    app = VisionCockpitApp(CockpitConfig(demo=True))
    async with app.run_test(size=(150, 44)) as pilot:
        await _settle(app, pilot)
        app.query_one("#features", SelectionList).deselect_all()
        await _settle(app, pilot)
        assert "Choose at least one feature" in _text(app, "#status")


async def test_archive_search_waits_for_a_query():
    app = VisionCockpitApp(CockpitConfig(demo=True))
    async with app.run_test(size=(150, 44)) as pilot:
        await _settle(app, pilot)
        app.query_one("#workflow", Select).value = "archive-search"
        await _settle(app, pilot)
        query = app.query_one("#query", Input)
        assert query.display and app.focused is query
        query.value = "biryani"
        await pilot.press("enter")
        await _settle(app, pilot)
        assert "restaurant_bill.jpg" in _text(app, "#workflow-output")


async def test_export_keys_write_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = VisionCockpitApp(CockpitConfig(demo=True))
    async with app.run_test(size=(150, 44)) as pilot:
        await _settle(app, pilot)
        await pilot.press("j", "h", "o")
        await pilot.pause()
    assert json.loads(Path("waterhole_report.json").read_text(encoding="utf-8"))["detection"]
    assert Path("waterhole_report.html").exists() and Path("waterhole_overlay.png").exists()


async def test_live_mode_calls_nothing_until_asked(monkeypatch):
    calls = []
    monkeypatch.setattr("oci_vision.core.client.VisionClient.analyze", lambda *a, **k: calls.append(a))
    app = VisionCockpitApp(CockpitConfig(demo=False))
    async with app.run_test(size=(150, 44)) as pilot:
        await pilot.press("down", "down")
        await _settle(app, pilot)
        assert calls == []
        assert "billed" in _text(app, "#status")


def test_screenshots_repeat_exactly(tmp_path):
    first, second = (
        capture_cockpit_screenshot(CockpitConfig(demo=True), tmp_path / name) for name in ("a.svg", "b.svg")
    )
    assert first.read_text(encoding="utf-8") == second.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("args", "message", "code"),
    [
        (["--screenshot", "shot.png"], ".svg", 2),
        (["--workflow", "archive-search", "--screenshot", "s.svg"], "--query is required", 2),
        (["--workflow", "nope"], "'nope' is not one of", 2),
        (["--features", "nope", "--screenshot", "s.svg"], "Unknown feature: nope", 1),
        (["--image", "nope.png", "--screenshot", "s.svg"], "no recorded response for nope.png", 1),
    ],
)
def test_bad_options_are_explained(args, message, code):
    result = CliRunner().invoke(cli, ["cockpit", "--demo", *args])
    assert result.exit_code == code
    assert message in unstyle(result.output)
