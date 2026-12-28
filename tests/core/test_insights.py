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
from oci_vision.core.models import (
    AnalysisReport,
    BoundingPolygon,
    DetectedObject,
    DetectionResult,
    DocumentCell,
    DocumentField,
    DocumentResult,
    DocumentTable,
    Vertex,
)
from tests.invoices import invoice, revised_invoice

client = VisionClient(demo=True)


def test_summary_counts_objects_by_class():
    summary = summarize_report(client.analyze("waterhole.jpg"))

    assert summary["top_label"] == "Springbok"
    assert summary["object_counts"] == {"Deer": 5, "Camel": 1, "Giraffe": 2, "Tree": 1}


def test_repeated_field_labels_are_all_counted():
    field = DocumentField(field_type="KEY_VALUE", label="Total", value="1", confidence=1)
    report = AnalysisReport(
        image_path="a.png", document=DocumentResult(model_version="1", fields=[field, field])
    )

    assert summarize_report(report)["document_field_count"] == 2


def test_contested_boxes_finds_the_deer_that_is_also_a_giraffe():
    pairs = contested_boxes(client.detect_objects("waterhole.jpg"))

    assert [(a.name, b.name) for a, b in pairs] == [("Deer", "Giraffe")]
    assert "One box, two labels: Deer 90.3% and Giraffe 81.5%" in report_insights(
        client.analyze("waterhole.jpg")
    )


def test_a_class_and_its_ancestor_on_one_box_agree():
    detection = client.detect_objects("waterhole.jpg")
    deer = detection.objects[0]
    detection.objects = [
        deer.model_copy(update={"name": name}) for name in ("Deer", "Mammal", "Animal", "Tree")
    ]

    # The response says a Deer is a Mammal, which is a Vertebrate, which is an Animal.
    assert [item["objects"] for item in review_items(detection) if item["kind"] == "contested"] == [
        [0, 3],
        [1, 3],
        [2, 3],
    ]


def test_compare_names_the_cells_and_fields_that_changed():
    comparison = compare_reports(invoice(), revised_invoice())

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


def test_two_sizes_of_one_photo_are_compared_place_by_place():
    comparison = compare_reports(client.analyze("waterhole.jpg"), client.analyze("waterhole_small.jpg"))

    assert [(c["left"], c["right"]) for c in comparison["object_changes"]] == [
        ("Giraffe 86.7%", "Bird 79.5%"),
        ("Camel 89.2%", "Horse 85.2%, Camel 78.9%"),
        ("Deer 84.3%", None),
        ("Deer 90.3%, Giraffe 81.5%", None),
        ("Tree 80.7%", None),
    ]


def test_photos_of_different_scenes_are_compared_by_count_alone():
    def scene(*lefts: float) -> AnalysisReport:
        def box(x: float) -> BoundingPolygon:
            corners = [(x, 0), (x + 0.1, 0), (x + 0.1, 0.1), (x, 0.1)]
            return BoundingPolygon(normalized_vertices=[Vertex(x=a, y=b) for a, b in corners])

        objects = [DetectedObject(name="Dog", confidence=0.9, bounding_polygon=box(x)) for x in lefts]
        return AnalysisReport(
            image_path="a.png", detection=DetectionResult(model_version="1", objects=objects)
        )

    comparison = compare_reports(scene(0, 0.2, 0.4), scene(0.6, 0.8))
    assert comparison["object_changes"] == []
    assert [d["delta"] for d in comparison["object_deltas"]] == [-1]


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
    comparison = compare_reports(client.analyze("waterhole.jpg"), client.analyze("departures_board.jpg"))

    assert comparison["left_only_features"] == ["classification", "detection"]
    assert comparison["right_only_features"] == ["text"]
    # The board was never searched for objects, so "Deer: 5 to 0" would be a false statement.
    assert comparison["object_deltas"] == []


def test_batch_totals_every_report():
    names = ("waterhole.jpg", "departures_board.jpg", "restaurant_bill.jpg", "apollo11_crew.jpg")
    batch = summarize_batch([client.analyze(name) for name in names])

    assert batch["report_count"] == 4
    assert (batch["total_faces"], batch["total_ocr_lines"], batch["total_document_fields"]) == (3, 58, 7)
