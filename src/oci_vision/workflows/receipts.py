"""Read an invoice or receipt, then check its arithmetic.

A wrong accusation is worse than silence, so a sum is reported as wrong only when every amount that
could explain the gap has been understood. Otherwise the check is left out.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from oci_vision.core.client import VisionClient
from oci_vision.core.models import DocumentResult, DocumentTable

_CENT = Decimal("0.01")
# INV-1001 is a number with a prefix, not minus 1,001 in a currency called INV.
_MONEY = r"(?:[A-Z]{0,2}\$|[€£¥₹₩₽₺]|[A-Z]{3}(?!-)|(?:kr|zł|Rs|Fr|Kč|Ft)\.?)"
_AMOUNT = re.compile(
    rf"(?P<open>[(-]?)\s*(?:{_MONEY}\s*)?(?P<sign>-?)(?P<digits>\d[\d.,'\s]*?)\s*{_MONEY}?(?P<close>[)-]?)"
)


def parse_amount(text: str, decimal: str | None = None) -> Decimal | None:
    """Read ``£1,168.80``, ``(12.50)``, ``1.234,56 €``, ``5.00-`` or ``USD40``.

    ``decimal`` is the document's decimal separator, which settles ``1.500``. Without it that text
    is ambiguous, and ambiguous or unreadable text gives ``None``.
    """
    match = _AMOUNT.fullmatch(text.replace("−", "-").strip())
    if match is None:
        return None
    digits = re.sub(r"['\s]", "", match["digits"])
    marks = [c for c in digits if c in ".,"]
    if len(set(marks)) == 2:  # 1.234,56: the last mark is the decimal one.
        digits = digits.replace(marks[0], "").replace(marks[-1], ".")
    elif len(marks) > 1:  # 1,234,567
        digits = digits.replace(marks[0], "")
    elif marks:
        whole, tail = digits.split(marks[0])
        if len(tail) == 3 and whole != "0" and decimal != marks[0]:
            if decimal is None and marks[0] == ".":
                return None
            digits = whole + tail
        else:
            digits = f"{whole}.{tail}"
    value = Decimal(digits)
    return -value if match["open"] or match["sign"] or match["close"] == "-" else value


def _near(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= _CENT


def _decimal_mark(texts: Iterable[str]) -> str | None:
    """The mark in front of a final pair of digits, if the document agrees with itself."""
    found = {match[1] for text in texts if (match := re.search(r"([.,])\d\d\D*$", text))}
    return found.pop() if len(found) == 1 else None


# -- Totals ----------------------------------------------------------------------------------------

_SUBTOTAL = r"(sub ?|net )total"
_TAX = r"(total |sales )?(tax|vat|[csi]?gst|hst|pst|qst)"
_CHARGE = r"(shipping|delivery|freight|postage|handling|tip|gratuity|service charge)( cost| fee| charge)?"
_DISCOUNT = r"(total )?discount( amount)?"
_TOTAL = r"(invoice |grand )?total( due| amount)?"
_DUE = r"(amount|balance) due"
_SUMMARY = re.compile(rf"({_SUBTOTAL}|{_TAX}|{_CHARGE}|{_DISCOUNT}|{_TOTAL}|{_DUE})\b")


def _words(label: str) -> str:
    """``InvoiceTotal``, ``Invoice total:`` and ``Invoice total (GBP)`` are the same key."""
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label)
    return re.sub(r"\([^)]*\)|\d+([.,]\d+)?\s*%|[:*@]", "", spaced).lower().strip()


@dataclass(slots=True)
class _Amount:
    index: int
    name: str
    value: Decimal | None


@dataclass(slots=True)
class _Totals:
    """The document's summary, sorted by what each amount does to the total."""

    subtotal: _Amount | None = None
    total: _Amount | None = None
    taxes: list[_Amount] = field(default_factory=list)
    charges: list[_Amount] = field(default_factory=list)
    discounts: list[_Amount] = field(default_factory=list)
    complete: bool = True  # False once an amount turns up that we cannot place.

    @property
    def net(self) -> Decimal:
        """Everything between the subtotal and the total. Discounts are printed with either sign."""
        plus = sum((a.value for a in [*self.taxes, *self.charges]), Decimal())
        return plus - sum((abs(a.value) for a in self.discounts), Decimal())


