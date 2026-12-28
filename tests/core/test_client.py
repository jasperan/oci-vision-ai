import base64
import importlib
import io
import shutil
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from oci_vision.core.client import VisionClient, VisionError
from oci_vision.core.models import AnalysisReport, ClassificationResult, DetectionResult
from oci_vision.gallery import get_gallery_path


def test_live_tests_disabled_by_default(monkeypatch):
    monkeypatch.delenv("OCI_VISION_RUN_LIVE", raising=False)

    from tests.conftest import should_run_live_tests

    assert should_run_live_tests() is False


def test_live_tests_enabled_with_env(monkeypatch):
    monkeypatch.setenv("OCI_VISION_RUN_LIVE", "1")

    from tests.conftest import should_run_live_tests

    assert should_run_live_tests() is True


def test_oracle_module_is_lazy_imported():
    sys.modules.pop("oci_vision.oracle", None)
    sys.modules.pop("oracledb", None)

    importlib.import_module("oci_vision.oracle")

    assert "oracledb" not in sys.modules


def test_cli_module_does_not_force_oracle_import():
    sys.modules.pop("oci_vision.oracle", None)
    sys.modules.pop("oci_vision.cli.app", None)
    sys.modules.pop("oracledb", None)

    importlib.import_module("oci_vision.cli.app")

    assert "oracledb" not in sys.modules


def test_web_module_does_not_force_oracle_import():
    sys.modules.pop("oci_vision.oracle", None)
    sys.modules.pop("oci_vision.web.app", None)
    sys.modules.pop("oracledb", None)

    importlib.import_module("oci_vision.web.app")

    assert "oracledb" not in sys.modules


def test_oracle_helpers_skip_import_when_disabled(monkeypatch):
    sys.modules.pop("oci_vision.oracle", None)
    sys.modules.pop("oci_vision.oracle.store", None)
    sys.modules.pop("oracledb", None)
    monkeypatch.delenv("OCI_VISION_ENABLE_ORACLE", raising=False)

    oracle = importlib.import_module("oci_vision.oracle")

    assert oracle.search_if_enabled("invoice") == []
    assert oracle.store_report_if_enabled(AnalysisReport(image_path="demo.png")) is None
    assert "oracledb" not in sys.modules


def test_client_demo_mode():
    client = VisionClient(demo=True)
    assert client.is_demo


def test_client_demo_classify():
    client = VisionClient(demo=True)
    result = client.classify("street_dogs.jpg")
    assert isinstance(result, ClassificationResult)
    assert result.labels[0].name == "Dog"


def test_client_demo_detect():
    client = VisionClient(demo=True)
    result = client.detect_objects("street_dogs.jpg")
    assert isinstance(result, DetectionResult)
    assert len(result.objects) > 0


def test_demo_replays_every_feature_with_geometry():
    client = VisionClient(demo=True)

    text = client.detect_text("departures_board.jpg")
    assert text.lines[0].text == "Departures"
    assert [word.text for word in text.lines[8].words] == ["Budapest-Keleti"]
    assert [
        [p.type for p in face.landmarks][:2] for face in client.detect_faces("apollo11_crew.jpg").faces
    ] == [["LEFT_EYE", "RIGHT_EYE"]] * 3
    document = client.analyze_document("invoice_1001.jpg")
    assert (document.page_count, document.fields[0].label, document.fields[0].value) == (
        1,
        "InvoiceId",
        "INV-1001",
    )
    assert document.tables[0].body_rows[0] == ["Survey lens, 35 mm", "2", "£340.00", "£680.00"]
    located = [*document.fields, *document.tables, *document.tables[0].cells, *document.lines]
    assert all(len(item.bounding_polygon.normalized_vertices) == 4 for item in located)


def test_demo_returns_none_for_a_feature_that_was_not_recorded():
    assert VisionClient(demo=True).detect_text("street_dogs.jpg") is None


