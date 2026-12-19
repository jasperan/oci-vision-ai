"""Structural invariants of the repository.

Each test pins a rule that used to live only as a sentence in the agent instructions: the optional
SDKs stay optional, demo mode stays offline, response models stay in one module, the Oracle port in
the compose file matches the code, and the scripts CI runs only name commands and files that exist.
"""

from __future__ import annotations

import ast
import importlib
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import typer
from httpx import ASGITransport, AsyncClient
from typer.testing import CliRunner

from oci_vision.cli.app import app as cli_app
from oci_vision.core.client import VisionClient
from oci_vision.core.showcase import build_showcase_snapshot
from oci_vision.gallery import load_manifest
from oci_vision.oracle.config import OracleConfig
from oci_vision.web.app import create_app

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
PACKAGE = SRC / "oci_vision"

# SDKs that only an extra installs (live mode, Oracle storage, notebooks). The default install must
# import and run every other module without them.
OPTIONAL_SDKS = ("oci", "oracledb", "matplotlib", "pandas", "IPython", "jupyter")
# Modules that exist only to talk to an optional SDK, so they import it at the top on purpose.
SDK_MODULES = {"oci_vision.oracle.connection", "oci_vision.oracle.store"}


def _pyproject() -> dict:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(SRC).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _package_modules() -> list[tuple[str, Path]]:
    return [(_module_name(path), path) for path in sorted(PACKAGE.rglob("*.py"))]


def _top_level_imports(path: Path) -> set[str]:
    """Root names imported unconditionally when the module is executed."""
    names: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


# ---------------------------------------------------------------------------
# Optional SDKs
# ---------------------------------------------------------------------------


def test_default_install_imports_every_module_without_the_optional_sdks():
    modules = sorted(name for name, _ in _package_modules() if name not in SDK_MODULES)
    program = (
        "import importlib, sys\n"
        f"for sdk in {OPTIONAL_SDKS!r}:\n"
        "    sys.modules[sdk] = None  # `import <sdk>` now raises ImportError\n"
        f"for module in {modules!r}:\n"
        "    importlib.import_module(module)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", program],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(SRC)},
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_only_the_sdk_modules_import_an_optional_sdk_at_the_top():
    importing = {
        name
        for name, path in _package_modules()
        if _top_level_imports(path) & set(OPTIONAL_SDKS)
    }
    assert importing == SDK_MODULES


# ---------------------------------------------------------------------------
# Demo mode is offline
# ---------------------------------------------------------------------------


