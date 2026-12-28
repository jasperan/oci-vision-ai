from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from oci_vision import VisionClient
from oci_vision.core.models import DocumentField, DocumentResult, DocumentTable
from oci_vision.workflows import (
    archive_search_workflow,
    inspection_workflow,
    receipt_workflow,
    shelf_audit_workflow,
)
from oci_vision.workflows.receipts import parse_amount, reconcile
from tests.invoices import invoice, revised_invoice

client = VisionClient(demo=True)


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("£1,168.80", "1168.80"),
        ("$10.00", "10"),
        ("1.234,56 €", "1234.56"),
        ("(12.50)", "-12.50"),
        ("-4.00", "-4"),
        ("USD 1,000", "1000"),
        ("A$1,000", "1000"),
        ("1,234", "1234"),
        ("2", "2"),
        ("1'250.00", "1250"),
        ("INV-1001", None),
        ("30 Apr 2026", None),
        ("20%", None),
        ("", None),
        ("n/a", None),
        ("35 mm", None),
    ],
)
def test_parse_amount(text, amount):
    assert parse_amount(text) == (None if amount is None else Decimal(amount))


def test_receipt_that_adds_up():
    assert {check["ok"] for check in reconcile(invoice().document)} == {True}


def test_receipt_whose_total_was_not_updated():
    failed = [check for check in reconcile(revised_invoice().document) if not check["ok"]]
    assert [(c["field"], c["stated"], c["computed"]) for c in failed] == [("Subtotal", "974.00", "1,314.00")]


def test_a_real_bill_whose_line_items_lost_a_dish():
    summary = receipt_workflow(client, "restaurant_bill.jpg", document_type="RECEIPT")
    checks = {check["check"]: check for check in summary["checks"]}

    assert summary["reconciled"] is False
    assert summary["fields"]["MerchantName"] == "HOTEL VISHWANAND"
    assert checks["Table rows add up to Subtotal"]["ok"]
    lost = checks.pop("Line items add up to Subtotal")
    assert (lost["computed"], lost["stated"], lost["cells"]) == ("300.00", "500.00", [[0, 2, 2]])
    assert lost["note"].startswith("TRIPLE SEZ FRIED RICE, 200.00")
    # The page prints SGST and CGST, but no tax field came back, so 500 to 525 is not called an error.
    assert all(check["ok"] for check in checks.values())
    assert not any("Total" in name and name.startswith("Subtotal") for name in checks)


def test_receipt_with_nothing_to_check_is_not_called_correct():
    assert receipt_workflow(client, "waterhole.jpg")["reconciled"] is None


def _document(fields: dict[str, str], header: list[str], *rows: list[str]) -> DocumentResult:
    return DocumentResult(
        model_version="1",
        fields=[
            DocumentField(field_type="KEY_VALUE", label=k, value=v, confidence=1) for k, v in fields.items()
        ],
        tables=[
            DocumentTable(
                row_count=len(rows) + 1, column_count=len(header), header_rows=header, body_rows=list(rows)
            )
        ],
    )


def test_reconcile_without_a_subtotal_uses_the_total():
    document = _document({"Total": "$15.00"}, ["Item", "Amount"], ["Tea", "$5.00"], ["Cake", "$10.00"])
    assert [(c["check"], c["ok"]) for c in reconcile(document)] == [("Line items add up to Total", True)]


def test_reconcile_understands_the_service_key_names_and_line_items():
    document = _document(
        {"Subtotal": "$10.00", "TotalTax": "$1.00", "ShippingCost": "$4.00", "InvoiceTotal": "$15.00"}, []
    )
    document.line_items = [
        {"ItemName": "Tea", "ItemQuantity": "2", "ItemPrice": "$5.00", "ItemTotalPrice": "$10.00"}
    ]
    assert [(c["check"], c["ok"]) for c in reconcile(document)] == [
        ("Tea: quantity × price", True),
        ("Line items add up to Subtotal", True),
        ("Subtotal plus Total Tax plus Shipping Cost is Invoice Total", True),
    ]


_LINES = (["Item", "Qty", "Unit price", "Amount"], ["A", "2", "10.00", "20.00"], ["B", "1", "30.00", "30.00"])


