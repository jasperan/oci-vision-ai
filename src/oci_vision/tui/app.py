"""The cockpit: the inspector for a terminal, with the image drawn in block characters."""

from __future__ import annotations

import asyncio
import math
import re
from dataclasses import dataclass
from pathlib import Path

from rich.console import Group
from rich.segment import Segment
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Resize
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import Footer, Input, OptionList, Select, SelectionList, Static, TabbedContent, TabPane
from textual.widgets.option_list import Option

from oci_vision.cli.formatters import comparison_body, report_body, workflow_body
from oci_vision.core.client import VisionClient, VisionError
from oci_vision.core.exports import (
    resolve_source_image_path,
    save_overlay_image,
    write_html_report,
    write_json_report,
)
from oci_vision.core.insights import compare_reports
from oci_vision.core.models import FEATURES, AnalysisReport, parse_features
from oci_vision.core.terminal_image import draw_preview
from oci_vision.gallery import find_entry, get_gallery_path, load_manifest
from oci_vision.viewer import load_truth
from oci_vision.workflows import (
    archive_search_workflow,
    inspection_workflow,
    receipt_workflow,
    shelf_audit_workflow,
)

WORKFLOWS = {
    "receipt": ("Receipt: does it add up?", receipt_workflow),
    "shelf": ("Shelf audit: what is there?", shelf_audit_workflow),
    "inspection": ("Inspection: everything at once", inspection_workflow),
    "archive-search": ("Archive search: which document says this?", None),
}


@dataclass(slots=True)
class CockpitConfig:
    demo: bool = False
    image: str | None = None
    features: str | None = None
    workflow: str | None = None
    query: str | None = None
    document_type: str = "invoice"


class Preview(Widget):
    """The image and its marks, redrawn to fit whenever the pane changes size."""

    image: str | None = None
    report: AnalysisReport | None = None
    lines: list[Strip] = []

    def show(self, image: str, report: AnalysisReport | None) -> None:
        self.image, self.report = image, report
        self.redraw()

    def on_resize(self, _: Resize) -> None:
        self.redraw()

    def redraw(self) -> None:
        width, height = self.size
        if self.image is None or width < 4 or height < 2:
            return
        try:
            drawn = draw_preview(resolve_source_image_path(self.image), self.report, width, height)
        except OSError:
            drawn = [[Segment(f"No local copy of {self.image} to draw.")]]
        self.lines = [Strip(line).text_align(width, "center") for line in drawn]
        self.refresh()

    def render_line(self, y: int) -> Strip:
        return self.lines[y] if y < len(self.lines) else Strip.blank(self.size.width, self.rich_style)


