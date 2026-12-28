from __future__ import annotations

from oci_vision.core.marks import build_marks
from oci_vision.core.models import (
    AnalysisReport,
    BoundingPolygon,
    DocumentCell,
    DocumentField,
    DocumentResult,
    DocumentTable,
    Vertex,
)

BOX = BoundingPolygon(normalized_vertices=[Vertex(x=x, y=y) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))])


def test_marks_stay_on_their_own_page_and_keep_document_wide_positions():
    fields = [
        DocumentField(
            field_type="KEY_VALUE",
            label=label,
            printed=printed,
            value="1",
            confidence=0.9,
            page=page,
            bounding_polygon=BOX,
        )
        for label, printed, page in (
            ("InvoiceDate", None, 1),
            ("InvoiceTotal", "Total Due:", 2),
            ("TotalTax", None, 2),
        )
    ]
    tables = [
        DocumentTable(
            row_count=1,
            column_count=1,
            page=page,
            cells=[DocumentCell(text="a", row=0, column=0, bounding_polygon=BOX)],
        )
        for page in (1, 2)
    ]
    report = AnalysisReport(
        image_path="a.pdf", document=DocumentResult(model_version="1", fields=fields, tables=tables)
    )

    def summary(page: int) -> list[tuple]:
        return [(m.kind, m.label, m.key, m.index, m.cell, m.page) for m in build_marks(report, page=page)]

    assert summary(1) == [
        ("cell", "a", "", -1, (0, 0, 0), 1),
        ("field", "Invoice Date", "InvoiceDate", 0, None, 1),
    ]
    assert summary(2) == [
        ("cell", "a", "", -1, (1, 0, 0), 2),
        ("field", "Total Due", "InvoiceTotal", 1, None, 2),
        ("field", "Total Tax", "TotalTax", 2, None, 2),
    ]
