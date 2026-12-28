from __future__ import annotations

from oci_vision import VisionClient
from oci_vision.core.insights import (
    compare_reports,
    contested_boxes,
    report_insights,
    review_items,
    summarize_batch,
    summarize_report,
)
from oci_vision.core.models import AnalysisReport, DocumentCell, DocumentField, DocumentResult, DocumentTable

client = VisionClient(demo=True)


def test_summary_counts_objects_by_class():
    summary = summarize_report(client.analyze("street_dogs.jpg"))

    assert summary["top_label"] == "Dog"
    assert summary["object_counts"] == {"Dog": 5, "Bull": 1, "Car": 2, "Bear": 1, "Van": 1, "Tree": 1}


def test_repeated_field_labels_are_all_counted():
    field = DocumentField(field_type="KEY_VALUE", label="Total", value="1", confidence=1)
    report = AnalysisReport(
        image_path="a.png", document=DocumentResult(model_version="1", fields=[field, field])
    )

    assert summarize_report(report)["document_field_count"] == 2


def test_contested_boxes_finds_the_dog_that_is_also_a_bear():
    pairs = contested_boxes(client.detect_objects("street_dogs.jpg"))

    assert [(a.name, b.name) for a, b in pairs] == [("Bear", "Dog")]
    assert "One box, two labels: Bear 90.8% and Dog 89.8%" in report_insights(
        client.analyze("street_dogs.jpg")
    )


def test_a_class_and_its_ancestor_on_one_box_agree():
    detection = client.detect_objects("street_dogs.jpg")
    van = next(obj for obj in detection.objects if obj.name == "Van")
    same_box = [van.model_copy(update={"name": name}) for name in ("Van", "Car", "Vehicle", "Tree")]
    detection.objects = same_box

    # Van is a Car, which is a Land vehicle, which is a Vehicle.
    assert [item["objects"] for item in review_items(detection) if item["kind"] == "contested"] == [
        [0, 3],
        [1, 3],
        [2, 3],
    ]


def test_compare_names_the_cells_and_fields_that_changed():
    comparison = compare_reports(
        client.analyze("invoice_1001.jpg"), client.analyze("invoice_1001_revised.jpg")
    )

    cells = [
        (c["row_label"], c["header"], c["left"], c["right"]) for c in comparison["document_table_changes"]
    ]
    assert cells == [
        ("Survey lens, 35 mm", "Qty", "2", "3"),
        ("Survey lens, 35 mm", "Amount", "£680.00", "£1,020.00"),
    ]
    assert comparison["document_field_changes"] == [
        {
            "label": "InvoiceDate",
            "title": "Issue Date",
            "left": "31 Mar 2026",
            "right": "02 Apr 2026",
            "left_index": 1,
            "right_index": 1,
        }
    ]


def _document(fields=(), tables=()) -> AnalysisReport:
    return AnalysisReport(
        image_path="a.png",
        document=DocumentResult(
            model_version="1",
            fields=[
                DocumentField(field_type="KEY_VALUE", label=label, value=value, confidence=1)
                for label, value in fields
            ],
            tables=[
                DocumentTable(
                    row_count=len(rows),
                    column_count=len(rows[0]),
                    header_rows=rows[0],
                    body_rows=rows[1:],
                    cells=[
                        DocumentCell(text=text, row=i, column=j)
                        for i, row in enumerate(rows)
                        for j, text in enumerate(row)
                    ],
                )
                for rows in tables
            ],
        ),
    )


def test_a_change_in_a_repeated_field_is_not_hidden_by_the_last_one():
    left = _document(fields=[("Tax", "1"), ("Total", "9"), ("Tax", "5")])
    right = _document(fields=[("Tax", "2"), ("Total", "9"), ("Tax", "5"), ("Tax", "7")])
    changes = compare_reports(left, right)["document_field_changes"]

    assert [(c["left"], c["right"], c["left_index"], c["right_index"]) for c in changes] == [
        ("1", "2", 0, 0),
        (None, "7", None, 3),
    ]


def _table_changes(left, right) -> list[tuple]:
    changes = compare_reports(_document(tables=left), _document(tables=right))["document_table_changes"]
    return [(c["kind"], c["table"], c["left_row"], c["right_row"], c["left"], c["right"]) for c in changes]


ITEMS = [["No", "Item", "Amount"], ["1", "Lens", "10"], ["2", "Plate", "20"], ["3", "Service", "30"]]
TAXES = [["Rate", "Tax"], ["20%", "12"]]


def test_an_inserted_or_removed_row_is_one_change():
    longer = [ITEMS[0], ["1", "Strap", "5"], *ITEMS[1:]]

    assert _table_changes([ITEMS], [longer]) == [("row", 0, None, 1, None, "1, Strap, 5")]
    assert _table_changes([longer], [ITEMS]) == [("row", 0, 1, None, "1, Strap, 5", None)]


def test_a_changed_cell_is_found_below_an_inserted_and_renumbered_row():
    right = [ITEMS[0], ["1", "Strap", "5"], ["2", "Lens", "10"], ["3", "Plate", "25"], ["4", "Service", "30"]]

    assert _table_changes([ITEMS], [right]) == [
        ("row", 0, None, 1, None, "1, Strap, 5"),
        ("cell", 0, 1, 2, "1", "2"),
        ("cell", 0, 2, 3, "2", "3"),
        ("cell", 0, 2, 3, "20", "25"),
        ("cell", 0, 3, 4, "3", "4"),
    ]


def test_a_removed_table_does_not_shift_the_ones_after_it():
    assert _table_changes([ITEMS, TAXES], [TAXES]) == [("table", 0, None, None, "4 × 3", None)]
    assert _table_changes([ITEMS], [ITEMS, TAXES]) == [("table", 1, None, None, None, "2 × 2")]


def test_compare_reports_features_only_one_side_has():
    comparison = compare_reports(client.analyze("street_dogs.jpg"), client.analyze("departures_board.jpg"))

    assert comparison["left_only_features"] == ["classification", "detection"]
    assert comparison["right_only_features"] == ["text"]
    # The board was never searched for objects, so "Dog: 5 to 0" would be a false statement.
    assert comparison["object_deltas"] == []


def test_batch_totals_every_report():
    names = ("street_dogs.jpg", "departures_board.jpg", "invoice_1001.jpg", "apollo11_crew.jpg")
    batch = summarize_batch([client.analyze(name) for name in names])

    assert batch["report_count"] == 4
    assert (batch["total_faces"], batch["total_ocr_lines"], batch["total_document_fields"]) == (3, 42, 7)
