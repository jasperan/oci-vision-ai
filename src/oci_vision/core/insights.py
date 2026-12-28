from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from typing import Any

from oci_vision.core.marks import percent
from oci_vision.core.models import (
    AnalysisReport,
    DetectedObject,
    DetectionResult,
    DocumentResult,
    DocumentTable,
)
from oci_vision.eval.detection import intersection_over_union
from oci_vision.eval.text import normalized_edit_distance

LOW_CONFIDENCE = 0.85


def _is_kind_of(name: str, other: str, parents: dict[str, list[str]]) -> bool:
    """Whether *other* is above *name* in the service's class hierarchy."""
    seen, queue = {name}, [name]
    while queue:
        for parent in parents.get(queue.pop(), []):
            if parent == other:
                return True
            if parent not in seen:
                seen.add(parent)
                queue.append(parent)
    return False


def _contested(detection: DetectionResult | None, iou_threshold: float) -> list[tuple[int, int]]:
    if detection is None:
        return []
    objects, parents = detection.objects, detection.parents
    order = sorted(range(len(objects)), key=lambda i: objects[i].confidence, reverse=True)
    return [
        (i, j)
        for rank, i in enumerate(order)
        for j in order[rank + 1 :]
        if objects[i].name != objects[j].name
        and intersection_over_union(objects[i].bounding_polygon, objects[j].bounding_polygon) >= iou_threshold
        and not _is_kind_of(objects[i].name, objects[j].name, parents)
        and not _is_kind_of(objects[j].name, objects[i].name, parents)
    ]


def contested_boxes(
    detection: DetectionResult | None, *, iou_threshold: float = 0.8
) -> list[tuple[DetectedObject, DetectedObject]]:
    """Pairs of detections that give one place two conflicting labels, higher score first.

    This needs no ground truth. A van is also a car, so a class and its ancestor in the response's
    own hierarchy agree; any other two classes on the same box deserve a look.
    """
    return [(detection.objects[i], detection.objects[j]) for i, j in _contested(detection, iou_threshold)]


def review_items(detection: DetectionResult | None) -> list[dict[str, Any]]:
    """Reasons a person should look at this result, with positions in ``detection.objects``."""
    if detection is None:
        return []
    objects = detection.objects
    items = [
        {
            "kind": "contested",
            "text": "One box, two labels: "
            + " and ".join(f"{objects[i].name} {percent(objects[i].confidence)}" for i in pair),
            "objects": list(pair),
        }
        for pair in _contested(detection, 0.8)
    ]
    return items + [
        {
            "kind": "low_confidence",
            "text": f"Low confidence: {obj.name} {percent(obj.confidence)}, "
            + obj.bounding_polygon.position.replace("-", " "),
            "objects": [i],
        }
        for i, obj in enumerate(objects)
        if obj.confidence < LOW_CONFIDENCE
    ]


def review_flags(detection: DetectionResult | None) -> list[str]:
    """The text of every review item."""
    return [item["text"] for item in review_items(detection)]


def summarize_report(report: AnalysisReport) -> dict[str, Any]:
    classification = (
        report.classification.labels[0].name
        if report.classification and report.classification.labels
        else "—"
    )
    top_confidence = (
        report.classification.labels[0].confidence_pct
        if report.classification and report.classification.labels
        else None
    )
    object_counts = Counter(obj.name for obj in (report.detection.objects if report.detection else []))
    document_fields = {
        field.label: field.value for field in (report.document.fields if report.document else [])
    }

    return {
        "image": report.image_path,
        "features": list(report.available_features),
        "feature_count": len(report.available_features),
        "top_label": classification,
        "top_confidence_pct": top_confidence,
        "object_count": sum(object_counts.values()),
        "object_counts": dict(object_counts),
        "ocr_line_count": len(report.text.lines) if report.text else 0,
        "ocr_preview": (report.text.full_text[:120] if report.text and report.text.full_text else ""),
        "face_count": len(report.faces.faces) if report.faces else 0,
        "document_field_count": len(report.document.fields) if report.document else 0,
        "document_fields": document_fields,
        "document_table_count": len(report.document.tables) if report.document else 0,
        "elapsed_seconds": report.elapsed_seconds,
    }


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")


