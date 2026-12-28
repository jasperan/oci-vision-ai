"""Offline replay of the responses bundled with the gallery."""

from __future__ import annotations

import filecmp
from pathlib import Path
from typing import Any

from oci_vision.gallery import get_cached_response, get_gallery_path, load_manifest


class DemoClient:
    """Look up raw OCI responses for the bundled images, by filename or id."""

    def __init__(self) -> None:
        self._entries = {entry["id"]: entry for entry in load_manifest()["images"]}
        self._filenames = {entry["filename"]: entry["id"] for entry in self._entries.values()}

    def entry(self, image: str) -> dict[str, Any]:
        path = Path(image).expanduser()
        entry = self._entries.get(self._filenames.get(path.name, image))
        if entry and path.is_file():
            if not filecmp.cmp(path, get_gallery_path() / "images" / entry["filename"], shallow=False):
                raise ValueError(
                    f"{image} is your own file, not the bundled {entry['filename']}, so its recorded response "
                    "would be wrong. Leave out --demo to analyse it, or rename it to use the bundled one."
                )
        elif image not in (*self._filenames, *self._entries):
            raise FileNotFoundError(
                f"Demo mode has no recorded response for {path.name}. "
                f"Bundled images: {', '.join(sorted(self._filenames))}"
            )
        return entry

    def responses(self, image: str, features: list[str]) -> dict[str, dict[str, Any]]:
        """Return ``{feature: raw response}`` for each requested feature that was recorded."""
        entry = self.entry(image)
        found = {
            name: get_cached_response(entry["id"], name) for name in features if name in entry["features"]
        }
        return {name: raw for name, raw in found.items() if raw is not None}
