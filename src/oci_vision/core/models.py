"""Pydantic v2 response models for all OCI Vision API result types."""

from __future__ import annotations

import re
from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict, computed_field

FEATURES = ("classification", "detection", "text", "faces", "document")
_ALIASES = {"ocr": "text", "objects": "detection", "labels": "classification"}


def parse_features(features: str | Iterable[str] | None = "all") -> list[str]:
    """Resolve a feature selection to canonical names, in canonical order.

    Accepts ``"all"``, a comma-separated string, or any iterable of names, and raises
    ``ValueError`` on an unknown name instead of quietly analysing less than was asked.
    """
    if features is None:
        return list(FEATURES)
    parts = features.split(",") if isinstance(features, str) else features
    names = {part.strip().lower() for part in parts} - {""}
    if names == {"all"}:
        return list(FEATURES)
    if not names:
        raise ValueError("Select at least one feature.")
    names = {_ALIASES.get(name, name) for name in names}
    if unknown := sorted(names - set(FEATURES)):
        raise ValueError(f"Unknown feature: {', '.join(unknown)}. Choose from {', '.join(FEATURES)}.")
    return [name for name in FEATURES if name in names]


class Vertex(BaseModel):
    x: float
    y: float


class BoundingPolygon(BaseModel):
    normalized_vertices: list[Vertex]

    @computed_field
    @property
    def center(self) -> tuple[float, float]:
        if not self.normalized_vertices:
            return (0.0, 0.0)
        xs = [v.x for v in self.normalized_vertices]
        ys = [v.y for v in self.normalized_vertices]
        return (sum(xs) / len(xs), sum(ys) / len(ys))

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """Axis-aligned ``(left, top, right, bottom)`` in normalized units."""
        xs = [v.x for v in self.normalized_vertices] or [0.0]
        ys = [v.y for v in self.normalized_vertices] or [0.0]
        return min(xs), min(ys), max(xs), max(ys)

    @property
    def position(self) -> str:
        """Where the centre sits on a 3x3 grid, such as ``"top-left"``."""
        cx, cy = self.center
        col = "left" if cx < 0.33 else ("right" if cx > 0.66 else "center")
        row = "top" if cy < 0.33 else ("bottom" if cy > 0.66 else "center")
        if row == "center":
            return col
        return row if col == "center" else f"{row}-{col}"

    def to_pixels(self, img_w: int, img_h: int) -> list[tuple[int, int]]:
        return [(int(v.x * img_w), int(v.y * img_h)) for v in self.normalized_vertices]


class ClassificationLabel(BaseModel):
    name: str
    confidence: float

    @computed_field
    @property
    def confidence_pct(self) -> float:
        return round(self.confidence * 100, 2)


class ClassificationResult(BaseModel):
    model_version: str
    labels: list[ClassificationLabel]

    def above_threshold(self, threshold: float = 0.9) -> list[ClassificationLabel]:
        return [label for label in self.labels if label.confidence >= threshold]


class DetectedObject(BaseModel):
    name: str
    confidence: float
    bounding_polygon: BoundingPolygon

    @computed_field
    @property
    def confidence_pct(self) -> float:
        return round(self.confidence * 100, 2)


class DetectionResult(BaseModel):
    model_version: str
    objects: list[DetectedObject]
    # The service's class hierarchy, such as {"Van": ["Car"]}.
    parents: dict[str, list[str]] = {}

    def above_threshold(self, threshold: float = 0.8) -> list[DetectedObject]:
        return [o for o in self.objects if o.confidence >= threshold]


class LabelledObject(DetectedObject):
    model_config = ConfigDict(from_attributes=True)

    confidence: float = 1.0  # A person drew it, so the file does not have to say.


class DetectionTruth(DetectionResult):
    """Hand-labelled objects, plus the classes that were exhaustively labelled.

    A prediction whose class is not in ``evaluated_classes`` is ignored rather than counted as
    wrong, because nobody checked whether it is there. ``None`` evaluates every class.
    """

    model_version: str = "hand-labelled"
    objects: list[LabelledObject]
    evaluated_classes: list[str] | None = None
    note: str = ""


class TextWord(BaseModel):
    text: str
    confidence: float
    bounding_polygon: BoundingPolygon


class TextLine(BaseModel):
    text: str
    confidence: float
    bounding_polygon: BoundingPolygon
    words: list[TextWord] = []


class TextDetectionResult(BaseModel):
    model_version: str
    lines: list[TextLine]

    @computed_field
    @property
    def full_text(self) -> str:
        return "\n".join(line.text for line in self.lines)


class FaceLandmark(BaseModel):
    type: str
    x: float
    y: float


class DetectedFace(BaseModel):
    confidence: float
    quality_score: float | None = None
    bounding_polygon: BoundingPolygon
    landmarks: list[FaceLandmark] = []


class FaceDetectionResult(BaseModel):
    model_version: str
    faces: list[DetectedFace]


class DocumentField(BaseModel):
    field_type: str
    label: str  # The service's key, such as InvoiceTotal.
    printed: str | None = None  # The words on the page next to the value, such as "Total Due".
    value: str
    confidence: float
    page: int = 1
    bounding_polygon: BoundingPolygon | None = None

    @property
    def title(self) -> str:
        """What to call this field in front of people."""
        return (self.printed or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", self.label)).strip().rstrip(":")


class DocumentCell(BaseModel):
    text: str
    row: int
    column: int
    confidence: float = 0.0
    bounding_polygon: BoundingPolygon | None = None


class DocumentTable(BaseModel):
    row_count: int
    column_count: int
    header_rows: list[str] = []  # One name per column, however many rows it was printed on.
    # body_rows[i] holds the cells whose row is header_row_count + i.
    header_row_count: int = 1
    body_rows: list[list[str]] = []
    cells: list[DocumentCell] = []
    confidence: float = 0.0
    page: int = 1
    bounding_polygon: BoundingPolygon | None = None


class DocumentResult(BaseModel):
    model_version: str
    fields: list[DocumentField] = []
    # Named values per line, such as {"Quantity": "2", "UnitPrice": "340.00"}.
    line_items: list[dict[str, str]] = []
    tables: list[DocumentTable] = []
    lines: list[TextLine] = []
    full_text: str = ""
    page_count: int = 0


class AnalysisReport(BaseModel):
    image_path: str
    classification: ClassificationResult | None = None
    detection: DetectionResult | None = None
    text: TextDetectionResult | None = None
    faces: FaceDetectionResult | None = None
    document: DocumentResult | None = None
    errors: list[str] = []
    # What the reader should know about the run itself, such as a result cap that was reached.
    notices: list[str] = []
    elapsed_seconds: float = 0.0

    @computed_field
    @property
    def available_features(self) -> list[str]:
        return [name for name in FEATURES if getattr(self, name) is not None]
