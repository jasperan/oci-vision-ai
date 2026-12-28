"""The web studio: a small FastAPI app around the shared inspector page."""

from __future__ import annotations

import ipaddress
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from oci_vision.core.client import VisionClient, VisionError
from oci_vision.core.exports import build_json_report_payload
from oci_vision.core.models import AnalysisReport, parse_features
from oci_vision.gallery import find_entry, get_gallery_path, load_manifest
from oci_vision.oracle import search_if_enabled, store_report_if_enabled
from oci_vision.viewer import STATIC_DIR, build_comparison, build_view, load_truth, render_page

# The larger of the two services' limits. The client checks the one that applies.
_MAX_UPLOAD_BYTES = 8 * 1024 * 1024
_UPLOAD_CHUNK_BYTES = 1024 * 1024
_MAX_JSON_BODY_BYTES = 64 * 1024
# Multipart framing (boundaries, headers, the ``features`` field) on top of the file cap.
_MULTIPART_OVERHEAD_BYTES = 1024 * 1024

_LINKS = {"inspect": "/", "compare": "/compare", "source": "https://github.com/jasperan/oci-vision-ai"}
_DEFAULT_IMAGE = "street_dogs.jpg"
_DEFAULT_COMPARISON = ("invoice_1001.jpg", "invoice_1001_revised.jpg")
_SECURITY_HEADERS = {
    # The page builds its own DOM from JSON, so no inline script is ever needed here.
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class AnalyzeRequest(BaseModel):
    """Request body for ``POST /api/analyze``."""

    image: str
    features: list[str] | str = "all"


class _BodyLimitMiddleware:
    """Reject request bodies over a per-path cap before the framework spools them.

    A ``Content-Length`` over the cap is refused outright; chunked or understated bodies are cut
    off as soon as the received bytes pass the cap. The handler never sees the over-limit body.
    """

    def __init__(self, app, limits: dict[str, int]) -> None:
        self.app = app
        self.limits = limits

    async def __call__(self, scope, receive, send):
        limit = self.limits.get(scope.get("path")) if scope["type"] == "http" else None
        if limit is None or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await self._reject(send)
            return

        received = 0
        exceeded = False

        async def limited_receive():
            nonlocal received, exceeded
            if exceeded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message):
            if not exceeded:
                await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except Exception:
            if not exceeded:
                raise
        if exceeded:
            await self._reject(send)

    @staticmethod
    async def _reject(send) -> None:
        body = b'{"detail":"Request body too large."}'
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def _host_allowed(host: str, allowed: set[str]) -> bool:
    """Accept IP addresses, localhost and the names in *allowed*.

    DNS rebinding points an attacker's own name at this machine, so only unknown names are a risk.
    """
    try:
        name = urlsplit(f"//{host}").hostname or ""
    except ValueError:
        return False
    if name in allowed:
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def _same_origin(request: Request) -> bool:
    """Tell our own page, or a script, from another site's page posting here."""
    # Browsers leave Sec-Fetch-Site out over plain HTTP to another machine; Origin covers that.
    if site := request.headers.get("sec-fetch-site"):
        return site in {"same-origin", "none"}
    origin = request.headers.get("origin")
    return origin is None or origin.partition("://")[2] == request.headers.get("host")


def _gallery_target(name: str) -> str:
    """Map a request-supplied name to a bundled image path.

    Live mode forwards the string to the OCI request builder, which reads any local path or
    ``oci://`` object. The HTTP surface only offers gallery images (uploads have their own route),
    so everything else is refused.
    """
    entry = find_entry(name)
    if entry is None or entry["filename"] != name:
        raise HTTPException(status_code=404, detail=f"Unknown gallery image: {name}")
    return str(get_gallery_path() / "images" / entry["filename"])


async def _read_capped(
    upload: UploadFile,
    limit: int,
    chunk_size: int = _UPLOAD_CHUNK_BYTES,
) -> tuple[bytes, bool]:
    """Read an upload without buffering more than ``limit`` + one chunk.

    Returns the bytes read and whether the limit was exceeded. Reading stops one chunk past the
    cap, so an oversized upload never sits in memory whole.
    """
    chunks: list[bytes] = []
    total = 0
    while total <= limit:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks), total > limit


def _error_response(exc: Exception) -> JSONResponse:
    if isinstance(exc, VisionError):
        return JSONResponse({"detail": str(exc)}, status_code=502)
    if isinstance(exc, (ValueError, FileNotFoundError)):
        return JSONResponse({"detail": str(exc)}, status_code=400)
    raise exc


def _api_payload(report: AnalysisReport, view: dict[str, Any]) -> dict[str, Any]:
    payload = build_json_report_payload(report)
    # The page needs geometry already flattened; it holds the report itself under "view.report".
    payload["view"] = view
    if run_id := store_report_if_enabled(report):
        payload["stored_run_id"] = run_id
    return payload


