"""Turn raw OCI responses into the typed models.

Images come from the Vision service and documents from Document Understanding.

Demo fixtures and live SDK objects (through ``oci.util.to_dict``) are the same snake_case
dictionaries, so there is exactly one parser and a recorded response replays byte for byte.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from oci_vision.core.models import (
    BoundingPolygon,
    ClassificationLabel,
    ClassificationResult,
    DetectedFace,
    DetectedObject,
    DetectionResult,
    DocumentCell,
    DocumentField,
    DocumentResult,
    DocumentTable,
    FaceDetectionResult,
    FaceLandmark,
    TextDetectionResult,
    TextLine,
    TextWord,
    Vertex,
)

Raw = dict[str, Any]


def _polygon(raw: Raw | None) -> BoundingPolygon:
    vertices = (raw or {}).get("normalized_vertices") or []
    return BoundingPolygon(normalized_vertices=[Vertex(x=v["x"], y=v["y"]) for v in vertices])


def _version(raw: Raw, *keys: str) -> str:
    return next((raw[key] for key in keys if raw.get(key)), "unknown")


def _lines(raw_lines: list[Raw] | None, raw_words: list[Raw] | None) -> list[TextLine]:
    words = [
        TextWord(
            text=w["text"], confidence=w["confidence"], bounding_polygon=_polygon(w.get("bounding_polygon"))
        )
        for w in raw_words or []
    ]
    return [
        TextLine(
            text=line["text"],
            confidence=line["confidence"],
            bounding_polygon=_polygon(line.get("bounding_polygon")),
            words=[words[i] for i in line.get("word_indexes") or [] if 0 <= i < len(words)],
        )
        for line in raw_lines or []
    ]


def parse_classification(raw: Raw) -> ClassificationResult:
    return ClassificationResult(
        model_version=_version(raw, "image_classification_model_version"),
        labels=[
            ClassificationLabel(name=x["name"], confidence=x["confidence"]) for x in raw.get("labels") or []
        ],
    )


def parse_detection(raw: Raw) -> DetectionResult:
    return DetectionResult(
        model_version=_version(raw, "object_detection_model_version"),
        objects=[
            DetectedObject(
                name=o["name"], confidence=o["confidence"], bounding_polygon=_polygon(o["bounding_polygon"])
            )
            for o in raw.get("image_objects") or []
        ],
        parents={
            c["name"]: c["parent_names"] for c in raw.get("ontology_classes") or [] if c.get("parent_names")
        },
    )


def parse_text(raw: Raw) -> TextDetectionResult:
    image_text = raw.get("image_text") or {}
    return TextDetectionResult(
        model_version=_version(raw, "text_detection_model_version"),
        lines=_lines(image_text.get("lines"), image_text.get("words")),
    )


def parse_faces(raw: Raw) -> FaceDetectionResult:
    return FaceDetectionResult(
        model_version=_version(raw, "face_detection_model_version"),
        faces=[
            DetectedFace(
                confidence=face["confidence"],
                quality_score=face.get("quality_score"),
                bounding_polygon=_polygon(face["bounding_polygon"]),
                landmarks=[
                    FaceLandmark(type=p["type"], x=p["x"], y=p["y"]) for p in face.get("landmarks") or []
                ],
            )
            for face in raw.get("detected_faces") or []
        ],
    )


def _field(raw: Raw, page: int) -> DocumentField:
    label = raw.get("field_label") or raw.get("field_name") or {}
    value = raw.get("field_value") or {}
    return DocumentField(
        field_type=raw.get("field_type") or "KEY_VALUE",
        label=label.get("name") or "Unknown",
        printed=(raw.get("field_name") or {}).get("name"),
        value=value.get("text") or "",
        # Document Understanding scores the key it matched, not the text it read there.
        confidence=value.get("confidence") or label.get("confidence") or 0.0,
        page=page,
        bounding_polygon=_polygon(value.get("bounding_polygon")),
    )


def _cells(raw_rows: list[Raw] | None) -> list[DocumentCell]:
    return [
        DocumentCell(
            text=cell.get("text") or "",
            row=cell.get("row_index") or 0,
            column=cell.get("column_index") or 0,
            confidence=cell.get("confidence") or 0.0,
            bounding_polygon=_polygon(cell.get("bounding_polygon")),
        )
        for row in raw_rows or []
        for cell in row["cells"]
    ]


def _grid(cells: list[DocumentCell], width: int) -> list[list[str]]:
    """Place cells by their own indexes, so a missing cell leaves a blank instead of shifting its row."""
    if not cells:
        return []
    first = min(cell.row for cell in cells)
    grid = [[""] * width for _ in range(first, max(cell.row for cell in cells) + 1)]
    for cell in cells:
        grid[cell.row - first][cell.column] = cell.text
    return grid


def _table(raw: Raw, page: int) -> DocumentTable:
    header, body = _cells(raw.get("header_rows")), _cells(raw.get("body_rows"))
    if not header and (first := min((cell.row for cell in body), default=None)) is not None:
        # Receipts come back without header rows. A first row free of digits, above rows with them, is one.
        top = [cell for cell in body if cell.row == first]
        rest = [cell for cell in body if cell.row != first]
        if (
            rest
            and not any(re.search(r"\d", cell.text) for cell in top)
            and any(re.search(r"\d", cell.text) for cell in rest)
        ):
            header, body = top, rest
    cells = [*header, *body, *_cells(raw.get("footer_rows"))]
    width = max([raw.get("column_count") or 0, *(cell.column + 1 for cell in cells)])
    return DocumentTable(
        row_count=raw.get("row_count") or 0,
        column_count=raw.get("column_count") or 0,
        # "Price" printed above "Unit" is one column called "Price Unit".
        header_rows=[" ".join(dict.fromkeys(filter(None, column))) for column in zip(*_grid(header, width))],
        header_row_count=min((cell.row for cell in body), default=len(raw.get("header_rows") or [])),
        body_rows=_grid(body, width),
        cells=cells,
        confidence=raw.get("confidence") or 0.0,
        page=page,
        bounding_polygon=_polygon(raw.get("bounding_polygon")),
    )


def _line_items(raw: Raw) -> list[dict[str, str]]:
    """Flatten a LINE_ITEM_GROUP: a field whose items are lines, whose items are named values."""
    items = []
    for line in (raw.get("field_value") or {}).get("items") or []:
        parts = [_field(part, 1) for part in (line.get("field_value") or {}).get("items") or []]
        if parts:
            items.append({part.label: part.value for part in parts})
    return items


def parse_document(raw: Raw) -> DocumentResult:
    pages = raw.get("pages") or []
    fields, line_items, tables, lines = [], [], [], []
    for index, page in enumerate(pages, 1):
        number = page.get("page_number") or index
        for field in page.get("document_fields") or []:
            if (field.get("field_type") or "KEY_VALUE") == "KEY_VALUE":
                fields.append(_field(field, number))
            else:
                line_items += _line_items(field)
        tables += [_table(table, number) for table in page.get("tables") or []]
        lines += _lines(page.get("lines"), page.get("words"))
    return DocumentResult(
        model_version=_version(
            raw,
            "key_value_extraction_model_version",
            "table_extraction_model_version",
            "text_extraction_model_version",
        ),
        fields=fields,
        line_items=line_items,
        tables=tables,
        lines=lines,
        full_text="\n".join(line.text for line in lines if line.text),
        page_count=len(pages),
    )


PARSERS: dict[str, Callable[[Raw], Any]] = {
    "classification": parse_classification,
    "detection": parse_detection,
    "text": parse_text,
    "faces": parse_faces,
    "document": parse_document,
}


def response_errors(raw: Raw) -> list[str]:
    """OCI reports per-feature failures inside a 200 response; keep them visible."""
    return [f"{e.get('code', 'error')}: {e.get('message', '')}".strip(": ") for e in raw.get("errors") or []]
