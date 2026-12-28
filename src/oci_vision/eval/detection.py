"""Detection metrics: greedy IoU matching, precision and recall, average precision, confusions."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from oci_vision.core.models import BoundingPolygon, DetectionResult, DetectionTruth


@dataclass(frozen=True, slots=True)
class Match:
    """What happened to one prediction. Indexes point into the original object lists."""

    prediction: int
    truth: int | None
    iou: float
    # The class actually there, when the box is right and only the label is wrong.
    confused_with: str | None = None


def intersection_over_union(a: BoundingPolygon, b: BoundingPolygon) -> float:
    ax1, ay1, ax2, ay2 = a.bounds
    bx1, by1, bx2, by2 = b.bounds
    width = min(ax2, bx2) - max(ax1, bx1)
    height = min(ay2, by2) - max(ay1, by1)
    if width <= 0 or height <= 0:
        return 0.0
    intersection = width * height
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - intersection
    return round(intersection / union, 6)


def evaluated_indexes(result: DetectionResult, truth: DetectionResult) -> list[int]:
    """Positions in *result* of the objects whose class *truth* labelled exhaustively."""
    classes = truth.evaluated_classes if isinstance(truth, DetectionTruth) else None
    return [i for i, obj in enumerate(result.objects) if classes is None or obj.name in classes]


def match_detections(
    prediction: DetectionResult, truth: DetectionResult, *, iou_threshold: float = 0.5
) -> list[Match]:
    """Match predictions to truth, highest confidence first; each true object is used once.

    Because higher scores choose first, dropping predictions below a confidence threshold never
    changes the matches above it. Threshold sweeps and the viewer's slider both rely on that.
    """
    if not 0 < iou_threshold <= 1:
        raise ValueError(f"The IoU threshold must be above 0 and at most 1, not {iou_threshold:g}.")
    labelled = evaluated_indexes(truth, truth)
    order = sorted(
        evaluated_indexes(prediction, truth),
        key=lambda i: prediction.objects[i].confidence,
        reverse=True,
    )
    used: set[int] = set()
    matches = []
    for i in order:
        predicted = prediction.objects[i]
        overlaps = [
            (intersection_over_union(predicted.bounding_polygon, truth.objects[j].bounding_polygon), j)
            for j in labelled
        ]
        same = [(iou, j) for iou, j in overlaps if j not in used and truth.objects[j].name == predicted.name]
        iou, best = max(same, default=(0.0, None), key=lambda pair: pair[0])
        if best is not None and iou >= iou_threshold:
            used.add(best)
            matches.append(Match(i, best, iou))
            continue
        iou, other = max(overlaps, default=(0.0, None), key=lambda pair: pair[0])
        actual = truth.objects[other].name if other is not None and iou >= iou_threshold else None
        matches.append(Match(i, None, iou, actual if actual != predicted.name else None))
    return matches


def _scores(true_positives: int, predicted: int, actual: int) -> dict[str, float | None]:
    # Precision is the share of predictions that are right, so without predictions there is none.
    precision = true_positives / predicted if predicted else None
    recall = true_positives / actual if actual else 0.0
    f1 = 2 * true_positives / (predicted + actual) if predicted + actual else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def _average_precision(hits: list[bool], actual: int) -> float:
    """All-point interpolated AP over hits ordered by falling confidence."""
    if not actual:
        return 0.0
    precisions, correct = [], 0
    for rank, hit in enumerate(hits, 1):
        correct += hit
        precisions.append(correct / rank)
    for i in range(len(precisions) - 2, -1, -1):
        precisions[i] = max(precisions[i], precisions[i + 1])
    return sum(p for p, hit in zip(precisions, hits) if hit) / actual


def evaluate_detection_result(
    prediction: DetectionResult, truth: DetectionResult, *, iou_threshold: float = 0.5
) -> dict[str, Any]:
    matches = match_detections(prediction, truth, iou_threshold=iou_threshold)
    hits = [m for m in matches if m.truth is not None]
    labelled = Counter(truth.objects[i].name for i in evaluated_indexes(truth, truth))

    per_class = {}
    for name in sorted(labelled.keys() | {prediction.objects[m.prediction].name for m in matches}):
        own = [m.truth is not None for m in matches if prediction.objects[m.prediction].name == name]
        actual = labelled[name]
        per_class[name] = {
            "truth": actual,
            "predicted": len(own),
            "true_positives": sum(own),
            **_scores(sum(own), len(own), actual),
            "average_precision": _average_precision(own, actual),
        }

    return {
        "true_positives": len(hits),
        "false_positives": len(matches) - len(hits),
        "false_negatives": labelled.total() - len(hits),
        **_scores(len(hits), len(matches), labelled.total()),
        "mean_iou": sum(m.iou for m in hits) / len(hits) if hits else 0.0,
        "iou_threshold": iou_threshold,
        "per_class": per_class,
        "confusions": [
            {
                "predicted": prediction.objects[m.prediction].name,
                "actual": m.confused_with,
                "confidence": prediction.objects[m.prediction].confidence,
                "iou": m.iou,
            }
            for m in matches
            if m.confused_with
        ],
    }


def threshold_sweep(
    prediction: DetectionResult,
    truth: DetectionResult,
    *,
    thresholds: list[float] | None = None,
    iou_threshold: float = 0.5,
) -> list[dict[str, Any]]:
    """Precision, recall and F1 at each confidence threshold (default: every distinct score)."""
    matches = match_detections(prediction, truth, iou_threshold=iou_threshold)
    scored = [(prediction.objects[m.prediction].confidence, m.truth is not None) for m in matches]
    actual = len(evaluated_indexes(truth, truth))
    results = []
    for threshold in sorted({score for score, _ in scored}) if thresholds is None else thresholds:
        kept = [hit for score, hit in scored if score >= threshold]
        results.append(
            {
                "threshold": threshold,
                "true_positives": sum(kept),
                "false_positives": len(kept) - sum(kept),
                "false_negatives": actual - sum(kept),
                **_scores(sum(kept), len(kept), actual),
            }
        )
    return results
