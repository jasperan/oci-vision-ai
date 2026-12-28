"""Two made-up invoices in the shape of an OCI response. The second changes a quantity but not the total."""

from __future__ import annotations

import json
from pathlib import Path

from oci_vision.core.models import AnalysisReport
from oci_vision.core.parsing import parse_document


def invoice(name: str = "invoice_1001") -> AnalysisReport:
    raw = (Path(__file__).parent / "data" / f"{name}_document.json").read_text(encoding="utf-8")
    return AnalysisReport(image_path=f"{name}.jpg", document=parse_document(json.loads(raw)))


def revised_invoice() -> AnalysisReport:
    return invoice("invoice_1001_revised")
