from __future__ import annotations

import json
import re

import pytest

from oci_vision import VisionClient
from oci_vision.core.showcase import build_showcase_snapshot, write_showcase_bundle
from oci_vision.gallery import load_manifest


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("site")
    snapshot, reports = build_showcase_snapshot(VisionClient(demo=True))
    assert write_showcase_bundle(snapshot, reports, root) == root / "index.html"
    return root


def test_snapshot_scores_the_image_that_has_labels():
    snapshot, _ = build_showcase_snapshot(VisionClient(demo=True))
    scores = {item["id"]: item["evaluation"] for item in snapshot["gallery"]}

    assert scores["street_dogs"]["false_negatives"] == 9
    assert [name for name, score in scores.items() if score] == ["street_dogs"]
    assert snapshot["workflows"]["receipt"]["reconciled"] is False


def test_every_link_and_asset_in_the_site_exists(site):
    pages = sorted(site.glob("*.html"))
    assert len(pages) == len(load_manifest()["images"]) + 1  # One per image, plus the comparison.
    for page in pages:
        html = page.read_text(encoding="utf-8")
        for target in re.findall(r'(?:src|href)="([^"]+)"', html):
            if not target.startswith(("data:", "https:")):
                assert (site / target).is_file(), f"{page.name} links to {target}"
        data = json.loads(re.search(r'id="data">(.*?)</script>', html, re.S)[1])
        for view in (data["left"], data["right"]) if "left" in data else (data,):
            assert (site / view["src"]).is_file()
    css = (site / "assets" / "viewer.css").read_text(encoding="utf-8")
    assert all((site / "assets" / font).is_file() for font in re.findall(r'url\("([^"]+)"\)', css))


def test_summary_is_the_snapshot(site):
    assert json.loads((site / "summary.json").read_text(encoding="utf-8"))["asset_count"] == 5