def test_threshold_and_max_results_limit_detections():
    client = VisionClient(demo=True)
    assert {o.name for o in client.detect_objects("street_dogs.jpg", threshold=0.95).objects} == {
        "Dog",
        "Bull",
    }
    assert len(client.detect_objects("street_dogs.jpg", max_results=3).objects) == 3
    assert len(client.classify("street_dogs.jpg", max_results=2).labels) == 2


def test_unknown_features_are_refused():
    with pytest.raises(ValueError, match="Unknown feature: colour"):
        VisionClient(demo=True).analyze("street_dogs.jpg", features=["detection", "colour"])


def test_unknown_demo_image_lists_the_bundled_ones():
    with pytest.raises(FileNotFoundError, match="street_dogs.jpg"):
        VisionClient(demo=True).analyze("mystery.png")


# -- Live path, against a stand-in for the SDK client -------------------------------------------------


class _Sdk:
    """Answers like the SDK's service clients and keeps the requests it was sent."""

    def __init__(self, image=None, document=None, error=None):
        self.image, self.document, self.error, self.requests = image, document, error, []

    def analyze_image(self, request):
        return self._answer(request, self.image)

    def analyze_document(self, request):
        return self._answer(request, self.document)

    def _answer(self, request, data):
        self.requests.append(request)
        if self.error:
            raise self.error
        return SimpleNamespace(data=data)


def _live(sdk) -> VisionClient:
    client = VisionClient(
        config={"tenancy": "ocid1.tenancy.oc1..demo"}, compartment_id="ocid1.compartment.oc1..demo"
    )
    client._clients = {"vision": sdk, "document": sdk}
    return client


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "local.jpg"
    Image.new("RGB", (40, 20)).save(path)
    return str(path)


def _box(vm, left=0.1, top=0.1, right=0.4, bottom=0.4):
    corners = [(left, top), (right, top), (right, bottom), (left, bottom)]
    return vm.BoundingPolygon(normalized_vertices=[vm.NormalizedVertex(x=x, y=y) for x, y in corners])


def test_live_image_features_share_one_request(photo):
    import oci.ai_vision.models as vm

    sdk = _Sdk(
        image=vm.AnalyzeImageResult(
            labels=[vm.Label(name="Dog", confidence=0.99)],
            image_objects=[vm.ImageObject(name="Dog", confidence=0.98, bounding_polygon=_box(vm))],
            image_text=vm.ImageText(
                words=[vm.Word(text="STOP", confidence=0.99, bounding_polygon=_box(vm))],
                lines=[vm.Line(text="STOP", confidence=0.97, bounding_polygon=_box(vm), word_indexes=[0])],
            ),
            detected_faces=[
                vm.Face(
                    confidence=0.98,
                    quality_score=0.94,
                    bounding_polygon=_box(vm),
                    landmarks=[vm.Landmark(type="LEFT_EYE", x=0.34, y=0.35)],
                )
            ],
            object_detection_model_version="1.3.557",
        )
    )
    report = _live(sdk).analyze(photo, features="classification,detection,text,faces")

    assert len(sdk.requests) == 1
    features = {feature.feature_type: feature for feature in sdk.requests[0].features}
    assert set(features) == {"IMAGE_CLASSIFICATION", "OBJECT_DETECTION", "TEXT_DETECTION", "FACE_DETECTION"}
    assert features["FACE_DETECTION"].should_return_landmarks is True
    assert report.classification.labels[0].name == "Dog"
    assert report.detection.model_version == "1.3.557"
    assert report.text.lines[0].words[0].text == "STOP"
    assert (report.faces.faces[0].quality_score, report.faces.faces[0].landmarks[0].type) == (
        0.94,
        "LEFT_EYE",
    )