def report_insights(report: AnalysisReport) -> list[str]:
    summary = summarize_report(report)
    lines: list[str] = []

    if report.classification and report.classification.labels:
        lines.append(
            f"Top label: {summary['top_label']} ({percent(report.classification.labels[0].confidence)})"
        )
    if summary["object_count"]:
        counts = ", ".join(
            f"{name} {count}" for name, count in Counter(summary["object_counts"]).most_common()
        )
        lines.append(f"{_count(summary['object_count'], 'object')}: {counts}")
        lines += review_flags(report.detection)[:3]
    if report.text:
        lines.append(f"{_count(summary['ocr_line_count'], 'text line')}")
    if report.faces:
        lines.append(f"{_count(summary['face_count'], 'face')}")
    if report.document:
        lines.append(
            f"{_count(summary['document_field_count'], 'field')} and {_count(summary['document_table_count'], 'table')}"
        )
    return lines or ["Nothing found."]


def _align(
    left: Sequence[Any], right: Sequence[Any], score: Callable[[Any, Any], int]
) -> list[tuple[int | None, int | None]]:
    """Pair up two lists in order for the highest total score. ``None`` marks an item with no partner.

    A score of 0 means the two cannot be the same thing.
    """
    scores = [[score(a, b) for b in right] for a in left]
    best = [[0] * (len(right) + 1) for _ in range(len(left) + 1)]
    for i in reversed(range(len(left))):
        for j in reversed(range(len(right))):
            paired = best[i + 1][j + 1] + scores[i][j] if scores[i][j] else 0
            best[i][j] = max(paired, best[i + 1][j], best[i][j + 1])
    pairs: list[tuple[int | None, int | None]] = []
    i = j = 0
    while i < len(left) and j < len(right):
        if scores[i][j] and best[i][j] == best[i + 1][j + 1] + scores[i][j]:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            pairs.append((i, None))
            i += 1
        else:
            pairs.append((None, j))
            j += 1
    return pairs + [(n, None) for n in range(i, len(left))] + [(None, n) for n in range(j, len(right))]


def _field_changes(left: DocumentResult, right: DocumentResult) -> list[dict[str, Any]]:
    """Fields that differ, matched by label. Repeats of a label are matched in order."""

    def by_label(document: DocumentResult) -> dict[str, list[int]]:
        groups: dict[str, list[int]] = {}
        for index, item in enumerate(document.fields):
            groups.setdefault(item.label, []).append(index)
        return groups

    before, after = by_label(left), by_label(right)
    changes = []
    for label in sorted(before.keys() | after.keys()):
        olds = [left.fields[i] for i in before.get(label, [])]
        news = [right.fields[i] for i in after.get(label, [])]
        for i, j in _align(olds, news, lambda a, b: 2 if a.value == b.value else 1):
            old, new = None if i is None else olds[i], None if j is None else news[j]
            if old and new and old.value == new.value:
                continue
            changes.append(
                {
                    "label": label,
                    "title": (new or old).title,
                    "left": old.value if old else None,
                    "right": new.value if new else None,
                    # Positions in document.fields.
                    "left_index": before[label][i] if old else None,
                    "right_index": after[label][j] if new else None,
                }
            )
    return changes


Row = dict[int, str]  # Column to text.


def _rows(table: DocumentTable) -> dict[int, Row]:
    rows: dict[int, Row] = {}
    for cell in sorted(table.cells, key=lambda cell: (cell.row, cell.column)):
        rows.setdefault(cell.row, {})[cell.column] = cell.text
    return rows


def _row_name(row: Row) -> str:
    """What the row is about, such as the name of the line item: its first cell with words in it."""
    return next((text for text in row.values() if any(c.isalpha() for c in text)), row.get(0, ""))


