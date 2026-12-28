# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "pillow>=10.1",
#   "numpy>=1.26",
#   "opencv-python-headless>=4.9",
#   "rapidocr-onnxruntime>=1.3",
# ]
# ///
"""Rebuild the stand-in demo fixtures. Run with ``uv run scripts/build_gallery_fixtures.py``.

``street_dogs`` is a recorded OCI Vision response and is never touched here. The other gallery
images have no recorded response, so this script derives one in the OCI response shape:

* ``apollo11_crew``: NASA photo S69-31739 (public domain); faces and landmarks from OpenCV YuNet.
* ``departures_board``, ``invoice_1001``, ``invoice_1001_revised``: drawn here from a known layout,
  then photographed through a homography. Text and polygons are exact because the layout is known;
  confidences are what RapidOCR scored on the finished image.

``gallery/manifest.json`` records that provenance per image, and every surface shows it. To replace
a stand-in with the real thing, run ``oci-vision record-demo`` against your own tenancy.
"""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
GALLERY = ROOT / "src" / "oci_vision" / "gallery"
CACHE = Path.home() / ".cache" / "oci-vision-fixtures"

DOWNLOADS = {
    "apollo.jpg": "https://images-assets.nasa.gov/image/S69-31739/S69-31739~large.jpg",
    "yunet.onnx": "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "Condensed-Medium.ttf": "https://github.com/google/fonts/raw/main/ofl/ibmplexsanscondensed/IBMPlexSansCondensed-Medium.ttf",
    "Condensed-SemiBold.ttf": "https://github.com/google/fonts/raw/main/ofl/ibmplexsanscondensed/IBMPlexSansCondensed-SemiBold.ttf",
    "Condensed-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/ibmplexsanscondensed/IBMPlexSansCondensed-Regular.ttf",
    "Mono-Medium.ttf": "https://github.com/google/fonts/raw/main/ofl/ibmplexmono/IBMPlexMono-Medium.ttf",
}

Quad = list[tuple[float, float]]


def fetch(name: str) -> Path:
    path = CACHE / name
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(DOWNLOADS[name], headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (constant https URLs)
            path.write_bytes(response.read())
    return path


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(fetch(f"{name}.ttf")), size)


# ---------------------------------------------------------------------------
# Layout: draw text and remember where every word landed
# ---------------------------------------------------------------------------


@dataclass
class Line:
    text: str
    box: tuple[float, float, float, float]
    words: list[tuple[str, tuple[float, float, float, float]]]
    confidence: float = 1.0


@dataclass
class Sheet:
    image: Image.Image
    lines: list[Line] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.draw = ImageDraw.Draw(self.image)

    def write(
        self, xy: tuple[float, float], text: str, face: ImageFont.FreeTypeFont, fill, *, right: bool = False
    ) -> Line:
        x, y = xy
        if right:
            x -= self.draw.textlength(text, font=face)
        self.draw.text((x, y), text, font=face, fill=fill)
        words, cursor = [], x
        for word in text.split(" "):
            words.append((word, self.draw.textbbox((cursor, y), word, font=face)))
            cursor += self.draw.textlength(word + " ", font=face)
        boxes = [box for _, box in words]
        line = Line(
            text,
            (
                min(b[0] for b in boxes),
                min(b[1] for b in boxes),
                max(b[2] for b in boxes),
                max(b[3] for b in boxes),
            ),
            words,
        )
        self.lines.append(line)
        return line


