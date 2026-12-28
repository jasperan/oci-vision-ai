from __future__ import annotations

import random

import pytest

from oci_vision import VisionClient
from oci_vision.core.models import BoundingPolygon, DetectedObject, DetectionResult, DetectionTruth, Vertex
from oci_vision.eval.detection import evaluate_detection_result, intersection_over_union, threshold_sweep
from oci_vision.eval.reports import render_eval_report
from oci_vision.viewer import load_truth


def _box(x1: float, y1: float, x2: float, y2: float) -> BoundingPolygon:
    return BoundingPolygon(
        normalized_vertices=[
            Vertex(x=x1, y=y1),
            Vertex(x=x2, y=y1),
            Vertex(x=x2, y=y2),
            Vertex(x=x1, y=y2),
        ]
    )


def test_intersection_over_union_identical_boxes():
    box = _box(0.1, 0.1, 0.4, 0.4)
    assert intersection_over_union(box, box) == 1.0


def test_evaluate_detection_result_counts_tp_fp_fn():
    prediction = DetectionResult(
        model_version="1.0",
        objects=[
            DetectedObject(name="Dog", confidence=0.95, bounding_polygon=_box(0.1, 0.1, 0.4, 0.4)),
            DetectedObject(name="Cat", confidence=0.85, bounding_polygon=_box(0.6, 0.6, 0.9, 0.9)),
        ],
    )
    truth = DetectionResult(
        model_version="1.0",
        objects=[
            DetectedObject(name="Dog", confidence=1.0, bounding_polygon=_box(0.1, 0.1, 0.4, 0.4)),
            DetectedObject(name="Bird", confidence=1.0, bounding_polygon=_box(0.2, 0.6, 0.4, 0.8)),
        ],
    )

    metrics = evaluate_detection_result(prediction, truth, iou_threshold=0.5)

    assert metrics["true_positives"] == 1
    assert metrics["false_positives"] == 1
    assert metrics["false_negatives"] == 1
    assert metrics["precision"] == 0.5
    assert metrics["recall"] == 0.5


def test_threshold_sweep_returns_multiple_points():
    prediction = DetectionResult(
        model_version="1.0",
        objects=[
            DetectedObject(name="Dog", confidence=0.95, bounding_polygon=_box(0.1, 0.1, 0.4, 0.4)),
            DetectedObject(name="Dog", confidence=0.55, bounding_polygon=_box(0.5, 0.5, 0.8, 0.8)),
        ],
    )
    truth = DetectionResult(
        model_version="1.0",
        objects=[
            DetectedObject(name="Dog", confidence=1.0, bounding_polygon=_box(0.1, 0.1, 0.4, 0.4)),
            DetectedObject(name="Dog", confidence=1.0, bounding_polygon=_box(0.5, 0.5, 0.8, 0.8)),
        ],
    )

    points = threshold_sweep(prediction, truth, thresholds=[0.5, 0.9])

    assert [point["threshold"] for point in points] == [0.5, 0.9]
    assert points[0]["recall"] == 1.0
    assert points[1]["recall"] == 0.5


def _result(*objects: tuple[str, float, tuple[float, float, float, float]]) -> DetectionResult:
    return DetectionResult(
        model_version="1",
        objects=[DetectedObject(name=n, confidence=c, bounding_polygon=_box(*box)) for n, c, box in objects],
    )


def test_right_box_with_the_wrong_label_is_a_confusion():
    metrics = evaluate_detection_result(
        _result(("Bull", 0.95, (0, 0, 0.5, 0.5)), ("Cat", 0.9, (0.6, 0.6, 0.9, 0.9))),
        _result(("Dog", 1, (0, 0, 0.5, 0.5))),
    )

    assert [(c["predicted"], c["actual"]) for c in metrics["confusions"]] == [("Bull", "Dog")]
    assert (metrics["false_positives"], metrics["false_negatives"], metrics["f1"]) == (2, 1, 0.0)


def test_classes_nobody_labelled_are_not_counted_as_wrong():
    truth = DetectionTruth(objects=_result(("Dog", 1, (0, 0, 0.5, 0.5))).objects, evaluated_classes=["Dog"])
    prediction = _result(("Dog", 0.9, (0, 0, 0.5, 0.5)), ("Tree", 0.9, (0.5, 0, 1, 1)))

    assert evaluate_detection_result(prediction, truth)["precision"] == 1.0
    truth.evaluated_classes = None
    assert evaluate_detection_result(prediction, truth)["precision"] == 0.5