def _totals(document: DocumentResult, read: Callable[[str], Decimal | None]) -> _Totals:
    totals = _Totals()
    due = None
    for index, item in enumerate(document.fields):
        words = _words(item.label)
        amount = _Amount(index, item.title, read(item.value))
        group = next(
            (
                g
                for p, g in [(_TAX, "taxes"), (_CHARGE, "charges"), (_DISCOUNT, "discounts")]
                if re.fullmatch(p, words)
            ),
            None,
        )
        if group:
            if amount.value is None:
                totals.complete = False  # A tax field that holds a rate, for instance.
            else:
                getattr(totals, group).append(amount)
        elif amount.value is None:
            continue
        elif re.fullmatch(_SUBTOTAL, words):
            totals.subtotal = totals.subtotal or amount
        elif re.fullmatch(_TOTAL, words):
            totals.total = totals.total or amount
        elif re.fullmatch(_DUE, words):
            due = amount
        elif re.search(r"[.,]\d\d\D*$", item.value) and not re.search(r"date|period", words):
            totals.complete = False
    if stated := [
        tax for tax in totals.taxes if _words(tax.name).startswith("total") or _is_total_tax(document, tax)
    ]:
        totals.taxes = stated[:1]
    if not totals.taxes:
        # The service may read "SGST @2.5% 12.50" and still not return a tax field. Then we know of an
        # amount but not what it is.
        known = rf"({_TAX}|{_CHARGE}|{_DISCOUNT})[\s\d.,-]*"
        if any(re.fullmatch(known, _words(line.text)) for line in document.lines):
            totals.complete = False
    # What is left to pay equals the total only when nothing was paid before.
    totals.total = totals.total or (due if totals.complete else None)
    return totals


def _is_total_tax(document: DocumentResult, tax: _Amount) -> bool:
    return _words(document.fields[tax.index].label) == "total tax"


# -- Lines -----------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Line:
    name: str
    amount: Decimal | None
    amount_text: str
    quantity: Decimal | None = None
    price: Decimal | None = None
    cells: dict[str, list[int]] = field(default_factory=dict)  # Column name to [table, row, column].


def _count(text: str, read: Callable[[str], Decimal | None]) -> Decimal | None:
    """A quantity, with or without its unit: ``4``, ``10 pcs`` or ``1.500 kg``."""
    return read(re.sub(r"\s*[a-zA-Z]+\.?$", "", text))


def _column(headers: list[str], wanted: str, unwanted: str) -> int | None:
    return next(
        (i for i, h in enumerate(headers) if re.search(wanted, h) and not re.search(unwanted, h)), None
    )


def _table_lines(number: int, table: DocumentTable, read: Callable[[str], Decimal | None]) -> list[_Line]:
    headers = [header.lower() for header in table.header_rows]
    amount = _column(headers, r"amount|total", r"tax|vat|gst|qty|quantity|discount|rate")
    if amount is None:
        return []
    quantity = _column(headers, r"qty|quantity", r"$^")
    price = _column(headers, r"price|unit cost|rate", r"tax|vat|gst")
    price = _column(headers, r"^unit$", r"$^") if price is None else price
    if quantity == price or any(re.search(r"discount|tax|vat|gst", header) for header in headers):
        price = None  # Quantity times price is not the whole story in this table.

    def text(row: list[str], column: int | None) -> str:
        return row[column] if column is not None and column < len(row) else ""

    lines = []
    for row_number, row in enumerate(table.body_rows, table.header_row_count):
        name = next((cell for cell in row if cell.strip()), "")
        if _SUMMARY.match(_words(name)):
            continue
        columns = {"quantity": quantity, "price": price, "amount": amount}
        cells = {key: [number, row_number, column] for key, column in columns.items() if column is not None}
        lines.append(
            _Line(
                name,
                read(text(row, amount)),
                text(row, amount),
                _count(text(row, quantity), read),
                read(text(row, price)),
                cells,
            )
        )
    return lines


