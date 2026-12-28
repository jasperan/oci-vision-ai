"""Rebuild the bundled photos from their sources and, with --record, their OCI responses.

    uv run --extra live scripts/record_gallery.py            # downloads and resizes, calls nothing
    uv run --extra live scripts/record_gallery.py --record   # also calls OCI, which bills for six features

The title, description and credit of each photo live in the gallery's manifest.json and are kept. New
responses may differ from the bundled ones when Oracle updates a model; the tests pin today's numbers.
"""

from __future__ import annotations

import io
import sys
import time
import urllib.parse
import urllib.request
from functools import cache

from PIL import Image, ImageOps

from oci_vision import VisionClient
from oci_vision.core.recording import record_fixture
from oci_vision.gallery import find_entry, get_gallery_path

# File name: the longest side, and the part of the original to keep, as left, top, right, bottom.
# The crop leaves out a child who stood in front of the board. The NASA photo is stored as it is.
PHOTOS = {
    "waterhole.jpg": (2048, None),
    "waterhole_small.jpg": (512, None),
    "departures_board.jpg": (2048, (898, 330, 3450, 1830)),
    "restaurant_bill.jpg": (2048, None),
}


@cache
def download(page: str) -> Image.Image:
    name = urllib.parse.unquote(page.partition("File:")[2])
    url = "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(name)
    request = urllib.request.Request(
        url, headers={"User-Agent": "oci-vision-ai/0.4 (https://github.com/jasperan/oci-vision-ai)"}
    )
    time.sleep(2)  # Wikimedia turns away quick successions.
    with urllib.request.urlopen(request, timeout=60) as response:
        return ImageOps.exif_transpose(Image.open(io.BytesIO(response.read()))).convert("RGB")


def main() -> None:
    images = get_gallery_path() / "images"
    for name, (size, crop) in PHOTOS.items():
        photo = download(find_entry(name)["credit"]["url"]).copy()
        if crop:
            photo = photo.crop(crop)
        photo.thumbnail((size, size), Image.Resampling.BICUBIC)
        photo.save(images / name, quality=90)
        print(f"{name}: {photo.width} x {photo.height}")

    if "--record" in sys.argv[1:]:
        client = VisionClient()
        for name in [*PHOTOS, "apollo11_crew.jpg"]:
            features = find_entry(name)["features"]
            for feature, response in client.raw(
                str(images / name), features, document_type="RECEIPT"
            ).items():
                record_fixture(image_path=images / name, feature=feature, response_payload=response)
                print(f"{name}: recorded {feature}")


if __name__ == "__main__":
    main()
