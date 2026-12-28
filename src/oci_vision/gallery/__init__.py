"""Bundled demo images, their OCI responses, and hand-labelled truth where it exists."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

# The photo every example starts with, and the same photo at a quarter of the width.
DEFAULT_IMAGE = "waterhole.jpg"
COMPARISON = ("waterhole.jpg", "waterhole_small.jpg")


def get_gallery_path() -> Path:
    return Path(__file__).parent


@lru_cache(maxsize=1)
def load_manifest() -> dict:
    return json.loads((get_gallery_path() / "manifest.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=32)
def get_cached_response(image_id: str, feature: str) -> dict | None:
    path = get_gallery_path() / "responses" / f"{image_id}_{feature}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


@lru_cache(maxsize=32)
def get_ground_truth(image_id: str, feature: str = "detection") -> dict | None:
    path = get_gallery_path() / "ground_truth" / f"{image_id}_{feature}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def find_entry(image: str | Path) -> dict | None:
    """Return the manifest entry for a bundled image, by filename or id."""
    path = Path(image)
    return next(
        (e for e in load_manifest()["images"] if path.name == e["filename"] or str(image) == e["id"]), None
    )
