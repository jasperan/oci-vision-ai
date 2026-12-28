from __future__ import annotations

from oci_vision.core.models import DocumentField, DocumentResult, DocumentTable
from oci_vision.eval.document import evaluate_document_result


def test_evaluate_document_result_fields_and_tables():
    prediction = DocumentResult(
        model_version="1.0",
        fields=[
            DocumentField(field_type="KEY_VALUE", label="InvoiceId", value="INV-1001", confidence=0.98),
            DocumentField(field_type="KEY_VALUE", label="InvoiceTotal", value="$10.00", confidence=0.96),
        ],
        tables=[
            DocumentTable(
                row_count=2,
                column_count=3,
                header_rows=["Item", "Qty", "Price"],
                body_rows=[["Widget", "2", "$10.00"]],
                confidence=0.95,
            )
        ],
    )
    truth = DocumentResult(
        model_version="1.0",
        fields=[
            DocumentField(field_type="KEY_VALUE", label="InvoiceId", value="INV-1001", confidence=1.0),
            DocumentField(field_type="KEY_VALUE", label="InvoiceTotal", value="$10.00", confidence=1.0),
            DocumentField(field_type="KEY_VALUE", label="CustomerName", value="Example Co.", confidence=1.0),
        ],
        tables=[
            DocumentTable(
                row_count=2,
                column_count=3,
                header_rows=["Item", "Qty", "Price"],
                body_rows=[["Widget", "2", "$10.00"]],
                confidence=1.0,
            )
        ],
    )

    metrics = evaluate_document_result(prediction, truth)

    assert metrics["matched_fields"] == 2
    assert metrics["missing_fields"] == 1
    assert metrics["field_accuracy"] == 2 / 3
    assert metrics["table_accuracy"] == 1.0


def test_repeated_labels_are_scored_one_by_one():
    def document(*taxes: str) -> DocumentResult:
        return DocumentResult(
            model_version="1",
            fields=[
                DocumentField(field_type="KEY_VALUE", label="Tax", value=value, confidence=1)
                for value in taxes
            ],
        )

    metrics = evaluate_document_result(document("1", "5", "7"), document("2", "5"))
    assert (metrics["matched_fields"], metrics["missing_fields"], metrics["extra_fields"]) == (1, 1, 1)
    assert metrics["field_accuracy"] == 0.5