def _item_lines(document: DocumentResult, read: Callable[[str], Decimal | None]) -> list[_Line]:
    """The lines the service grouped as items."""

    def value(item: dict[str, str], *names: str) -> str:
        return next((item[name] for name in names if name in item), "")

    return [
        _Line(
            value(item, "Description", "Name", "ItemName", "Items") or f"Line {number}",
            read(value(item, "Amount", "ItemTotalPrice")),
            value(item, "Amount", "ItemTotalPrice"),
            _count(value(item, "Quantity", "ItemQuantity"), read),
            read(value(item, "UnitPrice", "ItemPrice")),
        )
        for number, item in enumerate(document.line_items, 1)
    ]


def _printed_lines(document: DocumentResult, read: Callable[[str], Decimal | None]) -> list[_Line]:
    """The lines of the one table that lists items, or nothing if several could be it."""
    found: dict[tuple[str, ...], list[_Line]] = {}
    for number, table in enumerate(document.tables):
        if lines := _table_lines(number, table, read):
            # A table that continues on the next page repeats its header.
            found.setdefault(tuple(table.header_rows), []).extend(lines)
    if len(found) > 1:  # A tax summary often looks like a second item table. Items have a price or a count.
        found = {
            key: lines
            for key, lines in found.items()
            if any("quantity" in line.cells or "price" in line.cells for line in lines)
        }
    return next(iter(found.values())) if len(found) == 1 else []


# -- Checks ----------------------------------------------------------------------------------------


def _dropped(printed: list[_Line], grouped: list[_Line], gap: Decimal) -> list[_Line]:
    """Table rows that never became line items, if they explain the gap exactly."""
    names = {line.name.casefold() for line in grouped}
    missing = [line for line in printed if line.name.casefold() not in names and line.amount is not None]
    return missing if _near(sum((line.amount for line in missing), Decimal()), gap) else []