def test_live_result_without_findings_is_empty_rather_than_missing(photo):
    import oci.ai_vision.models as vm

    report = _live(_Sdk(image=vm.AnalyzeImageResult())).analyze(photo, features=["faces", "text"])

    assert report.available_features == ["text", "faces"]
    assert (report.faces.faces, report.text.lines) == ([], [])


def test_live_partial_failures_inside_a_response_are_reported_once(photo):
    import oci.ai_vision.models as vm

    answer = vm.AnalyzeImageResult(errors=[vm.ProcessingError(code="LIMIT", message="Face model busy")])
    report = _live(_Sdk(image=answer)).analyze(photo, features=["faces", "text"])

    assert report.errors == ["LIMIT: Face model busy"]


def test_live_document_keeps_geometry(photo):
    import oci.ai_document.models as vm

    def cell(text, row, column):
        return vm.Cell(
            text=text,
            row_index=row,
            column_index=column,
            confidence=0.9,
            bounding_polygon=_box(vm),
            word_indexes=[],
        )

    def value(name, text):
        return vm.DocumentField(
            field_type="LINE_ITEM_FIELD",
            field_label=vm.FieldLabel(name=name),
            field_value=vm.ValueString(text=text, confidence=0.9, bounding_polygon=_box(vm)),
        )

    def group(items):
        fields = [
            item
            if isinstance(item, vm.DocumentField)
            else vm.DocumentField(field_type="LINE_ITEM", field_value=item)
            for item in items
        ]
        return vm.ValueArray(items=fields)

    page = vm.Page(
        page_number=3,
        lines=[vm.Line(text="INVOICE", confidence=0.99, bounding_polygon=_box(vm), word_indexes=[])],
        words=[],
        document_fields=[
            vm.DocumentField(
                field_type="KEY_VALUE",
                field_label=vm.FieldLabel(name="InvoiceId", confidence=0.98),
                field_value=vm.ValueString(
                    value_type="STRING",
                    text="INV-7",
                    confidence=0.97,
                    bounding_polygon=_box(vm),
                    word_indexes=[],
                ),
            ),
            vm.DocumentField(
                field_type="LINE_ITEM_GROUP",
                field_label=vm.FieldLabel(name="Items"),
                field_value=group([group([value("Quantity", "2"), value("UnitPrice", "$5.00")])]),
            ),
        ],
        tables=[
            vm.Table(
                row_count=2,
                column_count=2,
                confidence=0.96,
                bounding_polygon=_box(vm),
                footer_rows=[],
                header_rows=[vm.TableRow(cells=[cell("Item", 0, 0), cell("Price", 0, 1)])],
                body_rows=[vm.TableRow(cells=[cell("Widget", 1, 0), cell("$10.00", 1, 1)])],
            )
        ],
    )
    sdk = _Sdk(document=vm.AnalyzeDocumentResult(pages=[page], key_value_extraction_model_version="1.0.0"))
    document = _live(sdk).analyze_document(photo, document_type="receipt")

    request = sdk.requests[0]
    assert isinstance(request, vm.AnalyzeDocumentDetails)
    assert request.document_type == "RECEIPT"
    assert {feature.feature_type for feature in request.features} == {
        "TEXT_EXTRACTION",
        "KEY_VALUE_EXTRACTION",
        "TABLE_EXTRACTION",
    }

    assert (document.model_version, document.full_text) == ("1.0.0", "INVOICE")
    assert document.line_items == [{"Quantity": "2", "UnitPrice": "$5.00"}]
    assert len(document.fields) == 1
    assert (document.fields[0].value, document.fields[0].page) == ("INV-7", 3)
    assert document.fields[0].bounding_polygon.bounds == (0.1, 0.1, 0.4, 0.4)
    assert document.tables[0].body_rows == [["Widget", "$10.00"]]
    assert [(c.row, c.column, c.text) for c in document.tables[0].cells][-1] == (1, 1, "$10.00")