class VisionCockpitApp(App[None]):
    TITLE = "OCI Vision"
    CSS_PATH = "cockpit.tcss"
    ENABLE_COMMAND_PALETTE = False
    # Side by side needs room for the image; below that the results go under it.
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (130, "-wide")]
    BINDINGS = [
        ("a", "analyze", "Analyse"),
        ("left_square_bracket", "threshold(-0.01)", "Threshold −"),
        ("right_square_bracket", "threshold(0.01)", "Threshold +"),
        ("j", "export('json')", "Save JSON"),
        ("h", "export('html')", "Save HTML"),
        ("o", "export('overlay')", "Save overlay"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self, config: CockpitConfig | None = None) -> None:
        super().__init__()
        self.config = config or CockpitConfig()
        self.client = VisionClient(demo=self.config.demo)
        self.features = parse_features(self.config.features)
        self.current_image = self._initial_image(self.config.image)
        self.current_report: AnalysisReport | None = None
        self.previous_report: AnalysisReport | None = None
        self.threshold = 0.0

    def _initial_image(self, image: str | None) -> str:
        if image is None:
            return load_manifest()["images"][0]["filename"]
        if entry := find_entry(image):
            return entry["filename"]
        if not self.config.demo and (image.startswith("oci://") or Path(image).expanduser().is_file()):
            return image
        if self.config.demo:
            raise ValueError(
                f"Demo mode has no recorded response for {image}. Run `oci-vision gallery` to list them."
            )
        raise FileNotFoundError(f"Image file not found: {image}")

    # -- Layout --------------------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        with Horizontal(id="body"):
            with Vertical(id="rail"):
                yield Static("Images", classes="heading")
                yield OptionList(
                    *(Option(e["title"], id=e["filename"]) for e in load_manifest()["images"]), id="gallery"
                )
                yield Static("Features", classes="heading")
                yield SelectionList(
                    *((f.capitalize(), f, f in self.features) for f in FEATURES), id="features"
                )
            with Vertical(id="stage"):
                yield Static(id="caption")
                yield Preview(id="preview")
            with TabbedContent(id="tabs"):
                with TabPane("Results", id="results-tab"), VerticalScroll():
                    yield Static(id="results")
                with TabPane("Workflow", id="workflow-tab"), VerticalScroll():
                    yield Select(
                        [(label, key) for key, (label, _) in WORKFLOWS.items()],
                        prompt="Choose a workflow",
                        id="workflow",
                    )
                    yield Input(
                        value=self.config.query or "", placeholder="Search text, then Enter", id="query"
                    )
                    yield Static(id="workflow-output")
                with TabPane("Changes", id="changes-tab"), VerticalScroll():
                    yield Static("Analyse a second image to see what differs from the first.", id="changes")
        yield Static(id="status")
        yield Footer()

    def on_mount(self) -> None:
        gallery = self.query_one("#gallery", OptionList)
        names = [entry["filename"] for entry in load_manifest()["images"]]
        if self.current_image in names:
            gallery.highlighted = names.index(self.current_image)
        gallery.focus()
        self.query_one("#query").display = self.config.workflow == "archive-search"
        self.show_image()
        if self.config.demo or self.config.image:
            self.action_analyze()
        else:
            self.say("Choose an image, then press A. Each run is a billed OCI call.")
        if self.config.workflow:
            self.query_one("#tabs", TabbedContent).active = "workflow-tab"
            # Setting the value raises Changed, which runs the workflow.
            self.query_one("#workflow", Select).value = self.config.workflow

    # -- Events --------------------------------------------------------------------------------

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        if event.option_list.id != "gallery" or event.option.id == self.current_image:
            return
        self.current_image = event.option.id or self.current_image
        self.show_image()
        if self.config.demo:  # Replaying is free, so follow the cursor.
            self.action_analyze()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id == "gallery":
            self.action_analyze()

    def on_selection_list_selected_changed(self, event: SelectionList.SelectedChanged) -> None:
        chosen = [feature for feature in FEATURES if feature in event.selection_list.selected]
        if chosen == self.features:  # The list also reports its initial state.
            return
        self.features = chosen
        if self.config.demo:
            self.action_analyze()

    def on_select_changed(self, event: Select.Changed) -> None:
        kind = event.value if isinstance(event.value, str) else None
        self.query_one("#query").display = kind == "archive-search"
        if kind == "archive-search" and not self.query_one("#query", Input).value:
            self.query_one("#query").focus()
        elif kind:
            self.run_workflow(kind)

    def on_input_submitted(self, _: Input.Submitted) -> None:
        self.run_workflow("archive-search")

    # -- Work ----------------------------------------------------------------------------------

    def target(self) -> str:
        """The path to analyse. Bundled images need their real path in live mode."""
        if find_entry(self.current_image) and not self.config.demo:
            return str(get_gallery_path() / "images" / self.current_image)
        return self.current_image

    def action_analyze(self) -> None:
        if not self.features:
            self.say("Choose at least one feature.", error=True)
            return
        self.say(f"Analysing {self.current_image}…")
        self.analyze_in_background(self.target(), self.current_image, list(self.features))

    @work(thread=True, exclusive=True, group="analysis")
    def analyze_in_background(self, target: str, name: str, features: list[str]) -> None:
        try:
            report = self.client.analyze(target, features=features, document_type=self.config.document_type)
        except (VisionError, OSError, ValueError) as exc:
            self.call_from_thread(self.say, str(exc), error=True)
            return
        report.image_path = name
        self.call_from_thread(self.show_report, report)

    @work(thread=True, exclusive=True, group="workflow")
    def run_workflow(self, kind: str) -> None:
        query = self.query_one("#query", Input).value.strip()
        try:
            if kind == "archive-search":
                documents = [e["filename"] for e in load_manifest()["images"] if "document" in e["features"]]
                images = documents if self.config.demo else [self.target()]
                summary = archive_search_workflow(
                    self.client, images, query, document_type=self.config.document_type
                )
            elif kind == "receipt":
                summary = receipt_workflow(
                    self.client, self.target(), document_type=self.config.document_type
                )
            else:
                summary = WORKFLOWS[kind][1](self.client, self.target())
        except (VisionError, OSError, ValueError) as exc:
            self.call_from_thread(self.say, str(exc), error=True)
            return
        self.call_from_thread(self.query_one("#workflow-output", Static).update, workflow_body(kind, summary))

    # -- Display -------------------------------------------------------------------------------

    def say(self, message: str, *, error: bool = False) -> None:
        self.query_one("#status", Static).update(Text(message, style="bold red" if error else ""))

    def show_image(self) -> None:
        entry = find_entry(self.current_image)
        note = entry["description"] if entry else ""
        self.query_one("#caption", Static).update(
            Text.assemble((self.current_image, "bold"), "\n", (note, "dim"))
        )
        self.query_one("#preview", Preview).show(self.current_image, None)

    def visible_report(self) -> AnalysisReport | None:
        """The current report without detections under the threshold."""
        report = self.current_report
        if report is None or report.detection is None:
            return report
        kept = report.detection.above_threshold(self.threshold)
        return report.model_copy(update={"detection": report.detection.model_copy(update={"objects": kept})})

    def show_report(self, report: AnalysisReport) -> None:
        # Changing features on the same image is not a comparison worth keeping.
        if self.current_report is not None and self.current_report.image_path != report.image_path:
            self.previous_report = self.current_report
        self.current_report = report
        self.refresh_report()
        if self.previous_report is not None:
            self.query_one("#changes", Static).update(
                comparison_body(compare_reports(self.previous_report, report))
            )

    def refresh_report(self) -> None:
        report = self.visible_report()
        if report is None:
            return
        notices = [Text(notice, style="yellow") for notice in report.notices]
        self.query_one("#results", Static).update(Group(*notices, report_body(report)))
        self.query_one("#preview", Preview).show(report.image_path, report)
        entry = find_entry(report.image_path) if self.config.demo else None
        if entry is None:
            source = f"Live response in {report.elapsed_seconds:.2f} s."
        else:
            source = "Recorded OCI response."
            if credit := entry.get("credit"):
                source += f" Photo: {credit['author']}, {credit['license']}."
        hidden = f" Hiding detections below {self.threshold:.0%}." if self.threshold else ""
        self.say(source + hidden)

    def action_threshold(self, step: float) -> None:
        detection = self.current_report.detection if self.current_report else None
        if detection is None or not detection.objects:
            self.say("The threshold applies to detected objects, and there are none here.")
            return
        # Nothing scores below the floor, so moving through that range would look like a dead key.
        floor = math.floor(min(obj.confidence for obj in detection.objects) * 100) / 100
        self.threshold = min(round(max(self.threshold, floor) + step, 2), 1.0)
        if self.threshold <= floor:
            self.threshold = 0.0
        self.refresh_report()

    def action_export(self, kind: str) -> None:
        report = self.visible_report()
        if report is None:
            self.say("Analyse an image before saving.", error=True)
            return
        stem = Path(report.image_path).stem
        try:
            if kind == "json":
                path = write_json_report(report, f"{stem}_report.json")
            elif kind == "html":
                truth = load_truth(report.image_path) if self.config.demo and report.detection else None
                path = write_html_report(report, f"{stem}_report.html", demo=self.config.demo, truth=truth)
            else:
                path = save_overlay_image(report, report.image_path, f"{stem}_overlay.png")
        except OSError as exc:
            self.say(str(exc), error=True)
            return
        self.say(f"Wrote {path.resolve()}")


def capture_cockpit_screenshot(
    config: CockpitConfig, path: str | Path, size: tuple[int, int] = (150, 44)
) -> Path:
    """Run the cockpit without a terminal, wait until it settles, and save what it shows."""
    path = Path(path)

    async def capture() -> str:
        app = VisionCockpitApp(config)
        async with app.run_test(size=size) as pilot:
            while any(not worker.is_finished for worker in app.workers):
                await pilot.pause(0.02)
            await pilot.pause()
            return app.export_screenshot(title="oci-vision cockpit")

    svg = asyncio.run(capture())
    path.parent.mkdir(parents=True, exist_ok=True)
    # Rich numbers its element ids at random; pin them so the same screen gives the same file.
    path.write_text(re.sub(r"terminal-\d+", "terminal-cockpit", svg), encoding="utf-8")
    return path