def test_labelled_objects_outside_the_evaluated_classes_are_not_missed():
    dog, car = ("Dog", 0.9, (0, 0, 0.5, 0.5)), ("Car", 0.9, (0.5, 0.5, 1, 1))
    truth = DetectionTruth(objects=_result(dog, car).objects, evaluated_classes=["Dog"])
    metrics = evaluate_detection_result(_result(dog, car), truth)

    assert (metrics["false_negatives"], metrics["recall"], list(metrics["per_class"])) == (0, 1.0, ["Dog"])
    assert threshold_sweep(_result(dog, car), truth)[0]["false_negatives"] == 0


def test_precision_is_unknown_without_predictions():
    metrics = evaluate_detection_result(_result(), _result(("Dog", 1, (0, 0, 0.5, 0.5))))

    assert (metrics["precision"], metrics["recall"], metrics["f1"]) == (None, 0.0, 0.0)
    assert "<td>n/a</td>" in render_eval_report("detection", metrics)


@pytest.mark.parametrize("threshold", [0, -0.1, 1.1, float("nan")])
def test_an_iou_threshold_that_accepts_anything_or_nothing_is_refused(threshold):
    with pytest.raises(ValueError, match="IoU threshold"):
        evaluate_detection_result(_result(), _result(), iou_threshold=threshold)


def test_one_object_cannot_be_found_twice():
    box = (0, 0, 0.5, 0.5)
    metrics = evaluate_detection_result(
        _result(("Dog", 0.9, box), ("Dog", 0.8, box)), _result(("Dog", 1, box))
    )

    assert (metrics["true_positives"], metrics["false_positives"]) == (1, 1)
    assert metrics["confusions"] == []


def test_average_precision_rewards_ranking_hits_first():
    truth = _result(("Dog", 1, (0, 0, 0.4, 0.4)), ("Dog", 1, (0.5, 0.5, 0.9, 0.9)))

    def ap(first_hit: float, miss: float, second_hit: float) -> float:
        prediction = _result(
            ("Dog", first_hit, (0, 0, 0.4, 0.4)),
            ("Dog", miss, (0.0, 0.6, 0.2, 0.8)),
            ("Dog", second_hit, (0.5, 0.5, 0.9, 0.9)),
        )
        return evaluate_detection_result(prediction, truth)["per_class"]["Dog"]["average_precision"]

    assert ap(0.9, 0.1, 0.8) == 1.0
    assert ap(0.9, 0.8, 0.7) == pytest.approx((1 + 2 / 3) / 2)


def test_filtering_by_threshold_never_changes_the_matches_that_remain():
    """The sweep and the viewer's slider both match once and filter afterwards."""
    rng = random.Random(7)

    def scene(count: int) -> DetectionResult:
        objects = []
        for _ in range(count):
            x, y = rng.random() * 0.6, rng.random() * 0.6
            objects.append((rng.choice(["Dog", "Cat"]), rng.random(), (x, y, x + 0.3, y + 0.3)))
        return _result(*objects)

    for _ in range(40):
        prediction, truth = scene(12), scene(8)
        for point in threshold_sweep(prediction, truth, iou_threshold=0.3):
            kept = DetectionResult(model_version="1", objects=prediction.above_threshold(point["threshold"]))
            rescored = evaluate_detection_result(kept, truth, iou_threshold=0.3)
            for key in ("true_positives", "false_positives", "false_negatives", "f1"):
                assert rescored[key] == point[key]


def test_recorded_response_against_hand_labels():
    prediction = VisionClient(demo=True).detect_objects("waterhole.jpg")
    metrics = evaluate_detection_result(prediction, load_truth("waterhole.jpg"))

    assert (metrics["true_positives"], metrics["false_positives"], metrics["false_negatives"]) == (5, 3, 6)
    assert {(c["predicted"], c["actual"]) for c in metrics["confusions"]} == {
        ("Camel", "Elephant"),
        ("Giraffe", "Deer"),
    }


def test_hand_labels_need_no_confidence():
    corners = [{"x": x, "y": y} for x, y in ((0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5))]
    truth = DetectionTruth.model_validate(
        {"objects": [{"name": "Dog", "bounding_polygon": {"normalized_vertices": corners}}]}
    )
    assert evaluate_detection_result(_result(("Dog", 0.9, (0, 0, 0.5, 0.5))), truth)["f1"] == 1.0