@pytest.fixture
def no_network_and_no_oci(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("demo mode tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setitem(sys.modules, "oci", None)


def test_demo_clients_and_cli_work_offline_without_the_oci_sdk(no_network_and_no_oci):
    client = VisionClient(demo=True)
    images = [entry["filename"] for entry in load_manifest()["images"]]
    assert images

    for image in images:
        assert client.analyze(image).available_features
    snapshot, _reports = build_showcase_snapshot(client)
    assert snapshot["asset_count"] == len(images)

    runner = CliRunner()
    for args in (
        ["analyze", images[0], "--demo", "--output-format", "json"],
        ["showcase", "--demo", "--output-format", "json"],
    ):
        result = runner.invoke(cli_app, args)
        assert result.exit_code == 0, result.output


@pytest.mark.asyncio
async def test_demo_dashboard_works_offline_without_the_oci_sdk(no_network_and_no_oci):
    images = [entry["filename"] for entry in load_manifest()["images"]]
    transport = ASGITransport(app=create_app(demo=True))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for path in ["/", "/gallery", "/showcase", "/api/gallery", *(f"/report/{name}" for name in images)]:
            assert (await client.get(path)).status_code == 200, path
        for name in images:
            response = await client.post("/api/analyze", json={"image": name, "features": "all"})
            assert response.status_code == 200, name


# ---------------------------------------------------------------------------
# Models, entry points, Oracle port, notebooks
# ---------------------------------------------------------------------------


def test_pydantic_models_outside_core_models_are_request_bodies():
    models_path = PACKAGE / "core" / "models.py"
    model_names = {
        node.name for node in ast.parse(models_path.read_text(encoding="utf-8")).body if isinstance(node, ast.ClassDef)
    }
    offenders = []
    for name, path in _package_modules():
        if path == models_path:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ClassDef):
                continue
            bases = {ast.unparse(base).split(".")[-1] for base in node.bases}
            if bases & ({"BaseModel"} | model_names) and not node.name.endswith("Request"):
                offenders.append(f"{name}.{node.name}")
    assert offenders == [], "response models belong in oci_vision/core/models.py"


def test_console_script_is_the_typer_app():
    scripts = _pyproject()["project"]["scripts"]
    module_name, _, attribute = scripts["oci-vision"].partition(":")

    # Not `is cli_app`: other tests pop and re-import oci_vision.cli.app, which rebinds `app`.
    target = getattr(importlib.import_module(module_name), attribute)
    assert isinstance(target, typer.Typer)
    assert set(typer.main.get_command(target).commands) == set(typer.main.get_command(cli_app).commands)


def test_oracle_port_default_matches_the_compose_file(monkeypatch):
    compose = (ROOT / "docker-compose.oracle.yml").read_text(encoding="utf-8")
    mapping = re.search(
        r'"(?P<host>[\d.]+):\$\{(?P<variable>\w+):-(?P<port>\d+)\}:(?P<container>\d+)"', compose
    )
    assert mapping, "docker-compose.oracle.yml no longer publishes the database as host:${VAR:-port}:container"

    assert mapping["host"] == "127.0.0.1"
    assert mapping["container"] == "1521"
    monkeypatch.delenv(mapping["variable"], raising=False)
    assert int(mapping["port"]) == OracleConfig().port == OracleConfig.from_env().port
    monkeypatch.setenv(mapping["variable"], "4242")
    assert OracleConfig.from_env().port == 4242


def test_notebooks_only_import_names_the_package_defines():
    notebooks = sorted((ROOT / "notebooks").glob("*.ipynb"))
    assert notebooks
    missing = []
    for notebook in notebooks:
        cells = json.loads(notebook.read_text(encoding="utf-8"))["cells"]
        for cell in cells:
            if cell["cell_type"] != "code":
                continue
            lines = "".join(cell["source"]).splitlines()
            source = "\n".join(line for line in lines if not line.lstrip().startswith(("%", "!")))
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.Import):
                    targets = [(alias.name, None) for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    targets = [(node.module, alias.name) for alias in node.names]
                else:
                    continue
                for module_name, attribute in targets:
                    if module_name.split(".")[0] != "oci_vision":
                        continue
                    try:
                        module = importlib.import_module(module_name)
                    except ImportError:
                        missing.append(f"{notebook.name}: {module_name}")
                        continue
                    if attribute and not hasattr(module, attribute):
                        missing.append(f"{notebook.name}: {module_name}.{attribute}")
    assert missing == []


# ---------------------------------------------------------------------------
# What the CI scripts rely on
# ---------------------------------------------------------------------------

CI_SCRIPTS = [ROOT / "scripts" / "ci_smoke_test.sh", ROOT / "scripts" / "readme_walkthrough.sh"]


@pytest.mark.parametrize("script", CI_SCRIPTS, ids=lambda path: path.name)
def test_ci_scripts_only_run_cli_commands_that_exist(script):
    registered = set(typer.main.get_command(cli_app).commands)
    invoked = set(re.findall(r'oci-vision"?\s+([a-z][a-z-]*)', script.read_text(encoding="utf-8")))

    assert invoked, f"{script.name} no longer invokes the CLI"
    assert invoked <= registered, sorted(invoked - registered)


@pytest.mark.parametrize("script", CI_SCRIPTS, ids=lambda path: path.name)
def test_ci_scripts_only_expect_files_the_showcase_bundle_writes(script, tmp_path):
    result = CliRunner().invoke(
        cli_app, ["showcase", "--demo", "--output-dir", str(tmp_path), "--output-format", "html"]
    )
    assert result.exit_code == 0, result.output

    expected = re.findall(r'''['"]showcase['"]\)?\s*/\s*['"]([\w.-]+)['"]''', script.read_text(encoding="utf-8"))

    assert {"index.html", "showcase_summary.json"} <= set(expected), expected
    assert [name for name in expected if not (tmp_path / name).exists()] == []