def create_app(demo: bool = False, allowed_hosts: Iterable[str] = ()) -> FastAPI:
    """Create the app. With ``demo=True`` it replays bundled responses and never calls OCI.

    ``allowed_hosts`` are names it may be opened under, besides localhost and IP addresses.
    """
    hosts = {"localhost", *(host.lower() for host in allowed_hosts)}
    app = FastAPI(title="OCI Vision", description="Inspect OCI Vision responses on the image they describe.")
    app.add_middleware(
        _BodyLimitMiddleware,
        limits={
            "/api/analyze": _MAX_JSON_BODY_BYTES,
            "/api/analyze-upload": _MAX_UPLOAD_BYTES + _MULTIPART_OVERHEAD_BYTES,
        },
    )
    client = VisionClient(demo=demo)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        if not _host_allowed(request.headers.get("host", ""), hosts):
            response = JSONResponse(
                {"detail": "Unknown host name. Start the studio with --allow-host NAME to use it."},
                status_code=400,
            )
        elif request.method == "POST" and not _same_origin(request):
            response = JSONResponse({"detail": "Requests from other sites are refused."}, status_code=403)
        else:
            response = await call_next(request)
        # The generated API docs load their own scripts from a CDN.
        if request.url.path not in {"/docs", "/redoc"}:
            response.headers.update(_SECURITY_HEADERS)
        return response

    def view_of(report: AnalysisReport, name: str) -> dict[str, Any]:
        truth = load_truth(name) if report.detection else None
        return build_view(report, src=f"/gallery-image/{name}", demo=demo, truth=truth)

    def nav(current: str | None = None) -> list[dict[str, Any]]:
        return [
            {
                "href": f"/?image={entry['filename']}",
                "thumb": f"/gallery-image/{entry['filename']}",
                "title": entry["title"],
                "filename": entry["filename"],
                "current": entry["filename"] == current,
                # In live mode a thumbnail is a paid call, so it goes through the feature choice.
                "live": not demo,
            }
            for entry in load_manifest()["images"]
        ]

    # Handlers that call OCI are plain functions: FastAPI runs them in a thread pool.

    @app.get("/", response_class=HTMLResponse)
    def inspect_page(image: str | None = None):
        """Show one image with its results. Live mode waits for a choice before calling OCI."""
        common = {"assets": "/static/", "links": _LINKS, "upload": not demo}
        if not demo:
            return HTMLResponse(render_page(**common, nav=nav()))
        name = image or _DEFAULT_IMAGE
        try:
            report = client.analyze(_gallery_target(name))
        except HTTPException as exc:
            return HTMLResponse(
                render_page(**common, nav=nav(), message=exc.detail), status_code=exc.status_code
            )
        return HTMLResponse(render_page(**common, nav=nav(name), view=view_of(report, name)))

    @app.get("/compare", response_class=HTMLResponse)
    def compare_page(left: str | None = None, right: str | None = None):
        """Show two images side by side with their differences marked."""
        left, right = left or _DEFAULT_COMPARISON[0], right or _DEFAULT_COMPARISON[1]
        options = load_manifest()["images"]
        pickers = [
            {"name": "left", "label": "Left", "value": left, "options": options},
            {"name": "right", "label": "Right", "value": right, "options": options},
        ]
        common = {"assets": "/static/", "links": _LINKS, "pickers": pickers}
        if not demo:
            return HTMLResponse(
                render_page(
                    **common,
                    message="Comparing here uses the bundled responses. Restart with --demo, or run: "
                    "oci-vision compare left.jpg right.jpg",
                )
            )
        try:
            views = [view_of(client.analyze(_gallery_target(name)), name) for name in (left, right)]
        except HTTPException as exc:
            return HTMLResponse(render_page(**common, message=exc.detail), status_code=exc.status_code)
        return HTMLResponse(render_page(**common, comparison=build_comparison(*views)))

    @app.get("/gallery-image/{image_name}")
    def gallery_image(image_name: str):
        """Serve a bundled image."""
        return FileResponse(_gallery_target(image_name), headers={"Cache-Control": "max-age=3600"})

    @app.get("/api/gallery")
    def gallery_api():
        """List the bundled images."""
        return {"images": load_manifest()["images"]}

    @app.get("/api/search")
    def search_api(query: str, limit: int = 5):
        """Search stored runs. Returns nothing unless Oracle storage is enabled."""
        return {"results": search_if_enabled(query, limit=limit)}

    @app.post("/api/analyze")
    def analyze_api(body: AnalyzeRequest):
        """Analyse a bundled image: ``{"image": "street_dogs.jpg", "features": ["detection"]}``."""
        target = _gallery_target(body.image)
        try:
            report = client.analyze(target, features=parse_features(body.features))
        except Exception as exc:
            return _error_response(exc)
        return JSONResponse(_api_payload(report, view_of(report, body.image)))

    @app.post("/api/analyze-upload")
    async def analyze_upload(file: Annotated[UploadFile, File()], features: Annotated[str, Form()] = "all"):
        """Analyse an uploaded image (multipart form; ``features`` is comma-separated)."""
        contents, oversize = await _read_capped(file, _MAX_UPLOAD_BYTES)
        if not contents:
            return JSONResponse({"detail": "The uploaded file is empty."}, status_code=400)
        if file.content_type not in {"image/jpeg", "image/png"}:
            return JSONResponse(
                {"detail": "The studio takes JPEG and PNG. For a PDF, run: oci-vision document file.pdf"},
                status_code=400,
            )
        if oversize:
            return JSONResponse({"detail": "The upload is over the 8 MB limit."}, status_code=413)

        name = Path(file.filename or "").name or "upload"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "upload"  # The sent name may be too long, or not a file name at all.
            path.write_bytes(contents)
            try:
                report = await run_in_threadpool(client.analyze, str(path), parse_features(features))
            except Exception as exc:
                return _error_response(exc)
        # The temporary path means nothing to the caller, and says where the server keeps files.
        report.image_path = name
        payload = await run_in_threadpool(_api_payload, report, build_view(report, demo=demo))
        return JSONResponse(payload)

    return app
