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