def _row_score(left: Row, right: Row) -> int:
    equal = sum(bool(text) and right.get(column) == text for column, text in left.items())
    width = max(len(left), len(right))
    if _row_name(left) and _row_name(left) == _row_name(right):
        return equal + width
    return equal if 2 * equal >= width else 0


def _table_score(left: DocumentTable, right: DocumentTable) -> int:
    shared = {cell.text for cell in left.cells} & {cell.text for cell in right.cells}
    return len(shared - {""}) + (left.header_rows == right.header_rows)


def _table_changes(left: list[DocumentTable], right: list[DocumentTable]) -> list[dict[str, Any]]:
    """What differs between two lists of tables. ``kind`` is cell, or a whole row or table.

    ``table``, ``row`` and ``column`` point into the right-hand document where they can, and into
    the left-hand one for something that was removed.
    """
    changes: list[dict[str, Any]] = []

    def add(
        kind: str,
        tables: tuple[int | None, int | None],
        rows: tuple[int | None, int | None],
        column: int,
        header: str,
        row_label: str,
        texts: tuple[str | None, str | None],
    ) -> None:
        changes.append(
            {
                "kind": kind,
                "table": tables[0] if tables[1] is None else tables[1],
                "row": (rows[0] or 0) if rows[1] is None else rows[1],
                "column": column,
                "header": header,
                "row_label": row_label,
                "left": texts[0],
                "right": texts[1],
                "left_table": tables[0],
                "right_table": tables[1],
                "left_row": rows[0],
                "right_row": rows[1],
            }
        )

    for pair in _align(left, right, _table_score):
        old = None if pair[0] is None else left[pair[0]]
        new = None if pair[1] is None else right[pair[1]]
        if old is None or new is None:
            sizes = [f"{t.row_count} × {t.column_count}" if t else None for t in (old, new)]
            number = (pair[0] if pair[1] is None else pair[1]) + 1
            add("table", pair, (None, None), 0, "whole table", f"Table {number}", (sizes[0], sizes[1]))
            continue
        before, after = _rows(old), _rows(new)
        old_numbers, new_numbers = list(before), list(after)
        headers = new.header_rows or old.header_rows
        for i, j in _align(list(before.values()), list(after.values()), _row_score):
            rows = (None if i is None else old_numbers[i], None if j is None else new_numbers[j])
            a, b = before.get(rows[0], {}), after.get(rows[1], {})
            name = _row_name(b or a)
            if i is None or j is None:
                texts = [", ".join(filter(None, row.values())) if row else None for row in (a, b)]
                add("row", pair, rows, 0, "whole row", name, (texts[0], texts[1]))
                continue
            for column in sorted(a.keys() | b.keys()):
                if (a.get(column) or "") != (b.get(column) or ""):
                    header = headers[column] if column < len(headers) else ""
                    add("cell", pair, rows, column, header, name, (a.get(column), b.get(column)))
    return changes


def _object_changes(left: DetectionResult | None, right: DetectionResult | None) -> list[dict[str, Any]]:
    """Places whose labels differ, for two images of the same scene.

    Images of different scenes have no places in common, so most objects find no partner there. Then
    this returns nothing, and only the counts can be compared.
    """
    if left is None or right is None:
        return []
    boxes = [(0, i, obj) for i, obj in enumerate(left.objects)]
    boxes += [(1, j, obj) for j, obj in enumerate(right.objects)]

    # Overlapping boxes are one place, whether they come from both images or are two labels on one.
    places: list[list[tuple[int, int, DetectedObject]]] = []
    for box in boxes:
        same = [
            place
            for place in places
            if any(
                intersection_over_union(box[2].bounding_polygon, o.bounding_polygon) >= 0.5 for *_, o in place
            )
        ]
        places = [place for place in places if place not in same] + [
            [box, *(b for place in same for b in place)]
        ]
    matched = sum(len({image for image, *_ in place}) == 2 for place in places)
    if 3 * matched < min(len(left.objects), len(right.objects)) or not matched:
        return []

    def side(detection: DetectionResult, indexes: set[int]) -> str | None:
        found = sorted((detection.objects[i] for i in indexes), key=lambda o: o.confidence, reverse=True)
        return ", ".join(f"{o.name} {percent(o.confidence)}" for o in found) or None

    changes = []
    for place in places:
        a, b = ({i for image, i, _ in place if image == which} for which in (0, 1))
        if {left.objects[i].name for i in a} != {right.objects[j].name for j in b}:
            anchor = left.objects[min(a)] if a else right.objects[min(b)]
            changes.append(
                {
                    "where": anchor.bounding_polygon.position.replace("-", " "),
                    "left": side(left, a),
                    "right": side(right, b),
                    "left_indexes": sorted(a),
                    "right_indexes": sorted(b),
                }
            )
    # A changed label says more than a box that came or went.
    return sorted(changes, key=lambda c: c["left"] is None or c["right"] is None)


