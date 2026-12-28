from __future__ import annotations

from oci_vision.core.parsing import parse_document


def _row(row: int, *cells: tuple[int, str]) -> dict:
    return {"cells": [{"text": text, "row_index": row, "column_index": column} for column, text in cells]}


def _table(**raw):
    return parse_document({"pages": [{"tables": [raw]}]}).tables[0]


def test_a_missing_cell_leaves_its_column_blank():
    table = _table(
        column_count=3,
        header_rows=[_row(0, (0, "Item"), (1, "Qty"), (2, "Amount"))],
        body_rows=[_row(1, (0, "Lens"), (2, "680.00")), _row(2, (0, "Plate"), (1, "4"))],
    )

    assert table.body_rows == [["Lens", "", "680.00"], ["Plate", "4", ""]]


def test_stacked_header_rows_become_one_header_per_column():
    table = _table(
        column_count=3,
        header_rows=[_row(0, (0, "Item"), (1, "Price")), _row(1, (0, "Item"), (1, "Unit"), (2, "Total"))],
        body_rows=[_row(2, (0, "Lens"), (1, "340.00"), (2, "680.00"))],
    )

    assert table.header_rows == ["Item", "Price Unit", "Total"]
    assert table.header_row_count == 2
    assert table.body_rows == [["Lens", "340.00", "680.00"]]


def test_a_header_row_oci_did_not_mark_is_recognised():
    def rows(*texts):
        return [
            {"cells": [{"text": t, "row_index": i, "column_index": j} for j, t in enumerate(row)]}
            for i, row in enumerate(texts)
        ]

    def table(*texts):
        raw = {"row_count": len(texts), "column_count": 2, "header_rows": [], "body_rows": rows(*texts)}
        return parse_document({"pages": [{"tables": [raw]}]}).tables[0]

    found = table(["Item", "Amount"], ["Tea", "5.00"])
    assert (found.header_rows, found.header_row_count, found.body_rows) == (
        ["Item", "Amount"],
        1,
        [["Tea", "5.00"]],
    )
    # Without digits below it, or with digits in it, the first row is just a row.
    assert table(["Tea", "Cake"], ["Milk", "Bread"]).header_rows == []
    assert table(["Tea", "5.00"], ["Cake", "7.00"]).body_rows[0] == ["Tea", "5.00"]


def test_a_field_without_a_value_score_uses_the_score_of_its_label():
    field = {
        "field_type": "KEY_VALUE",
        "field_label": {"name": "Total", "confidence": 0.63},
        "field_value": {"text": "525", "confidence": None},
    }
    assert parse_document({"pages": [{"document_fields": [field]}]}).fields[0].confidence == 0.63
