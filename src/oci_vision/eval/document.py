from __future__ import annotations

from collections import Counter
from typing import Any

from oci_vision.core.models import DocumentResult


def evaluate_document_result(prediction: DocumentResult, truth: DocumentResult) -> dict[str, Any]:
    # Counted, not keyed by label: an invoice can have two tax fields.
    truth_fields = Counter((field.label, field.value) for field in truth.fields)
    pred_fields = Counter((field.label, field.value) for field in prediction.fields)
    truth_labels = Counter(field.label for field in truth.fields)
    pred_labels = Counter(field.label for field in prediction.fields)

    matched_fields = (truth_fields & pred_fields).total()
    missing_fields = len(truth.fields) - matched_fields
    extra_fields = (pred_labels - truth_labels).total()
    field_accuracy = matched_fields / max(len(truth.fields), 1)

    truth_tables = [
        {"header_rows": table.header_rows, "body_rows": table.body_rows} for table in truth.tables
    ]
    pred_tables = [
        {"header_rows": table.header_rows, "body_rows": table.body_rows} for table in prediction.tables
    ]
    matched_tables = sum(1 for pred, actual in zip(pred_tables, truth_tables) if pred == actual)
    table_accuracy = matched_tables / max(len(truth_tables), 1) if truth_tables else 1.0

    return {
        "matched_fields": matched_fields,
        "missing_fields": missing_fields,
        "extra_fields": extra_fields,
        "field_accuracy": field_accuracy,
        "matched_tables": matched_tables,
        "table_accuracy": table_accuracy,
    }
