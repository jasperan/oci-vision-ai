"""Find which documents mention a term, and where."""

from __future__ import annotations

from typing import Any

from oci_vision.core.client import VisionClient


def archive_search_workflow(
    client: VisionClient, images: list[str], query: str, *, document_type: str = "INVOICE"
) -> dict[str, Any]:
    needle = query.casefold()
    matches = []
    for image in images:
        document = client.analyze_document(image, document_type=document_type)
        if document is None:
            continue
        hits = [
            f"{field.title}: {field.value}" for field in document.fields if needle in field.value.casefold()
        ]
        seen = {field.value for field in document.fields}
        hits += [
            line for line in document.full_text.splitlines() if needle in line.casefold() and line not in seen
        ]
        if hits:
            matches.append(
                {
                    "image": image,
                    "page_count": document.page_count,
                    "field_count": len(document.fields),
                    "hits": hits,
                }
            )
    return {"query": query, "match_count": len(matches), "matches": matches}
