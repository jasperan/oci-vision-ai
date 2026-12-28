"""One client for OCI Vision and Document Understanding, live or replayed.

``VisionClient(demo=True)`` replays the bundled responses with no credentials and no network.
``VisionClient()`` calls OCI. Both go through the same parser and return the same models.
"""

from __future__ import annotations

import base64
import io
import os
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from oci_vision.core.demo import DemoClient
from oci_vision.core.models import (
    AnalysisReport,
    ClassificationResult,
    DetectionResult,
    DocumentResult,
    FaceDetectionResult,
    TextDetectionResult,
    parse_features,
)
from oci_vision.core.parsing import PARSERS, response_errors

# Oracle documents no maximum. The bundled recording holds 130 labels, so this many is accepted.
DEFAULT_MAX_RESULTS = 130
DOCUMENT_TYPES = (
    "INVOICE",
    "RECEIPT",
    "RESUME",
    "TAX_FORM",
    "DRIVER_LICENSE",
    "PASSPORT",
    "BANK_STATEMENT",
    "CHECK",
    "PAYSLIP",
    "HEALTH_INSURANCE_ID",
    "OTHERS",
)
_TITLES = {"vision": "OCI Vision", "document": "OCI Document Understanding"}
# From the "Limits" page of each service: megabytes per file, and formats.
_LIMITS = {"vision": (5, ("JPEG", "PNG")), "document": (8, ("JPEG", "PNG", "PDF", "TIFF"))}
_ORIENTATION = 0x0112


class VisionError(RuntimeError):
    """A live call that could not be made or was refused, with advice on what to change."""


def parse_document_type(name: str) -> str:
    """``bank-statement`` is ``BANK_STATEMENT``. Raises ``ValueError`` on a type OCI does not know."""
    key = name.strip().upper().replace("-", "_")
    if key not in DOCUMENT_TYPES:
        known = ", ".join(DOCUMENT_TYPES).lower().replace("_", "-")
        raise ValueError(f"Unknown document type: {name}. Choose from {known}.")
    return key


def _read_upload(path: Path, service: str) -> bytes:
    """Read a local file, refusing what the service would reject after the upload."""
    megabytes, formats = _LIMITS[service]
    data = path.read_bytes()
    if data.startswith(b"%PDF"):
        kind = "PDF"
    else:
        try:
            with Image.open(io.BytesIO(data)) as image:
                kind = image.format
                # Services, browsers and Pillow disagree about the EXIF orientation tag, so turn the
                # pixels upright here and wherever the file is drawn. Both then share one set of axes.
                if kind in {"JPEG", "PNG"} and image.getexif().get(_ORIENTATION, 1) != 1:
                    buffer = io.BytesIO()
                    ImageOps.exif_transpose(image).save(buffer, format=kind, quality=95)
                    data = buffer.getvalue()
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Cannot read {path.name} as an image: {exc}") from exc
    if kind not in formats:
        raise ValueError(f"{path.name} is {kind}. {_TITLES[service]} reads {', '.join(formats)}.")
    if len(data) > megabytes * 1024 * 1024:
        raise ValueError(
            f"{path.name} is {len(data) / 1024 / 1024:.1f} MB. {_TITLES[service]} takes up to {megabytes} MB."
        )
    return data


@contextmanager
def _readable_errors(title: str, policy: str) -> Iterator[None]:
    """Turn SDK exceptions into a ``VisionError`` that says what to change."""
    import oci

    try:
        yield
    except oci.exceptions.ServiceError as exc:
        advice = {
            401: " Check the API key and fingerprint in ~/.oci/config.",
            404: f" Check the compartment OCID, and that a policy allows your group to use {policy}.",
            429: " The tenancy is being throttled. Try again shortly.",
        }.get(exc.status, "")
        raise VisionError(f"{title} returned {exc.status} {exc.code}: {exc.message}.{advice}") from exc
    except oci.exceptions.BaseRequestException as exc:
        raise VisionError(f"Could not reach {title}: {exc}") from exc
    except oci.exceptions.ClientError as exc:
        raise VisionError(f"OCI credentials are not usable: {exc}. Check ~/.oci/config.") from exc


