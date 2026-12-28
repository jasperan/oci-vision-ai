from __future__ import annotations

import json

import pytest
from PIL import Image
from typer.testing import CliRunner

from oci_vision.cli.app import app
from oci_vision.core.recording import record_fixture

TEXT = {
    "text_detection_model_version": "2.1",
    "image_text": {
        "words": [],
        "lines": [{"text": "Hi", "confidence": 0.9, "bounding_polygon": {"normalized_vertices": []}}],
    },
    "something_oci_adds_later": {"kept": True},
}


@pytest.fixture
def image(tmp_path):
    path = tmp_path / "sample.png"
    Image.new("RGB", (8, 8)).save(path)
    return path


def test_recording_keeps_the_response_untouched_and_states_its_origin(tmp_path, image):
    root = tmp_path / "gallery"
    entry = record_fixture(image_path=image, feature="text", response_payload=TEXT, gallery_root=root)

    assert json.loads((root / "responses" / "sample_text.json").read_text()) == TEXT
    assert (root / "images" / "sample.png").exists()
    assert entry["provenance"] == {"kind": "recorded", "source": "OCI Vision, text 2.1"}
    assert json.loads((root / "manifest.json").read_text())["images"] == [entry]


def test_recording_again_adds_a_feature_and_keeps_the_description(tmp_path, image):
    root = tmp_path / "gallery"
    record_fixture(
        image_path=image, feature="text", response_payload=TEXT, gallery_root=root, description="A sign"
    )
    entry = record_fixture(
        image_path=image, feature="faces", response_payload={"detected_faces": []}, gallery_root=root
    )

    assert entry["features"] == ["text", "faces"]
    assert entry["description"] == "A sign"


def test_cli_refuses_a_list_and_an_id_with_a_folder(tmp_path, image):
    (tmp_path / "list.json").write_text("[]")
    root = tmp_path / "gallery"
    args = ["record-demo", str(image), "--feature", "text", "--response-json", str(tmp_path / "list.json")]
    args += ["--gallery-root", str(root)]
    assert "not an OCI text response" in CliRunner().invoke(app, args).output
    assert CliRunner().invoke(app, [*args, "--image-id", "../../up"]).exit_code == 2
    assert not root.exists()


def test_cli_refuses_a_response_demo_mode_could_not_replay(tmp_path, image):
    (tmp_path / "bad.json").write_text('{"image_text": {"lines": [{"wrong": 1}]}}')
    root = tmp_path / "gallery"
    result = CliRunner().invoke(
        app,
        [
            "record-demo",
            str(image),
            "--feature",
            "text",
            "--response-json",
            str(tmp_path / "bad.json"),
            "--gallery-root",
            str(root),
        ],
    )

    assert result.exit_code == 1
    assert "not an OCI text response" in result.output
    assert not root.exists()


def test_cli_records_from_a_saved_response(tmp_path, image):
    (tmp_path / "text.json").write_text(json.dumps(TEXT))
    root = tmp_path / "gallery"
    result = CliRunner().invoke(
        app,
        [
            "record-demo",
            str(image),
            "--feature",
            "text",
            "--response-json",
            str(tmp_path / "text.json"),
            "--gallery-root",
            str(root),
        ],
    )

    assert result.exit_code == 0, result.output
    assert (root / "responses" / "sample_text.json").exists()