def test_live_object_storage_sources(monkeypatch):
    import oci.ai_vision.models as vm

    sdk = _Sdk(image=vm.AnalyzeImageResult())
    client = _live(sdk)
    monkeypatch.setattr(client, "_namespace", lambda: "home")
    client.classify("oci://photos/a/b.jpg")
    client.classify("oci://photos@other/a/b.jpg")

    sent = [(r.image.namespace_name, r.image.bucket_name, r.image.object_name) for r in sdk.requests]
    assert sent == [("home", "photos", "a/b.jpg"), ("other", "photos", "a/b.jpg")]
    with pytest.raises(ValueError, match="oci://bucket/object"):
        client.classify("oci://photos")


def test_live_service_errors_say_what_to_change(photo):
    import oci

    error = oci.exceptions.ServiceError(404, "NotAuthorizedOrNotFound", {}, "Authorization failed")
    with pytest.raises(VisionError, match="404 NotAuthorizedOrNotFound.*policy"):
        _live(_Sdk(error=error)).classify(photo)
    with pytest.raises(VisionError, match="Could not reach OCI Vision"):
        _live(_Sdk(error=oci.exceptions.ConnectTimeout("timed out"))).classify(photo)


def test_live_documents_go_to_document_understanding(photo, monkeypatch):
    """Vision's own AnalyzeDocument was withdrawn in January 2024."""
    import oci

    made = []
    monkeypatch.setattr(
        oci.ai_document,
        "AIServiceDocumentClient",
        lambda config, **_: (
            made.append("document") or _Sdk(document=oci.ai_document.models.AnalyzeDocumentResult())
        ),
    )
    client = _live(None)
    client._clients = {}
    assert client.analyze_document(photo).fields == []
    assert made == ["document"]


def test_a_custom_model_is_sent_to_the_one_feature_it_was_trained_for(photo):
    import oci.ai_vision.models as vm

    sdk = _Sdk(image=vm.AnalyzeImageResult())
    _live(sdk).analyze(photo, ["detection", "text"], model_id="ocid1.model..demo")
    assert sdk.requests[0].features[0].model_id == "ocid1.model..demo"
    with pytest.raises(ValueError, match="either classification or detection"):
        _live(sdk).analyze(photo, model_id="ocid1.model..demo")
    assert len(sdk.requests) == 1


def test_reaching_the_result_cap_is_reported(photo):
    import oci.ai_vision.models as vm

    dogs = [vm.ImageObject(name="Dog", confidence=0.9, bounding_polygon=_box(vm)) for _ in range(3)]
    client = _live(_Sdk(image=vm.AnalyzeImageResult(image_objects=dogs)))
    assert "Stopped at 3 objects" in client.analyze(photo, ["detection"], max_results=3).notices[0]
    # The threshold hides results afterwards; the response was still cut short.
    assert client.analyze(photo, ["detection"], max_results=3, threshold=0.95).notices
    assert client.analyze(photo, ["detection"], max_results=4).notices == []


def test_rotated_photos_are_sent_upright(tmp_path):
    import oci.ai_vision.models as vm

    exif = Image.Exif()
    exif[0x0112] = 6
    path = tmp_path / "phone.jpg"
    Image.new("RGB", (40, 20)).save(path, exif=exif)
    sdk = _Sdk(image=vm.AnalyzeImageResult())
    _live(sdk).classify(str(path))

    sent = Image.open(io.BytesIO(base64.b64decode(sdk.requests[0].image.data)))
    assert (sent.size, sent.getexif().get(0x0112, 1)) == ((20, 40), 1)


def test_untagged_photos_are_sent_as_they_are(photo):
    import oci.ai_vision.models as vm

    sdk = _Sdk(image=vm.AnalyzeImageResult())
    _live(sdk).classify(photo)
    with open(photo, "rb") as file:
        assert base64.b64decode(sdk.requests[0].image.data) == file.read()