def reconcile(document: DocumentResult) -> list[dict[str, Any]]:
    """Check every sum the document lets us recompute.

    Each check names the amounts it used, as positions in ``document.fields`` and as
    ``[table, row, column]``, so a page can point at them.
    """
    texts = [item.value for item in document.fields]
    texts += [cell for table in document.tables for row in table.body_rows for cell in row]
    texts += [value for item in document.line_items for value in item.values()]
    mark = _decimal_mark(texts)

    def read(text: str) -> Decimal | None:
        return parse_amount(text, mark)

    # The service reads the items twice: as a table and as grouped line items. The two can disagree.
    printed, grouped = _printed_lines(document, read), _item_lines(document, read)
    totals = _totals(document, read)
    checks: list[dict[str, Any]] = []

    def check(
        name: str,
        stated: Decimal,
        computed: Decimal,
        *,
        slack: Decimal = _CENT,
        target: _Amount | None = None,
        amounts: Iterable[_Amount] = (),
        cells: Iterable[list[int]] = (),
        note: str = "",
    ) -> None:
        checks.append(
            {
                "check": name,
                # The field holding the stated amount, or None when it is a table cell.
                "field": document.fields[target.index].label if target else None,
                "stated": f"{stated:,.2f}",
                "computed": f"{computed:,.2f}",
                "ok": abs(stated - computed) <= slack,
                "fields": [amount.index for amount in [*amounts, *([target] if target else [])]],
                "cells": list(cells),
                "note": note,
            }
        )

    located = {line.name.casefold(): line.cells for line in printed}
    for line in grouped if any(line.price is not None for line in grouped) else printed:
        if line.amount is None or line.quantity is None or line.price is None:
            continue
        # A printed unit price is rounded, and the rounding grows with the quantity.
        slack = _CENT + abs(line.quantity) * Decimal(5).scaleb(min(line.price.as_tuple().exponent, -2) - 1)
        computed = abs(line.quantity * line.price).copy_sign(line.amount)  # Credits print either sign.
        check(
            f"{line.name}: quantity × price",
            line.amount,
            computed,
            slack=slack,
            cells=(line.cells or located.get(line.name.casefold(), {})).values(),
        )

    subtotal, total = totals.subtotal, totals.total
    target = subtotal or total
    sources = {"Table rows" if grouped else "Line items": printed, "Line items": grouped or printed}
    for source, lines in sources.items():
        items = [line for line in lines if line.amount is not None or line.amount_text.strip()]
        if not target or not items or any(line.amount is None for line in items):
            continue
        summed = sum((line.amount for line in items), Decimal())
        # Lines may be printed before or after tax and discounts. Any reading that fits will do.
        readings = {"add up to": Decimal()}
        if totals.taxes:
            readings["plus tax add up to"] = sum((a.value for a in totals.taxes), Decimal())
        if totals.discounts:
            readings["less discount add up to"] = -sum((abs(a.value) for a in totals.discounts), Decimal())
        if target is total:
            readings["plus tax and other charges add up to"] = totals.net
        fits = next((name for name, more in readings.items() if _near(summed + more, target.value)), None)
        # With a subtotal, nothing stands between the lines and the sum, so a gap is always worth reporting.
        if not fits and not totals.complete and target is total:
            continue
        dropped = [] if fits or lines is printed else _dropped(printed, grouped, target.value - summed)
        check(
            f"{source} {fits or 'add up to'} {target.name}",
            target.value,
            summed + readings[fits or "add up to"],
            target=target,
            cells=[line.cells["amount"] for line in dropped or items if line.cells],
            note="".join(
                f"{line.name}, {line.amount:,.2f}, is in the table but missing from the line items. "
                for line in dropped
            ).strip(),
        )
    if subtotal and total:
        computed = subtotal.value + totals.net
        included = sum((tax.value for tax in totals.taxes), Decimal())
        if included and _near(computed - included, total.value):
            # Receipts often print the tax that is already inside the total.
            check(
                f"{subtotal.name} matches {total.name}, tax included",
                total.value,
                computed - included,
                target=total,
                amounts=[subtotal],
            )
        elif _near(computed, total.value) or totals.complete:
            extras = "".join(f" plus {a.name}" for a in [*totals.taxes, *totals.charges])
            extras += "".join(f" less {a.name}" for a in totals.discounts)
            check(
                f"{subtotal.name}{extras} is {total.name}"
                if extras
                else f"{subtotal.name} matches {total.name}",
                total.value,
                computed,
                target=total,
                amounts=[subtotal, *totals.taxes, *totals.charges, *totals.discounts],
            )
    return checks


def receipt_workflow(client: VisionClient, image: str, *, document_type: str = "INVOICE") -> dict[str, Any]:
    document = client.analyze_document(image, document_type=document_type) or DocumentResult(
        model_version="none"
    )
    checks = reconcile(document)
    table_rows = [
        dict(zip(table.header_rows, row))
        for table in document.tables
        if table.header_rows
        for row in table.body_rows
    ]
    return {
        "field_count": len(document.fields),
        "fields": {item.label: item.value for item in document.fields},
        "titles": {item.label: item.title for item in document.fields},
        "table_count": len(document.tables),
        "page_count": document.page_count,
        "line_items": table_rows or document.line_items,
        "checks": checks,
        # None means there was nothing to check, which is not the same as passing.
        "reconciled": all(item["ok"] for item in checks) if checks else None,
    }