class Camera:
    """Map sheet coordinates onto the output photo, for pixels and polygons alike."""

    def __init__(self, sheet: tuple[int, int], corners: Quad, out: tuple[int, int]) -> None:
        w, h = sheet
        source = np.float32([(0, 0), (w, 0), (w, h), (0, h)])
        self.matrix = cv2.getPerspectiveTransform(source, np.float32(corners))
        self.out = out

    def shoot(self, sheet: Image.Image, background: Image.Image, *, shadow: int = 0) -> Image.Image:
        warped = cv2.warpPerspective(
            np.asarray(sheet.convert("RGB")), self.matrix, self.out, flags=cv2.INTER_AREA
        )
        mask = cv2.warpPerspective(
            np.full((sheet.height, sheet.width), 255, np.uint8), self.matrix, self.out, flags=cv2.INTER_AREA
        )
        canvas = background.convert("RGB").copy()
        if shadow:
            dark = (
                Image.fromarray(mask).filter(ImageFilter.GaussianBlur(shadow)).point(lambda v: int(v * 0.55))
            )
            canvas.paste((18, 16, 14), (shadow // 3, shadow // 2), dark)
        canvas.paste(Image.fromarray(warped), (0, 0), Image.fromarray(mask))
        return canvas

    def polygon(self, box: tuple[float, float, float, float], pad: float = 3) -> dict:
        x1, y1, x2, y2 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
        points = np.float32([[(x1, y1), (x2, y1), (x2, y2), (x1, y2)]])
        mapped = cv2.perspectiveTransform(points, self.matrix)[0]
        w, h = self.out
        return {
            "normalized_vertices": [
                {"x": round(float(x) / w, 5), "y": round(float(y) / h, 5)} for x, y in mapped
            ]
        }


def expose(photo: Image.Image, *, seed: int, grain: float, vignette: float) -> Image.Image:
    """Uneven light, sensor grain and a touch of lens blur."""
    pixels = np.asarray(photo.filter(ImageFilter.GaussianBlur(0.6)), np.float32)
    h, w = pixels.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    falloff = 1 - vignette * (((xx / w - 0.42) ** 2) + ((yy / h - 0.38) ** 2))
    noise = np.random.default_rng(seed).normal(0, grain, (h, w, 1))
    return Image.fromarray(np.clip(pixels * falloff[..., None] + noise, 0, 255).astype(np.uint8))


def score_lines(photo: Image.Image, camera: Camera, lines: list[Line]) -> None:
    """Take each line's confidence from the RapidOCR line that covers it best."""
    from rapidocr_onnxruntime import RapidOCR

    found, _ = RapidOCR()(cv2.cvtColor(np.asarray(photo), cv2.COLOR_RGB2BGR))
    w, h = camera.out
    detections = []
    for quad, _, score in found or []:
        xs, ys = [p[0] / w for p in quad], [p[1] / h for p in quad]
        detections.append((min(xs), min(ys), max(xs), max(ys), float(score)))
    for line in lines:
        vertices = camera.polygon(line.box, 0)["normalized_vertices"]
        cx = sum(v["x"] for v in vertices) / 4
        cy = sum(v["y"] for v in vertices) / 4
        covering = [d[4] for d in detections if d[0] <= cx <= d[2] and d[1] <= cy <= d[3]]
        # An unread line keeps a visibly low score instead of an invented high one.
        line.confidence = round(max(covering, default=0.5), 4)


def text_payload(camera: Camera, lines: list[Line]) -> tuple[list[dict], list[dict]]:
    words, out = [], []
    for line in lines:
        start = len(words)
        words += [
            {"text": text, "confidence": line.confidence, "bounding_polygon": camera.polygon(box)}
            for text, box in line.words
        ]
        out.append(
            {
                "text": line.text,
                "confidence": line.confidence,
                "bounding_polygon": camera.polygon(line.box, 5),
                "word_indexes": list(range(start, len(words))),
            }
        )
    return words, out


# ---------------------------------------------------------------------------
# Departures board
# ---------------------------------------------------------------------------

DEPARTURES = [
    ("07:42", "Budapest-Keleti", "EC 147", "9", "On time"),
    ("07:55", "Bratislava hl. st.", "REX 8", "4", "On time"),
    ("08:03", "Zürich HB", "RJX 162", "7", "Delayed 12 min"),
    ("08:10", "Praha hl. n.", "RJ 72", "11", "On time"),
    ("08:21", "Venezia S. Lucia", "RJ 131", "6", "Platform change"),
    ("08:30", "München Hbf", "RJX 262", "8", "On time"),
    ("08:38", "Ljubljana", "EC 151", "3", "Cancelled"),
]
BOARD_X = (70, 290, 860, 1110, 1270)


def build_departures() -> None:
    w, h = 1700, 1010
    ink, amber, dim, red = (236, 236, 228), (255, 190, 72), (138, 142, 148), (255, 112, 92)
    sheet = Sheet(Image.new("RGB", (w, h), (16, 18, 22)))
    title, head, cell = (
        font("Condensed-SemiBold", 84),
        font("Condensed-Medium", 34),
        font("Condensed-Medium", 56),
    )
    sheet.write((70, 42), "Departures", title, ink)
    sheet.write((w - 70, 42), "07:38", title, amber, right=True)
    sheet.draw.line([(70, 168), (w - 70, 168)], fill=(64, 68, 76), width=3)
    for x, label in zip(BOARD_X, ("Time", "Destination", "Train", "Platform", "Status")):
        sheet.write((x, 186), label, head, dim)
    for row, values in enumerate(DEPARTURES):
        y = 252 + row * 104
        sheet.draw.rounded_rectangle(
            [46, y - 6, w - 46, y + 84], 8, fill=(26, 29, 35) if row % 2 == 0 else (21, 23, 28)
        )
        for column, (x, value) in enumerate(zip(BOARD_X, values)):
            color = ink
            if column == 0:
                color = amber
            elif column == 4:
                color = {"On time": dim, "Cancelled": red}.get(value, amber)
            sheet.write((x, y), value, cell, color)

    out = (1600, 1000)
    wall = Image.fromarray(
        np.linspace((74, 72, 70), (38, 38, 40), out[1], dtype=np.float32)[:, None, :]
        .repeat(out[0], 1)
        .astype(np.uint8)
    )
    ImageDraw.Draw(wall).polygon([(74, 70), (1534, 26), (1526, 962), (92, 920)], fill=(9, 10, 12))
    camera = Camera((w, h), [(90, 86), (1518, 44), (1510, 944), (108, 904)], out)
    photo = camera.shoot(sheet.image, wall)
    glow = photo.filter(ImageFilter.GaussianBlur(9))
    photo = Image.fromarray(
        np.clip(np.asarray(photo, np.float32) + np.asarray(glow, np.float32) * 0.28, 0, 255).astype(np.uint8)
    )
    photo = expose(photo, seed=8, grain=3.2, vignette=0.55)
    photo.save(GALLERY / "images" / "departures_board.jpg", quality=90)

    score_lines(photo, camera, sheet.lines)
    words, lines = text_payload(camera, sheet.lines)
    write_response(
        "departures_board_text",
        {
            "errors": [],
            "image_text": {"lines": lines, "words": words},
            "text_detection_model_version": "stand-in",
        },
    )


# ---------------------------------------------------------------------------
# Invoices
# ---------------------------------------------------------------------------


@dataclass
class Invoice:
    name: str
    issued: str
    items: list[tuple[str, int, float]]
    subtotal: float
    vat: float
    total: float
    corners: Quad
    seed: int


def money(value: float) -> str:
    return f"£{value:,.2f}"


def build_invoice(spec: Invoice) -> None:
    w, h = 1240, 1500
    ink, soft, rule = (28, 27, 26), (112, 108, 102), (196, 190, 180)
    sheet = Sheet(Image.new("RGB", (w, h), (250, 248, 243)))
    title, body, bold, small = (
        font("Condensed-SemiBold", 74),
        font("Condensed-Regular", 34),
        font("Condensed-SemiBold", 34),
        font("Condensed-Medium", 26),
    )
    x0, x1 = 100, w - 100

    sheet.write((x0, 92), "Northwind Optics", bold, ink)
    sheet.write((x0, 138), "12 Harbour Street, Bristol BS1 5TY", small, soft)
    sheet.write((x1, 78), "Invoice", title, ink, right=True)

    # The first element is the key Document Understanding uses, whatever the page happens to print.
    fields: list[tuple[str, Line, Line]] = []
    for row, (name, label, value) in enumerate(
        [
            ("InvoiceId", "Invoice Number", "INV-1001"),
            ("InvoiceDate", "Issue Date", spec.issued),
            ("DueDate", "Due Date", "30 Apr 2026"),
            ("CustomerName", "Bill To", "Harbour Survey Co."),
        ]
    ):
        y = 262 + row * 56
        key = sheet.write((x0, y), label, body, soft)
        fields.append((name, key, sheet.write((x0 + 280, y), value, bold, ink)))

    columns = [(x0 + 18, False), (x0 + 640, True), (x0 + 830, True), (x1 - 18, True)]
    top, height = 566, 84
    table_rows: list[list[Line]] = []
    header = ["Description", "Qty", "Unit price", "Amount"]
    body_rows = [[name, str(qty), money(price), money(qty * price)] for name, qty, price in spec.items]
    sheet.draw.rectangle([x0, top, x1, top + height], fill=(234, 230, 220))
    for index, row in enumerate([header, *body_rows]):
        y = top + index * height
        face = bold if index == 0 else body
        table_rows.append(
            [sheet.write((x, y + 20), text, face, ink, right=right) for (x, right), text in zip(columns, row)]
        )
        sheet.draw.line([(x0, y + height), (x1, y + height)], fill=rule, width=2)
    table_box = (x0, top, x1, top + height * (len(body_rows) + 1))

    y = table_box[3] + 48
    for name, label, value, face in [
        ("Subtotal", "Subtotal", spec.subtotal, body),
        ("TotalTax", "VAT 20%", spec.vat, body),
        ("InvoiceTotal", "Total Due", spec.total, bold),
    ]:
        key = sheet.write((x0 + 640, y), label, face, ink if face is bold else soft)
        fields.append((name, key, sheet.write((x1 - 18, y), money(value), face, ink, right=True)))
        y += 58
    sheet.draw.line([(x0 + 640, y - 64), (x1, y - 64)], fill=ink, width=3)
    sheet.write((x0, h - 120), "Payment by bank transfer within 30 days. Thank you.", small, soft)

    out = (1200, 1500)
    grain = np.random.default_rng(spec.seed).normal(0, 1, (1, out[0], 1)).cumsum(1)
    grain = (grain - grain.min()) / (grain.max() - grain.min())
    desk = Image.fromarray(
        (np.float32([66, 58, 52]) + grain * np.float32([20, 17, 15])).repeat(out[1], 0).astype(np.uint8)
    )
    camera = Camera((w, h), spec.corners, out)
    photo = expose(camera.shoot(sheet.image, desk, shadow=26), seed=spec.seed, grain=2.4, vignette=0.42)
    photo.save(GALLERY / "images" / f"{spec.name}.jpg", quality=88)

    score_lines(photo, camera, sheet.lines)
    words, lines = text_payload(camera, sheet.lines)

    def cell(line: Line, row: int, column: int) -> dict:
        return {
            "text": line.text,
            "row_index": row,
            "column_index": column,
            "confidence": line.confidence,
            "bounding_polygon": camera.polygon(line.box, 5),
            "word_indexes": [],
        }

    write_response(
        f"{spec.name}_document",
        {
            "errors": [],
            "key_value_extraction_model_version": "stand-in",
            "table_extraction_model_version": "stand-in",
            "text_extraction_model_version": "stand-in",
            "pages": [
                {
                    "page_number": 1,
                    "dimensions": {"width": out[0], "height": out[1], "unit": "PIXEL"},
                    "lines": lines,
                    "words": words,
                    "document_fields": [
                        {
                            "field_type": "KEY_VALUE",
                            "field_label": {"name": name, "confidence": key.confidence},
                            "field_name": {
                                "name": key.text,
                                "confidence": key.confidence,
                                "bounding_polygon": camera.polygon(key.box, 5),
                                "word_indexes": [],
                            },
                            "field_value": {
                                "value_type": "STRING",
                                "text": value.text,
                                "confidence": value.confidence,
                                "bounding_polygon": camera.polygon(value.box, 5),
                                "word_indexes": [],
                            },
                        }
                        for name, key, value in fields
                    ],
                    "tables": [
                        {
                            "row_count": len(table_rows),
                            "column_count": len(header),
                            "header_rows": [
                                {"cells": [cell(line, 0, c) for c, line in enumerate(table_rows[0])]}
                            ],
                            "body_rows": [
                                {"cells": [cell(line, r, c) for c, line in enumerate(row)]}
                                for r, row in enumerate(table_rows[1:], 1)
                            ],
                            "footer_rows": [],
                            "confidence": round(
                                min(line.confidence for row in table_rows for line in row), 4
                            ),
                            "bounding_polygon": camera.polygon(table_box, 0),
                        }
                    ],
                }
            ],
        },
    )


INVOICES = [
    Invoice(
        "invoice_1001",
        "31 Mar 2026",
        [("Survey lens, 35 mm", 2, 340.0), ("Tripod plate", 4, 28.5), ("Calibration service", 1, 180.0)],
        974.0,
        194.8,
        1168.8,
        [(92, 74), (1118, 96), (1102, 1430), (70, 1404)],
        11,
    ),
    # The quantity went from 2 to 3 lenses and nobody recomputed the totals below the table.
    Invoice(
        "invoice_1001_revised",
        "02 Apr 2026",
        [("Survey lens, 35 mm", 3, 340.0), ("Tripod plate", 4, 28.5), ("Calibration service", 1, 180.0)],
        974.0,
        194.8,
        1168.8,
        [(84, 102), (1112, 70), (1130, 1398), (98, 1434)],
        12,
    ),
]


# ---------------------------------------------------------------------------
# Faces
# ---------------------------------------------------------------------------


def build_faces() -> None:
    photo = Image.open(fetch("apollo.jpg")).convert("RGB")
    photo.thumbnail((1600, 1600), Image.LANCZOS)
    photo.save(GALLERY / "images" / "apollo11_crew.jpg", quality=88)
    w, h = photo.size
    detector = cv2.FaceDetectorYN.create(str(fetch("yunet.onnx")), "", (w, h), score_threshold=0.6)
    _, found = detector.detect(cv2.cvtColor(np.asarray(photo), cv2.COLOR_RGB2BGR))
    # YuNet names eyes and mouth corners from the subject's side; OCI's LEFT_* is the viewer's left.
    kinds = ("LEFT_EYE", "RIGHT_EYE", "NOSE_TIP", "LEFT_EDGE_OF_MOUTH", "RIGHT_EDGE_OF_MOUTH")
    faces = []
    for row in sorted(found, key=lambda r: r[0]):
        x, y, bw, bh = (float(v) for v in row[:4])
        corners = [(x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)]
        points = [(float(row[4 + 2 * i]), float(row[5 + 2 * i])) for i in range(5)]
        faces.append(
            {
                "confidence": round(float(row[14]), 4),
                "bounding_polygon": {
                    "normalized_vertices": [
                        {"x": round(px / w, 5), "y": round(py / h, 5)} for px, py in corners
                    ]
                },
                "landmarks": [
                    {"type": kind, "x": round(px / w, 5), "y": round(py / h, 5)}
                    for kind, (px, py) in zip(kinds, points)
                ],
            }
        )
    write_response(
        "apollo11_crew_faces",
        {"errors": [], "detected_faces": faces, "face_detection_model_version": "stand-in"},
    )


def write_response(name: str, payload: dict) -> None:
    (GALLERY / "responses" / f"{name}.json").write_text(
        json.dumps(payload, indent=1) + "\n", encoding="utf-8"
    )
    print("wrote", name)


if __name__ == "__main__":
    build_departures()
    for invoice in INVOICES:
        build_invoice(invoice)
    build_faces()