def compare_reports(left: AnalysisReport, right: AnalysisReport) -> dict[str, Any]:
    left_summary = summarize_report(left)
    right_summary = summarize_report(right)

    left_features = set(left_summary["features"])
    right_features = set(right_summary["features"])

    # An absent feature was not looked for, which is different from finding nothing. Only features
    # both reports have can differ.
    shared = left_features & right_features
    left_counts, right_counts = left_summary["object_counts"], right_summary["object_counts"]
    object_deltas = [
        {
            "name": name,
            "left": left_counts.get(name, 0),
            "right": right_counts.get(name, 0),
            "delta": right_counts.get(name, 0) - left_counts.get(name, 0),
        }
        for name in sorted(left_counts.keys() | right_counts.keys())
        if "detection" in shared
    ]

    field_changes, table_changes = [], []
    if left.document and right.document:
        field_changes = _field_changes(left.document, right.document)
        table_changes = _table_changes(left.document.tables, right.document.tables)

    ocr_similarity = None
    if left.text and right.text:
        ocr_similarity = 1.0 - normalized_edit_distance(left.text.full_text, right.text.full_text)

    return {
        "left_image": left.image_path,
        "right_image": right.image_path,
        "shared_features": sorted(shared),
        "left_only_features": sorted(left_features - right_features),
        "right_only_features": sorted(right_features - left_features),
        "top_label_change": {
            "left": left_summary["top_label"],
            "right": right_summary["top_label"],
            "changed": left_summary["top_label"] != right_summary["top_label"],
        },
        "object_count_delta": right_summary["object_count"] - left_summary["object_count"],
        "object_deltas": object_deltas,
        "object_changes": _object_changes(left.detection, right.detection),
        "ocr_similarity": ocr_similarity,
        "ocr_line_delta": right_summary["ocr_line_count"] - left_summary["ocr_line_count"],
        "face_count_delta": right_summary["face_count"] - left_summary["face_count"],
        "document_field_delta": right_summary["document_field_count"] - left_summary["document_field_count"],
        "document_field_changes": field_changes,
        "document_table_changes": table_changes,
        "left_summary": left_summary,
        "right_summary": right_summary,
    }


def summarize_batch(reports: list[AnalysisReport]) -> dict[str, Any]:
    label_counts = Counter()
    object_counts = Counter()
    feature_coverage = Counter()
    total_faces = 0
    total_ocr_lines = 0
    total_document_fields = 0

    summaries = [summarize_report(report) for report in reports]
    for summary in summaries:
        if summary["top_label"] != "—":
            label_counts[summary["top_label"]] += 1
        object_counts.update(summary["object_counts"])
        feature_coverage.update(summary["features"])
        total_faces += summary["face_count"]
        total_ocr_lines += summary["ocr_line_count"]
        total_document_fields += summary["document_field_count"]

    return {
        "report_count": len(reports),
        "feature_coverage": dict(feature_coverage),
        "top_labels": dict(label_counts.most_common(5)),
        "object_counts": dict(object_counts.most_common(10)),
        "total_faces": total_faces,
        "total_ocr_lines": total_ocr_lines,
        "total_document_fields": total_document_fields,
        "reports": summaries,
    }