def test_files_a_service_would_reject_cost_nothing(tmp_path):
    import oci.ai_document.models as dm

    pdf, webp, large, text = (tmp_path / name for name in ("a.pdf", "a.webp", "large.png", "notes.jpg"))
    pdf.write_bytes(b"%PDF-1.7")
    Image.new("RGB", (8, 8)).save(webp)
    Image.new("RGB", (8, 8)).save(large)
    with large.open("ab") as file:
        file.write(b"0" * (6 * 1024 * 1024))
    text.write_text("hello")

    sdk = _Sdk(document=dm.AnalyzeDocumentResult())
    for path, message in ((webp, "WEBP"), (large, "up to 5 MB"), (text, "Cannot read notes.jpg")):
        with pytest.raises(ValueError, match=message):
            _live(sdk).classify(str(path))
    with pytest.raises(ValueError, match="PDF"):  # Every feature: the document half must not go out alone.
        _live(sdk).analyze(str(pdf))
    with pytest.raises(ValueError, match="Unknown document type: grocery"):
        _live(sdk).analyze_document(str(pdf), document_type="grocery")
    assert sdk.requests == []

    _live(sdk).analyze_document(str(pdf))
    _live(sdk).analyze_document(str(large))
    assert len(sdk.requests) == 2


def test_document_types_match_the_sdk():
    import oci.ai_document.models as dm

    from oci_vision.core.client import DOCUMENT_TYPES

    known = {
        value for name, value in vars(dm.AnalyzeDocumentDetails).items() if name.startswith("DOCUMENT_TYPE_")
    }
    assert set(DOCUMENT_TYPES) <= known


def test_credential_errors_outside_the_analysis_call_are_explained(photo, monkeypatch):
    import oci

    def refuse(error):
        def make(*_, **__):
            raise error

        return make

    client = _live(None)
    client._clients = {}
    bad_key = oci.exceptions.InvalidPrivateKey("The provided key is not a private key")
    monkeypatch.setattr(oci.ai_vision, "AIServiceVisionClient", refuse(bad_key))
    with pytest.raises(VisionError, match="not a private key"):
        client.classify(photo)

    denied = oci.exceptions.ServiceError(401, "NotAuthenticated", {}, "Denied")
    monkeypatch.setattr(oci.object_storage, "ObjectStorageClient", refuse(denied))
    with pytest.raises(VisionError, match="Object Storage returned 401"):
        client.classify("oci://photos/a.jpg")


def test_missing_file_fails_before_credentials_are_needed():
    with pytest.raises(FileNotFoundError, match="missing.jpg"):
        VisionClient().classify("missing.jpg")


def test_client_demo_analyze():
    client = VisionClient(demo=True)
    report = client.analyze("street_dogs.jpg")
    assert isinstance(report, AnalysisReport)
    assert len(report.available_features) >= 2


def test_client_demo_analyze_specific_features():
    client = VisionClient(demo=True)
    report = client.analyze("street_dogs.jpg", features=["classification"])
    assert report.classification is not None
    assert report.detection is None


def test_demo_never_replays_a_response_for_another_image(tmp_path):
    client = VisionClient(demo=True)
    path = tmp_path / "street_dogs.jpg"
    shutil.copy(get_gallery_path() / "images" / "street_dogs.jpg", path)
    assert client.classify(str(path)) == client.classify("street_dogs.jpg") == client.classify("street_dogs")

    Image.new("RGB", (8, 8)).save(path)
    with pytest.raises(ValueError, match="your own file"):
        client.classify(str(path))
    for elsewhere in ("/some/dir/street_dogs.jpg", "oci://bucket/street_dogs.jpg"):
        with pytest.raises(FileNotFoundError):
            client.classify(elsewhere)


@pytest.mark.live
def test_client_live_classify():
    client = VisionClient()
    result = client.classify("oci://vision-bucket/2.jpeg", max_results=10)
    assert isinstance(result, ClassificationResult)
    assert len(result.labels) > 0
