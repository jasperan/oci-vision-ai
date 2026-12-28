from __future__ import annotations

from PIL import Image

from oci_vision.core.terminal_image import draw_preview, fit


def test_fit_keeps_proportions_in_cells_twice_as_tall_as_wide():
    assert fit((1600, 800), 80, 40) == (80, 20)
    assert fit((800, 1600), 80, 40) == (40, 40)


def test_a_split_image_keeps_its_two_colours(tmp_path):
    image = Image.new("RGB", (400, 200), (255, 0, 0))
    image.paste((0, 0, 255), (200, 0, 400, 200))
    image.save(tmp_path / "split.png")

    lines = draw_preview(tmp_path / "split.png", None, 20, 10)

    assert [sum(segment.cell_length for segment in line) for line in lines] == [20] * 5
    first, last = lines[2][0], lines[2][-1]
    assert tuple(first.style.bgcolor.triplet) == (255, 0, 0) and tuple(last.style.bgcolor.triplet) == (
        0,
        0,
        255,
    )