@pytest.mark.parametrize(
    ("fields", "table"),
    [
        ({"Subtotal": "50.00", "Discount": "-5.00", "Tax": "4.50", "Total": "49.50"}, _LINES),
        ({"SubTotal": "50.00", "TotalDiscount": "5.00", "TotalTax": "4.50", "InvoiceTotal": "49.50"}, _LINES),
        ({"Subtotal": "50.00", "Tax": "8.33", "Total": "50.00"}, _LINES),  # Tax already inside.
        ({"Tax": "10.00", "Total": "60.00"}, _LINES),  # No subtotal.
        (
            {"Subtotal": "50.00", "Total": "50.00"},
            (*_LINES, ["Subtotal", "", "", "50.00"], ["Total", "", "", "50.00"]),
        ),
        ({"Subtotal": "50.00", "CGST": "4.50", "SGST": "4.50", "Total": "59.00"}, _LINES),
        ({"Subtotal": "50.00", "Tax": "5.00", "AmountPaid": "20.00", "AmountDue": "35.00"}, _LINES),
        ({"Subtotal": "50.00", "Tax": "20%", "Total": "60.00"}, _LINES),
        (
            {"Subtotal": "48.00"},
            (
                ["Item", "Qty", "Price", "Discount", "Amount"],
                ["A", "2", "10.00", "10%", "18.00"],
                ["B", "1", "30.00", "", "30.00"],
            ),
        ),
        (
            {"Subtotal": "50.00"},
            (["Item", "Qty", "Unit", "Price", "Amount"], ["A", "5", "1", "10.00", "50.00"]),
        ),
        ({"Subtotal": "4.50"}, (_LINES[0], ["Cheese, kg", "1.500", "3.00", "4.50"])),
        ({"Subtotal": "3,75"}, (_LINES[0], ["Cheese", "1,250 kg", "3,00", "3,75"])),
        ({"Subtotal": "15.00"}, (_LINES[0], ["A", "2", "10.00", "20.00"], ["Credit", "1", "5.00", "5.00-"])),
        ({"Subtotal": "333.33"}, (_LINES[0], ["Screws", "1000", "0.33", "333.33"])),
    ],
)
def test_reconcile_does_not_accuse_a_correct_document(fields, table):
    checks = reconcile(_document(fields, *table))
    assert checks
    assert [check for check in checks if not check["ok"]] == []


def test_reconcile_still_finds_a_wrong_total():
    fields = {"Subtotal": "50.00", "Discount": "5.00", "Tax": "4.50", "Total": "59.50"}
    failed = [c for c in reconcile(_document(fields, *_LINES)) if not c["ok"]]
    assert [(c["check"], c["computed"], c["fields"]) for c in failed] == [
        ("Subtotal plus Tax less Discount is Total", "49.50", [0, 2, 1, 3])
    ]


def test_reconcile_ignores_a_tax_summary_table():
    document = _document({"Subtotal": "50.00", "Tax": "5.00", "Total": "55.00"}, *_LINES)
    summary = _document({}, ["Tax rate", "Net amount", "Tax amount"], ["10%", "50.00", "5.00"])
    document.tables += summary.tables
    assert all(check["ok"] for check in reconcile(document))


def test_reconcile_points_at_the_amounts_it_used():
    checks = reconcile(revised_invoice().document)
    wrong = next(check for check in checks if not check["ok"])
    assert (wrong["fields"], wrong["cells"]) == ([4], [[0, 1, 3], [0, 2, 3], [0, 3, 3]])


def test_reconcile_skips_unreadable_rows_and_allows_a_cent_of_rounding():
    document = _document(
        {},
        ["Item", "Qty", "Unit price", "Amount"],
        ["Wire", "3", "$0.333", "$1.00"],
        ["Note", "", "", "see over"],
    )
    assert [(check["check"], check["ok"]) for check in reconcile(document)] == [
        ("Wire: quantity × price", True)
    ]


def test_shelf_audit_says_which_counts_to_distrust():
    summary = shelf_audit_workflow(client, "waterhole.jpg")

    assert summary["objects"]["Deer"] == 5
    assert summary["lowest_confidence"]["Deer"] == 0.8319
    assert summary["review"][0].startswith("One box, two labels: Deer")


def test_inspection_combines_features():
    summary = inspection_workflow(client, "waterhole.jpg")
    assert summary["classification"][0] == "Springbok" and summary["detection"]["Giraffe"] == 2


def test_archive_search_returns_where_it_matched():
    documents = {
        "first.jpg": invoice().document,
        "second.jpg": revised_invoice().document,
        "photo.jpg": None,
    }
    archive = SimpleNamespace(analyze_document=lambda image, **_: documents[image])

    assert archive_search_workflow(archive, list(documents), "inv-1001")["match_count"] == 2
    revised = archive_search_workflow(archive, list(documents), "02 apr")
    assert [(m["image"], m["hits"]) for m in revised["matches"]] == [
        ("second.jpg", ["Issue Date: 02 Apr 2026"])
    ]
