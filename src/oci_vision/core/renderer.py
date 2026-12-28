"""Draw a report onto its image with Pillow."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

from oci_vision.core.marks import Mark, build_marks, percent
from oci_vision.core.models import AnalysisReport

_FONT = Path(__file__).parents[1] / "viewer" / "static" / "fonts" / "IBMPlexSansCondensed-Medium.ttf"
_INK = (17, 17, 17, 255)
_FILL_ALPHA = {"line": 34, "field": 40, "cell": 0, "table": 0, "object": 0, "face": 0}

Box = tuple[float, float, float, float]


@lru_cache(maxsize=8)
def _load_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(_FONT), size)


def _overlap(a: Box, b: Box) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def place_label(
    anchor: Box, size: tuple[float, float], taken: list[Box], canvas: tuple[int, int], *, beside: bool = False
) -> Box:
    """Pick the spot around *anchor* that covers the least of what is already placed.

    ``beside`` keeps the label off the row above and below, which on a document hold other text.
    """
    left, top, right, bottom = anchor
    w, h = size
    middle = (top + bottom - h) / 2
    candidates = (
        [(right, middle), (left - w, middle)]
        if beside
        else [
            (left, top - h),
            (right - w, top - h),
            (left, top),
            (right - w, top),
            (left, bottom - h),
            (right - w, bottom - h),
            (left, bottom),
            (right - w, bottom),
        ]
    )
    best, best_cost = None, float("inf")
    for x, y in candidates:
        x = min(max(x, 0), max(canvas[0] - w, 0))
        y = min(max(y, 0), max(canvas[1] - h, 0))
        box = (x, y, x + w, y + h)
        cost = sum(_overlap(box, other) for other in taken)
        if cost < best_cost:
            best, best_cost = box, cost
        if cost == 0:
            break
    return best


def _draw_mark(draw: ImageDraw.ImageDraw, mark: Mark, size: tuple[int, int], stroke: int) -> Box:
    w, h = size
    points = [(x * w, y * h) for x, y in mark.polygon]
    rgb = ImageColor.getrgb(mark.color)
    if alpha := _FILL_ALPHA[mark.kind]:
        draw.polygon(points, fill=(*rgb, alpha))
    width = max(1, stroke // 2) if mark.kind in {"cell", "line"} else stroke
    # Closing past the first vertex joins the last corner too.
    ring = [*points, points[0], points[1]]
    if mark.kind in {"object", "face"}:
        draw.line(ring, fill=(0, 0, 0, 110), width=width + max(2, stroke // 2), joint="curve")
    draw.line(ring, fill=(*rgb, 255), width=width, joint="curve")
    for x, y, _ in mark.points:
        r = stroke * 1.6
        draw.ellipse(
            [x * w - r, y * h - r, x * w + r, y * h + r],
            fill=(*rgb, 255),
            outline=(0, 0, 0, 170),
            width=max(1, stroke // 3),
        )
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _draw_labels(
    draw: ImageDraw.ImageDraw, items: list[tuple[Mark, Box]], size: tuple[int, int], font
) -> None:
    ascent, descent = font.getmetrics()
    pad = font.size * 0.34
    taken: list[Box] = [anchor for mark, anchor in items if mark.kind == "field"]
    for mark, anchor in items:
        extent = (draw.textlength(mark.caption, font=font) + 2 * pad, ascent + descent)
        box = place_label(anchor, extent, taken, size, beside=mark.kind == "field")
        taken.append(box)
        draw.rectangle(box, fill=(*ImageColor.getrgb(mark.color), 255))
        draw.text((box[0] + pad, box[1]), mark.caption, fill=_INK, font=font)


def _draw_classification(draw: ImageDraw.ImageDraw, report: AnalysisReport, font) -> None:
    ascent, descent = font.getmetrics()
    pad = font.size * 0.4
    y = pad
    for label in report.classification.labels[:5]:
        text = f"{label.name} {percent(label.confidence)}"
        draw.rectangle(
            [pad, y, pad * 3 + draw.textlength(text, font=font), y + ascent + descent], fill=(17, 17, 17, 205)
        )
        draw.text((pad * 2, y), text, fill=(255, 255, 255, 255), font=font)
        y += (ascent + descent) * 1.12


def render_overlay(
    image: Image.Image, report: AnalysisReport, selected_features: set[str] | None = None
) -> Image.Image:
    """Return a new RGB image with the report drawn on it. *image* is never modified."""
    base = ImageOps.exif_transpose(image).convert("RGB")  # Results are in upright coordinates; see client.py.
    marks = build_marks(report, selected_features)
    show_labels = report.classification is not None and (
        selected_features is None or "classification" in selected_features
    )
    if not marks and not show_labels:
        return base

    # Skewed quads need anti-aliasing: draw at 2x and average down, unless the photo is already huge.
    scale = 2 if base.width * base.height <= 12_000_000 else 1
    size = (base.width * scale, base.height * scale)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer, "RGBA")
    unit = max(base.width, base.height) / 1000
    font = _load_font(round(max(11, unit * 15) * scale))
    stroke = round(max(2, unit * 1.8) * scale)

    anchors = [(mark, _draw_mark(draw, mark, size, stroke)) for mark in marks]
    _draw_labels(draw, [(mark, box) for mark, box in anchors if mark.caption], size, font)
    if show_labels:
        _draw_classification(draw, report, font)

    if scale > 1:
        layer = layer.reduce(scale)
    base.paste(layer, (0, 0), layer)
    return base
