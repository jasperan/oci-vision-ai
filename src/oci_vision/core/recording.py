"""Save an OCI response next to its image so demo mode can replay it."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from oci_vision.core.models import FEATURES
from oci_vision.core.parsing import PARSERS
from oci_vision.gallery import get_cached_response, get_gallery_path, load_manifest


def record_fixture(
    *,
    image_path: Path,
    feature: str,
    response_payload: dict[str, Any],
    gallery_root: Path | None = None,
    image_id: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """Store the raw response untouched and register the image in the manifest."""
    # Parse first: a payload that demo mode could not replay must not reach the gallery.
    version = PARSERS[feature](response_payload).model_version

    root = Path(gallery_root) if gallery_root is not None else get_gallery_path()
    for folder in ("images", "responses"):
        (root / folder).mkdir(parents=True, exist_ok=True)

    image_path = Path(image_path)
    image_id = image_id or image_path.stem
    target = root / "images" / image_path.name
    if not (target.exists() and target.samefile(image_path)):
        shutil.copy2(image_path, target)
    (root / "responses" / f"{image_id}_{feature}.json").write_text(
        json.dumps(response_payload, indent=1) + "\n", encoding="utf-8"
    )

    manifest_path = root / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {"images": []}
    )
    entry = next((e for e in manifest["images"] if e["id"] == image_id), None)
    if entry is None:
        entry = {
            "id": image_id,
            "title": image_id.replace("_", " ").capitalize(),
            "description": f"Recorded fixture for {image_id}",
            "features": [],
        }
        manifest["images"].append(entry)
    entry["filename"] = image_path.name
    entry["description"] = description or entry["description"]
    entry["features"] = [name for name in FEATURES if name in {*entry["features"], feature}]
    entry["provenance"] = {"kind": "recorded", "source": f"OCI Vision, {feature} {version}"}
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    load_manifest.cache_clear()
    get_cached_response.cache_clear()
    return entry
