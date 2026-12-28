from __future__ import annotations

import json
import re

import pytest
from httpx import ASGITransport, AsyncClient

from oci_vision.core.client import VisionError
from oci_vision.core.models import AnalysisReport
from oci_vision.gallery import get_gallery_path
from oci_vision.web.app import create_app


def _client(demo: bool = True, base_url: str = "http://localhost:8000", **options) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=create_app(demo=demo, **options)), base_url=base_url)


def _data(html: str) -> dict:
    return json.loads(re.search(r'id="data">(.*?)</script>', html, re.S)[1])


@pytest.fixture
def analysed(monkeypatch):
    """Replace the live client and record what the HTTP layer asks it to analyse."""
    targets: list[tuple[str, object]] = []

    def analyze(self, image, features="all", **_):
        targets.append((image, features))
        return AnalysisReport(image_path=image)

    monkeypatch.setattr("oci_vision.core.client.VisionClient.analyze", analyze)
    return targets


# -- Pages --------------------------------------------------------------------------------------------


async def test_landing_page_shows_the_judged_response():
    async with _client() as client:
        response = await client.get("/")
    data = _data(response.text)
    assert data["name"] == "street_dogs.jpg"
    assert sum(obj["found_by"] is None for obj in data["truth"]["objects"]) == 9


async def test_pages_need_no_inline_script_and_say_so():
    async with _client() as client:
        for path in ("/", "/compare"):
            response = await client.get(path)
            policy = response.headers["content-security-policy"]
            assert "default-src 'self'" in policy and "script-src" not in policy
            assert not re.search(r"<script(?![^>]*(?:src=|application/json))", response.text)
            assert not re.search(r"\son\w+=", response.text.split('id="data"')[0])


async def test_every_asset_a_page_names_is_served():
    async with _client() as client:
        html = (await client.get("/")).text
        targets = re.findall(r'(?:src|href)="(/[^"]*)"', html) + [_data(html)["src"]]
        targets += [
            "/static/" + path
            for path in re.findall(r'url\("([^"]+)"\)', (await client.get("/static/viewer.css")).text)
        ]
        for target in targets:
            assert (await client.get(target)).status_code == 200, target


async def test_compare_defaults_to_the_two_invoices():
    async with _client() as client:
        data = _data((await client.get("/compare")).text)
    assert len(data["changes"]) == 3


@pytest.mark.parametrize("path", ["/?image=nope.png", "/compare?left=nope.png", "/gallery-image/nope.png"])
async def test_unknown_images_are_404_with_a_reason(path):
    async with _client() as client:
        response = await client.get(path)
    assert response.status_code == 404
    assert "Unknown gallery image: nope.png" in response.text


async def test_image_names_are_escaped():
    async with _client() as client:
        response = await client.get("/", params={"image": "<script>alert(1)</script>"})
    assert "<script>alert" not in response.text


# -- Live mode ----------------------------------------------------------------------------------------


async def test_live_pages_never_call_oci_on_load(analysed):
    async with _client(demo=False) as client:
        for path in ("/", "/?image=street_dogs.jpg", "/compare"):
            response = await client.get(path)
            assert response.status_code == 200
            assert 'id="data"' not in response.text
    assert analysed == []


@pytest.mark.parametrize(
    "name", ["/etc/hostname", "oci://bucket/secret.png", "../../etc/hostname", "nope.png", "street_dogs"]
)
async def test_live_api_refuses_anything_but_gallery_images(analysed, name):
    async with _client(demo=False) as client:
        response = await client.post("/api/analyze", json={"image": name, "features": ["classification"]})
    assert response.status_code == 404
    assert analysed == []


async def test_live_api_analyses_the_bundled_file(analysed):
    async with _client(demo=False) as client:
        response = await client.post(
            "/api/analyze", json={"image": "street_dogs.jpg", "features": "ocr,faces"}
        )
    assert response.status_code == 200
    assert analysed == [(str(get_gallery_path() / "images" / "street_dogs.jpg"), ["text", "faces"])]


async def test_live_upload_hides_the_temporary_path(analysed):
    async with _client(demo=False) as client:
        response = await client.post(
            "/api/analyze-upload", files={"file": ("../../me.png", b"x", "image/png")}
        )
    body = response.json()
    assert response.status_code == 200
    assert body["image_path"] == body["view"]["name"] == "me.png"


