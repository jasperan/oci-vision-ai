from __future__ import annotations

from collections import Counter

from oci_vision import VisionClient
from oci_vision.viewer import build_comparison, build_view, load_truth

client = VisionClient(demo=True)


def _view(name: str) -> dict:
    report = client.analyze(name)
    return build_view(report, demo=True, truth=load_truth(name) if report.detection else None)


def test_each_detection_gets_a_verdict_and_wrong_ones_name_what_is_there():
    marks = _view("street_dogs.jpg")["marks"]

    assert Counter(mark.get("verdict") for mark in marks) == {"right": 8, "wrong": 2, None: 1}
    assert {mark["label"]: mark["actual"] for mark in marks if mark.get("verdict") == "wrong"} == {
        "Bull": "Dog",
        "Bear": "Dog",
    }
    # Trees were never labelled, so that detection is not judged.
    assert next(mark for mark in marks if mark["label"] == "Tree").get("verdict") is None


def test_each_labelled_object_knows_which_detection_found_it():
    view = _view("street_dogs.jpg")
    ids = {mark["id"] for mark in view["marks"]}
    found = [obj["found_by"] for obj in view["truth"]["objects"]]

    assert found.count(None) == 9
    assert set(found) - {None} <= ids
    assert len(set(found) - {None}) == 8


def test_failed_check_names_a_field_the_page_can_highlight():
    view = _view("invoice_1001_revised.jpg")
    failed = [check for check in view["checks"] if not check["ok"]]

    assert [check["field"] for check in failed] == ["Subtotal"]
    assert any(mark["kind"] == "field" and mark["label"] == "Subtotal" for mark in view["marks"])


def test_comparison_points_at_the_marks_that_changed():
    comparison = build_comparison(_view("invoice_1001.jpg"), _view("invoice_1001_revised.jpg"))
    by_id = {mark["id"]: mark for mark in comparison["right"]["marks"]}

    pointed = {
        change["what"]: [by_id[i]["label"] for i in change["right_marks"]] for change in comparison["changes"]
    }
    assert pointed == {
        "Survey lens, 35 mm: Qty": ["3"],
        "Survey lens, 35 mm: Amount": ["£1,020.00"],
        "Issue Date": ["Issue Date"],
    }


def test_a_failed_check_and_a_contested_box_point_at_their_marks():
    invoice = _view("invoice_1001_revised.jpg")
    labels = {mark["id"]: mark["label"] for mark in invoice["marks"]}
    wrong = next(check for check in invoice["checks"] if not check["ok"])
    assert [labels[i] for i in wrong["marks"]] == ["£1,020.00", "£114.00", "£180.00", "Subtotal"]
    assert labels[wrong["stated_mark"]] == "Subtotal"

    dogs = _view("street_dogs.jpg")
    labels = {mark["id"]: mark["label"] for mark in dogs["marks"]}
    assert [[labels[i] for i in flag["marks"]] for flag in dogs["review"]] == [["Bear", "Dog"]]


def test_live_results_never_borrow_a_bundled_image_description(tmp_path):
    report = client.analyze("street_dogs.jpg")
    view = build_view(report, demo=False)

    assert view["provenance"]["kind"] == "live"
    assert view["title"] == "street_dogs.jpg"
    assert "--demo" not in view["command"]
