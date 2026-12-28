"""Flatten a report into drawable marks.

The PNG overlay, the terminal preview and the HTML viewer all draw the same list, so a class has
one colour and an object has one caption no matter where you look at it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from oci_vision.core.models import AnalysisReport, BoundingPolygon

# Light enough to carry dark label text, and far enough apart to tell on a busy photo.
PALETTE = ("#ffd23f", "#4cc9f0", "#ff7ab6", "#8ce99a", "#ff9f5a", "#c0a6ff", "#5eead4", "#f1f0ea")

# Documents are mostly white paper, so they need deeper colours than photos do.
_FEATURE_COLORS = {
    "text": PALETTE[0],
    "faces": PALETTE[1],
    "field": "#2fc27a",
    "cell": "#8f7bff",
    "table": "#8f7bff",
}


@dataclass(slots=True)
class Mark:
    id: str
    feature: str
    kind: str  # object, line, face, field, table or cell
    label: str
    confidence: float
    color: str
    polygon: list[tuple[float, float]]
    detail: str = ""
    # Short text drawn on the image. Empty when a caption would cover what it describes.
    caption: str = ""
    points: list[tuple[float, float, str]] = field(default_factory=list)
    page: int = 1
    key: str = ""  # The service's name for a field, such as InvoiceTotal.
    index: int = -1  # Position in document.fields or detection.objects.
    cell: tuple[int, int, int] | None = None  # (table, row, column)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def class_colors(report: AnalysisReport) -> dict[str, str]:
    """Give each detected class a colour, in order of first appearance."""
    names = dict.fromkeys(obj.name for obj in (report.detection.objects if report.detection else []))
    return {name: PALETTE[i % len(PALETTE)] for i, name in enumerate(names)}


def percent(confidence: float) -> str:
    return f"{confidence * 100:.1f}%"


def build_marks(report: AnalysisReport, features: set[str] | None = None, page: int = 1) -> list[Mark]:
    """List every result located on *page*, in drawing order. Classification has no location."""
    wanted = set(report.available_features) if features is None else features
    marks: list[Mark] = []

    def add(
        feature: str, kind: str, label: str, confidence: float, polygon: BoundingPolygon | None, **extra: Any
    ) -> None:
        if polygon is None or len(polygon.normalized_vertices) < 3:
            return
        color = extra.pop("color", None) or _FEATURE_COLORS[kind if feature == "document" else feature]
        points = [(v.x, v.y) for v in polygon.normalized_vertices]
        marks.append(Mark(f"{kind}-{len(marks)}", feature, kind, label, confidence, color, points, **extra))

    if report.document and "document" in wanted:
        for number, table in enumerate(report.document.tables):
            if table.page != page:
                continue
            add(
                "document",
                "table",
                f"Table, {table.row_count} × {table.column_count}",
                table.confidence,
                table.bounding_polygon,
                page=page,
            )
            for cell in table.cells:
                add(
                    "document",
                    "cell",
                    cell.text,
                    cell.confidence,
                    cell.bounding_polygon,
                    detail=f"Row {cell.row + 1}, column {cell.column + 1}",
                    page=page,
                    cell=(number, cell.row, cell.column),
                )
        for index, item in enumerate(report.document.fields):
            if item.page != page:
                continue
            add(
                "document",
                "field",
                item.title,
                item.confidence,
                item.bounding_polygon,
                detail=item.value,
                caption=item.title,
                page=page,
                key=item.label,
                index=index,
            )
    if report.text and "text" in wanted:
        for line in report.text.lines:
            add("text", "line", line.text, line.confidence, line.bounding_polygon)
    if report.detection and "detection" in wanted:
        colors = class_colors(report)
        for index, obj in enumerate(report.detection.objects):
            add(
                "detection",
                "object",
                obj.name,
                obj.confidence,
                obj.bounding_polygon,
                color=colors[obj.name],
                detail=obj.bounding_polygon.position.replace("-", " "),
                caption=f"{obj.name} {percent(obj.confidence)}",
                index=index,
            )
    if report.faces and "faces" in wanted:
        for number, face in enumerate(report.faces.faces, 1):
            quality = "" if face.quality_score is None else f", quality {percent(face.quality_score)}"
            add(
                "faces",
                "face",
                f"Face {number}",
                face.confidence,
                face.bounding_polygon,
                detail=f"{len(face.landmarks)} landmarks{quality}",
                caption=f"Face {number} {percent(face.confidence)}",
                points=[(p.x, p.y, p.type) for p in face.landmarks],
            )
    return marks