def load_oci_config(profile: str | None = None) -> dict[str, Any]:
    """Read ``~/.oci/config``, honouring ``OCI_CLI_CONFIG_FILE`` and ``OCI_CLI_PROFILE`` like the OCI CLI."""
    try:
        import oci
    except ImportError as exc:
        raise VisionError("Live mode needs the OCI SDK. Install it with: pip install -e '.[live]'") from exc

    path = os.getenv("OCI_CLI_CONFIG_FILE") or oci.config.DEFAULT_LOCATION
    name = profile or os.getenv("OCI_CLI_PROFILE") or oci.config.DEFAULT_PROFILE
    try:
        config = oci.config.from_file(path, name)
        oci.config.validate_config(config)
    except (
        oci.exceptions.ConfigFileNotFound,
        oci.exceptions.ProfileNotFound,
        oci.exceptions.InvalidConfig,
    ) as exc:
        raise VisionError(
            f"OCI credentials are not usable: {exc}. Run `oci setup config`, or add --demo."
        ) from exc
    return config


class VisionClient:
    """Analyse images with OCI Vision.

    Parameters
    ----------
    config:
        An OCI SDK config dict. Read from ``~/.oci/config`` on the first live call when omitted.
    demo:
        Replay bundled responses instead of calling OCI.
    compartment_id:
        Compartment to bill. Defaults to ``OCI_VISION_COMPARTMENT_ID``, then the tenancy root.
    profile:
        Profile in ``~/.oci/config``. Defaults to ``OCI_CLI_PROFILE``, then ``DEFAULT``.
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        demo: bool = False,
        compartment_id: str | None = None,
        profile: str | None = None,
    ) -> None:
        self._demo_client = DemoClient() if demo else None
        self._config = config
        self._profile = profile
        self._compartment_id = compartment_id or os.getenv("OCI_VISION_COMPARTMENT_ID")
        self._clients: dict[str, Any] = {}

    @property
    def is_demo(self) -> bool:
        return self._demo_client is not None

    # -- Public API --------------------------------------------------------

    def analyze(
        self,
        image: str | Path,
        features: str | Iterable[str] = "all",
        *,
        model_id: str | None = None,
        max_results: int = DEFAULT_MAX_RESULTS,
        threshold: float = 0.0,
        document_type: str = "INVOICE",
    ) -> AnalysisReport:
        """Run any set of features and return one report.

        ``image`` is a local path, ``oci://bucket/object`` or ``oci://bucket@namespace/object``.
        ``model_id`` selects a custom model, for classification or for detection but not both.
        ``max_results`` caps labels and objects; ``report.notices`` says when it cut objects short.
        ``threshold`` drops detections below that confidence. ``document_type`` tells Document
        Understanding which keys to look for, and is one of ``DOCUMENT_TYPES``.
        """
        image = str(image)
        start = time.monotonic()
        raw = self.raw(
            image, features, model_id=model_id, max_results=max_results, document_type=document_type
        )
        results = {name: PARSERS[name](payload) for name, payload in raw.items()}
        notices = []
        # Labels are ranked, so a cap only trims the weakest. Missing objects make a count wrong.
        if "detection" in results and len(results["detection"].objects) >= max_results:
            notices.append(
                f"Stopped at {max_results} objects, the limit for this run. There may be more; raise max_results."
            )
        if "classification" in results:
            results["classification"].labels = results["classification"].labels[:max_results]
        if "detection" in results:
            results["detection"].objects = results["detection"].above_threshold(threshold)[:max_results]
        # Image features share one response, so the same error would otherwise repeat per feature.
        errors = list(dict.fromkeys(error for payload in raw.values() for error in response_errors(payload)))
        return AnalysisReport(
            image_path=image,
            errors=errors,
            notices=notices,
            elapsed_seconds=round(time.monotonic() - start, 3),
            **results,
        )

    def classify(
        self, image: str, *, max_results: int = DEFAULT_MAX_RESULTS, model_id: str | None = None
    ) -> ClassificationResult | None:
        return self.analyze(
            image, ["classification"], max_results=max_results, model_id=model_id
        ).classification

    def detect_objects(
        self,
        image: str,
        *,
        max_results: int = DEFAULT_MAX_RESULTS,
        threshold: float = 0.0,
        model_id: str | None = None,
    ) -> DetectionResult | None:
        return self.analyze(
            image, ["detection"], max_results=max_results, threshold=threshold, model_id=model_id
        ).detection

    def detect_text(self, image: str) -> TextDetectionResult | None:
        return self.analyze(image, ["text"]).text

    def detect_faces(self, image: str) -> FaceDetectionResult | None:
        return self.analyze(image, ["faces"]).faces

    def analyze_document(self, image: str, *, document_type: str = "INVOICE") -> DocumentResult | None:
        return self.analyze(image, ["document"], document_type=document_type).document

    def raw(
        self,
        image: str,
        features: str | Iterable[str] = "all",
        *,
        model_id: str | None = None,
        max_results: int = DEFAULT_MAX_RESULTS,
        document_type: str = "INVOICE",
    ) -> dict[str, dict[str, Any]]:
        """Return ``{feature: OCI response}``. The four image features share one request."""
        wanted = parse_features(features)
        document_type = parse_document_type(document_type)
        if model_id and len({"classification", "detection"} & set(wanted)) != 1:
            raise ValueError("A custom model does one job. Choose either classification or detection for it.")
        if self._demo_client is not None:
            return self._demo_client.responses(image, wanted)

        services = [
            s for s, on in (("vision", wanted != ["document"]), ("document", "document" in wanted)) if on
        ]
        # Every file is read and checked before the first request, so nothing is billed for half a run.
        sources = {service: self._parse_source(image, service) for service in services}
        self._config = self._config or load_oci_config(self._profile)
        self._compartment_id = self._compartment_id or self._config.get("tenancy")
        responses: dict[str, dict[str, Any]] = {}
        if image_features := [name for name in wanted if name != "document"]:
            request = self._image_request(sources["vision"], image_features, model_id, max_results)
            payload = self._call("vision", request)
            responses.update(dict.fromkeys(image_features, payload))
        if "document" in wanted:
            request = self._document_request(sources["document"], document_type)
            responses["document"] = self._call("document", request)
        return responses

    # -- Live path ---------------------------------------------------------

    def _call(self, service: str, request: Any) -> dict[str, Any]:
        import oci

        with _readable_errors(_TITLES[service], f"ai-service-{service}-family"):
            if service not in self._clients:
                make = {
                    "vision": oci.ai_vision.AIServiceVisionClient,
                    "document": oci.ai_document.AIServiceDocumentClient,
                }[service]
                self._clients[service] = make(self._config, retry_strategy=oci.retry.DEFAULT_RETRY_STRATEGY)
            client = self._clients[service]
            response = (
                client.analyze_image(request) if service == "vision" else client.analyze_document(request)
            )
        return oci.util.to_dict(response.data)

    @staticmethod
    def _parse_source(image: str, service: str) -> dict[str, str]:
        if image.startswith("oci://"):
            location, _, object_name = image.removeprefix("oci://").partition("/")
            bucket, _, namespace = location.partition("@")
            if not bucket or not object_name:
                raise ValueError(f"Expected oci://bucket/object, got {image}")
            return {"bucket_name": bucket, "object_name": object_name, "namespace_name": namespace}
        path = Path(image).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Image file not found: {image}")
        return {"data": base64.b64encode(_read_upload(path, service)).decode()}

    def _details(self, source: dict[str, str], inline: type, stored: type) -> Any:
        if "data" in source:
            return inline(source="INLINE", data=source["data"])
        namespace = source["namespace_name"] or self._namespace()
        return stored(source="OBJECT_STORAGE", **{**source, "namespace_name": namespace})

    def _namespace(self) -> str:
        import oci

        with _readable_errors("OCI Object Storage", "Object Storage"):
            return oci.object_storage.ObjectStorageClient(self._config).get_namespace().data

    def _image_request(
        self, source: dict[str, str], features: list[str], model_id: str | None, max_results: int
    ) -> Any:
        import oci.ai_vision.models as vm

        build = {
            "classification": lambda: vm.ImageClassificationFeature(
                max_results=max_results, model_id=model_id
            ),
            "detection": lambda: vm.ImageObjectDetectionFeature(max_results=max_results, model_id=model_id),
            "text": lambda: vm.ImageTextDetectionFeature(),
            "faces": lambda: vm.FaceDetectionFeature(should_return_landmarks=True),
        }
        return vm.AnalyzeImageDetails(
            features=[build[name]() for name in features],
            image=self._details(source, vm.InlineImageDetails, vm.ObjectStorageImageDetails),
            compartment_id=self._compartment_id,
        )

    def _document_request(self, source: dict[str, str], document_type: str) -> Any:
        # Vision had its own AnalyzeDocument until January 2024. Document Understanding replaced it.
        import oci.ai_document.models as dm

        return dm.AnalyzeDocumentDetails(
            features=[
                dm.DocumentTextExtractionFeature(),
                dm.DocumentKeyValueExtractionFeature(),
                dm.DocumentTableExtractionFeature(),
            ],
            document=self._details(source, dm.InlineDocumentDetails, dm.ObjectStorageDocumentDetails),
            document_type=document_type,
            compartment_id=self._compartment_id,
        )
