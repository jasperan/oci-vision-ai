"""One look at a scene: labels, objects, text, and what needs a second opinion."""

from __future__ import annotations

from collections import Counter
from typing import Any

from oci_vision.core.client import VisionClient
from oci_vision.core.insights import review_flags


def inspection_workflow(client: VisionClient, image: str) -> dict[str, Any]:
    report = client.analyze(image, features=["classification", "detection", "text"])
    return {
        "classification": [
            label.name for label in (report.classification.labels[:5] if report.classification else [])
        ],
        "detection": dict(
            Counter(obj.name for obj in (report.detection.objects if report.detection else []))
        ),
        "text": report.text.full_text if report.text else "",
        "review": review_flags(report.detection),
        "notices": report.notices,
    }
