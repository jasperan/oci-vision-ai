"""Count what is on a shelf, and say which counts to distrust."""

from __future__ import annotations

from collections import Counter
from typing import Any

from oci_vision.core.client import VisionClient
from oci_vision.core.insights import review_flags


def shelf_audit_workflow(client: VisionClient, image: str) -> dict[str, Any]:
    report = client.analyze(image, features=["detection"])
    detection = report.detection
    objects = detection.objects if detection else []
    counts = Counter(obj.name for obj in objects)
    return {
        "object_count": len(objects),
        "objects": dict(counts),
        "lowest_confidence": {
            name: round(min(obj.confidence for obj in objects if obj.name == name), 4) for name in counts
        },
        "review": review_flags(detection),
        "notices": report.notices,
    }
