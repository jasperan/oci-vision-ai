"""Render evaluation metrics as a small standalone HTML page."""

from __future__ import annotations

import html
from typing import Any


def _show(value: Any) -> str:
    if value is None:
        return "n/a"
    return html.escape(f"{value:.3f}" if isinstance(value, float) else str(value))


def _table(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "<p>None</p>"
    head = "".join(f"<th>{html.escape(key.replace('_', ' '))}</th>" for key in rows[0])
    body = "".join(
        "<tr>" + "".join(f"<td>{_show(value)}</td>" for value in row.values()) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_eval_report(kind: str, metrics: dict[str, Any]) -> str:
    """Scalars first, then one table per nested metric (per class, confusions)."""
    parts = [_table([{k: v for k, v in metrics.items() if not isinstance(v, (dict, list))}])]
    for key, value in metrics.items():
        if isinstance(value, dict):
            value = [{"class": name, **row} for name, row in value.items()]
        if isinstance(value, list):
            parts.append(f"<h2>{html.escape(key.replace('_', ' ').capitalize())}</h2>{_table(value)}")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(kind.capitalize())} evaluation</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ font: 15px/1.5 system-ui, sans-serif; max-width: 960px; margin: 40px auto; padding: 0 20px; font-variant-numeric: tabular-nums; }}
h1 {{ font-size: 24px; }} h2 {{ font-size: 16px; margin-top: 32px; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ text-align: left; padding: 7px 12px 7px 0; border-bottom: 1px solid color-mix(in srgb, currentColor 20%, transparent); }}
th {{ font-weight: 500; opacity: 0.7; }}
</style>
</head>
<body>
<h1>{html.escape(kind.capitalize())} evaluation</h1>
{"".join(parts)}
</body>
</html>
"""
