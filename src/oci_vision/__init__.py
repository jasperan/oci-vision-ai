"""Inspect what OCI Vision saw, how sure it was, and where it was wrong."""

from importlib.metadata import PackageNotFoundError, version

from oci_vision.core.client import VisionClient, VisionError
from oci_vision.core.models import AnalysisReport

try:
    __version__ = version("oci-vision-ai")
except PackageNotFoundError:  # Running from a source tree that was never installed.
    __version__ = "0+unknown"

__all__ = ["AnalysisReport", "VisionClient", "VisionError", "__version__"]