@pytest.mark.parametrize("name", ["..", "a" * 300 + ".png"])
async def test_awkward_upload_names_are_analysed(analysed, name):
    async with _client(demo=False) as client:
        response = await client.post("/api/analyze-upload", files={"file": (name, b"x", "image/png")})
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 200),  # A script, not a browser.
        ({"Sec-Fetch-Site": "same-origin", "Origin": "http://localhost:8000"}, 200),
        ({"Origin": "http://localhost:8000"}, 200),
        ({"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example"}, 403),
        ({"Sec-Fetch-Site": "same-site", "Origin": "http://localhost:3000"}, 403),
        ({"Origin": "https://evil.example"}, 403),
        ({"Origin": "null"}, 403),
    ],
)
async def test_other_sites_cannot_spend_the_users_money(analysed, headers, status):
    async with _client(demo=False) as client:
        response = await client.post(
            "/api/analyze-upload", files={"file": ("a.png", b"x", "image/png")}, headers=headers
        )
    assert response.status_code == status
    assert len(analysed) == (status == 200)


@pytest.mark.parametrize(
    ("url", "status"),
    [
        ("http://127.0.0.1:8000", 200),
        ("http://192.168.1.20:8000", 200),
        ("http://[::1]:8000", 200),
        ("http://studio.example.com", 200),
        ("http://evil.example:8000", 400),
    ],
)
async def test_only_known_host_names_are_served(url, status):
    async with _client(base_url=url, allowed_hosts=["studio.example.com"]) as client:
        assert (await client.get("/api/gallery")).status_code == status


# -- API ----------------------------------------------------------------------------------------------


async def test_analyze_returns_the_report_and_the_view():
    async with _client() as client:
        body = (
            await client.post("/api/analyze", json={"image": "street_dogs.jpg", "features": ["detection"]})
        ).json()
    assert body["available_features"] == ["detection"]
    assert body["insights"][0].startswith("11 objects")
    assert body["view"]["marks"][0]["label"] == "Dog"


@pytest.mark.parametrize(
    ("features", "message"), [([], "Select at least one feature"), (["colour"], "Unknown feature: colour")]
)
async def test_bad_features_are_400(features, message):
    async with _client() as client:
        response = await client.post("/api/analyze", json={"image": "street_dogs.jpg", "features": features})
    assert response.status_code == 400
    assert message in response.json()["detail"]


async def test_oci_failures_are_502(monkeypatch):
    def refuse(*_, **__):
        raise VisionError("OCI Vision returned 429")

    monkeypatch.setattr("oci_vision.core.client.VisionClient.analyze", refuse)
    async with _client() as client:
        response = await client.post("/api/analyze", json={"image": "street_dogs.jpg"})
    assert (response.status_code, response.json()["detail"]) == (502, "OCI Vision returned 429")


async def test_search_is_empty_without_oracle(monkeypatch):
    monkeypatch.delenv("OCI_VISION_ENABLE_ORACLE", raising=False)
    async with _client() as client:
        assert (await client.get("/api/search", params={"query": "invoice"})).json() == {"results": []}


@pytest.mark.parametrize(
    ("file", "status", "message"),
    [
        (("random.png", b"x", "image/png"), 400, "no recorded response"),
        (("notes.txt", b"hello", "text/plain"), 400, "JPEG and PNG"),
        (("empty.png", b"", "image/png"), 400, "empty"),
        (("big.png", b"0" * (8 * 1024 * 1024 + 1), "image/png"), 413, "8 MB"),
    ],
)
async def test_uploads_that_cannot_be_analysed_say_why(file, status, message):
    async with _client() as client:
        response = await client.post("/api/analyze-upload", files={"file": file})
    assert response.status_code == status
    assert message in response.json()["detail"]


async def test_oversized_bodies_are_refused_before_the_handler():
    async with _client() as client:
        response = await client.post(
            "/api/analyze-upload", files={"file": ("a.png", b"0" * (25 * 1024 * 1024), "image/png")}
        )
        assert response.status_code == 413

        async def stream():  # Chunked, so there is no Content-Length to check first.
            for _ in range(3):
                yield b"x" * (30 * 1024)

        response = await client.post(
            "/api/analyze", content=stream(), headers={"content-type": "application/json"}
        )
        assert response.status_code == 413
