"""The overlay must put the right colour in the right place and leave everything else alone."""

from __future__ import annotations

from itertools import combinations

import pytest
from PIL import Image, ImageColor

from oci_vision import VisionClient
from oci_vision.core.marks import PALETTE, build_marks, class_colors
from oci_vision.core.models import (
    AnalysisReport,
    BoundingPolygon,
    ClassificationLabel,
    ClassificationResult,
    DetectedFace,
    DetectedObject,
    DetectionResult,
    FaceDetectionResult,
    FaceLandmark,
    Vertex,
)
from oci_vision.core.renderer import place_label, render_overlay

GREY = (100, 100, 100)


def _polygon(left: float, top: float, right: float, bottom: float) -> BoundingPolygon:
    corners = [(left, top), (right, top), (right, bottom), (left, bottom)]
    return BoundingPolygon(normalized_vertices=[Vertex(x=x, y=y) for x, y in corners])


def _detections(*objects: tuple[str, tuple[float, float, float, float]]) -> AnalysisReport:
    found = [
        DetectedObject(name=name, confidence=0.9, bounding_polygon=_polygon(*box)) for name, box in objects
    ]
    return AnalysisReport(image_path="a.jpg", detection=DetectionResult(model_version="1", objects=found))


def _photo(width: int = 640, height: int = 480) -> Image.Image:
    return Image.new("RGB", (width, height), GREY)


def _close(a, b, tolerance: int = 40) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


def test_box_edges_take_the_class_colour_and_the_inside_stays_clean():
    result = render_overlay(_photo(), _detections(("Dog", (0.25, 0.25, 0.75, 0.75))))

    assert _close(result.getpixel((320, 360)), ImageColor.getrgb(PALETTE[0]))
    assert result.getpixel((320, 240)) == GREY
    assert result.getpixel((20, 460)) == GREY


def test_input_is_untouched_and_rgba_becomes_rgb():
    photo = Image.new("RGBA", (64, 48), (*GREY, 255))
    before = photo.tobytes()
    assert render_overlay(photo, _detections(("Dog", (0.1, 0.1, 0.9, 0.9)))).mode == "RGB"
    assert photo.tobytes() == before


def test_empty_report_returns_the_same_pixels():
    photo = _photo()
    assert render_overlay(photo, AnalysisReport(image_path="a.jpg")).tobytes() == photo.tobytes()


def test_selected_features_limit_what_is_drawn():
    report = _detections(("Dog", (0.25, 0.25, 0.75, 0.75)))
    report.classification = ClassificationResult(
        model_version="1", labels=[ClassificationLabel(name="Dog", confidence=0.9)]
    )
    only_labels = render_overlay(_photo(), report, {"classification"})

    assert only_labels.getpixel((320, 360)) == GREY
    assert only_labels.getpixel((10, 10)) != GREY


def test_landmarks_are_drawn_where_they_are():
    face = DetectedFace(
        confidence=0.9,
        bounding_polygon=_polygon(0.2, 0.1, 0.8, 0.9),
        landmarks=[FaceLandmark(type="NOSE_TIP", x=0.5, y=0.5)],
    )
    report = AnalysisReport(image_path="a.jpg", faces=FaceDetectionResult(model_version="1", faces=[face]))
    assert _close(render_overlay(_photo(), report).getpixel((320, 240)), ImageColor.getrgb(PALETTE[1]))


@pytest.mark.parametrize("size", [(8, 8), (32, 3000), (3000, 32)])
def test_extreme_sizes_render(size):
    assert render_overlay(_photo(*size), _detections(("Dog", (0, 0, 1, 1)))).size == size


def test_labels_avoid_each_other_and_stay_on_the_canvas():
    taken = []
    for _ in range(4):  # Four results on exactly the same box.
        taken.append(place_label((10, 0, 210, 200), (80, 20), taken, (220, 220)))

    assert all(
        a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1] for a, b in combinations(taken, 2)
    )
    assert all(box[0] >= 0 and box[1] >= 0 and box[2] <= 220 and box[3] <= 220 for box in taken)


def test_a_class_has_one_colour_everywhere():
    report = VisionClient(demo=True).analyze("street_dogs.jpg")
    colors = class_colors(report)
    assert colors["Dog"] == PALETTE[0] and len(set(colors.values())) == len(colors) == 6
    assert all(mark.color == colors[mark.label] for mark in build_marks(report))


def test_results_without_geometry_are_skipped():
    empty = DetectedObject(
        name="Dog", confidence=0.9, bounding_polygon=BoundingPolygon(normalized_vertices=[])
    )
    report = AnalysisReport(image_path="a.jpg", detection=DetectionResult(model_version="1", objects=[empty]))
    assert build_marks(report) == []
