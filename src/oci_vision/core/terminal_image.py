"""Draw an image and its marks in a terminal, with four pixels in every character cell."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageOps
from rich.color import Color
from rich.segment import Segment
from rich.style import Style

from oci_vision.core.marks import Mark, build_marks
from oci_vision.core.models import AnalysisReport

RGB = tuple[int, int, int]

# Indexed by which quadrants take the foreground colour: 1 top left, 2 top right, 4 and 8 below.
_QUADRANTS = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"


def _mean(pixels: list[RGB]) -> RGB:
    n = len(pixels)
    return sum(p[0] for p in pixels) // n, sum(p[1] for p in pixels) // n, sum(p[2] for p in pixels) // n


def _cell(quad: list[RGB]) -> tuple[str, RGB, RGB]:
    """Split four pixels into light and dark, and draw the light ones over the dark."""
    lightness = [2 * r + 5 * g + b for r, g, b in quad]
    if max(lightness) - min(lightness) < 80:  # Ten levels out of 255: no split would show.
        average = _mean(quad)
        return " ", average, average
    middle = sum(lightness) / 4
    mask = sum(1 << i for i, value in enumerate(lightness) if value > middle)
    front = _mean([p for i, p in enumerate(quad) if mask >> i & 1])
    back = _mean([p for i, p in enumerate(quad) if not mask >> i & 1])
    return _QUADRANTS[mask], front, back


def fit(size: tuple[int, int], columns: int, rows: int) -> tuple[int, int]:
    """Largest ``(columns, rows)`` with the image's proportions. A cell is twice as tall as wide."""
    scale = min(columns / size[0], 2 * rows / size[1])
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale / 2))


def _names(marks: list[Mark], columns: int, rows: int) -> dict[tuple[int, int], tuple[str, RGB, RGB]]:
    """Write each object's name on a corner of its box, wherever it hides no other name."""
    cells: dict[tuple[int, int], tuple[str, RGB, RGB]] = {}
    for mark in marks:
        if mark.kind not in {"object", "face"}:
            continue
        xs, ys = [x for x, _ in mark.polygon], [y for _, y in mark.polygon]
        left, right = round(min(xs) * (columns - 1)), round(max(xs) * (columns - 1))
        top, bottom = round(min(ys) * (rows - 1)), round(max(ys) * (rows - 1))
        for x, y in [(left, top), (right - len(mark.label) + 1, top), (left, bottom), (left, top + 1)]:
            x = max(0, min(x, columns - len(mark.label)))
            spots = [(x + i, y) for i in range(len(mark.label))]
            if not any(spot in cells for spot in spots):
                back = ImageColor.getrgb(mark.color)
                cells.update({spot: (char, (17, 17, 17), back) for spot, char in zip(spots, mark.label)})
                break
    return cells


def draw_preview(
    image_path: str | Path, report: AnalysisReport | None, columns: int, rows: int
) -> list[list[Segment]]:
    """Return the image as lines of coloured characters, with thin outlines around every result.

    Plain segments rather than ``Text``: a photo has thousands of colour runs, and Rich and Textual
    both copy a ``Text`` with all its spans several times on the way to the screen.
    """
    with Image.open(image_path) as source:
        source.draft("RGB", (columns * 4, rows * 4))
        ImageOps.exif_transpose(source, in_place=True)  # Results are in upright coordinates; see client.py.
        columns, rows = fit(source.size, columns, rows)
        width, height = columns * 2, rows * 2
        picture = source.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    marks = build_marks(report) if report is not None else []
    if marks:
        # Step the photo back so thin outlines stay readable on top of it.
        picture = ImageEnhance.Brightness(picture).enhance(0.7)
        draw = ImageDraw.Draw(picture)
        for mark in marks:
            points = [(x * (width - 1), y * (height - 1)) for x, y in mark.polygon]
            color = ImageColor.getrgb(mark.color)
            if mark.kind in {"line", "cell", "field"}:
                # An outline would fill a box this small. A rule under the text still reads.
                draw.line(points[2:4], fill=color)
            else:
                draw.line([*points, points[0]], fill=color)

    pixels = picture.load()
    names = _names(marks, columns, rows) if columns >= 40 else {}
    lines = []
    for y in range(0, height, 2):
        line, run, colors = [], "", None
        for x in range(0, width, 2):
            glyph, *current = names.get((x // 2, y // 2)) or _cell(
                [pixels[x, y], pixels[x + 1, y], pixels[x, y + 1], pixels[x + 1, y + 1]]
            )
            if current != colors and run:
                line.append(Segment(run, _style(*colors)))
                run = ""
            run, colors = run + glyph, current
        line.append(Segment(run, _style(*colors)))
        lines.append(line)
    return lines


def _style(front: RGB, back: RGB) -> Style:
    return Style(color=Color.from_rgb(*front), bgcolor=Color.from_rgb(*back))
