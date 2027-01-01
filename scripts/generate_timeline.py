#!/usr/bin/env python3
"""Render data/projects.json into dual light/dark timeline SVGs matching GitSkins."""

from __future__ import annotations

import html
import json
import os
import sys
from pathlib import Path

THEMES = {
    "light": {
        "bg": "#ffffff",
        "card": "#f6f8fa",
        "border": "#d0d7de",
        "axis": "#afb8c1",
        "dot": "#1f2328",
        "title": "#1f2328",
        "muted": "#656d76",
    },
    "dark": {
        "bg": "#0d1117",
        "card": "#161b22",
        "border": "#30363d",
        "axis": "#30363d",
        "dot": "#e6edf3",
        "title": "#e6edf3",
        "muted": "#8b949e",
    },
}


def build_svg(projects: list[dict], theme_name: str) -> str:
    t = THEMES[theme_name]
    width = 860
    pad_top = 56
    pad_bottom = 32
    row_h = 74
    height = pad_top + max(len(projects), 1) * row_h + pad_bottom
    axis_x = 132

    rows: list[str] = []
    for idx, item in enumerate(projects):
        y = pad_top + idx * row_h
        cy = y + 26
        date = html.escape(str(item.get("date") or (item.get("updated_at") or "")[:7]))
        title = html.escape(str(item.get("title") or item.get("name") or "Untitled"))
        summary = html.escape(str(item.get("summary") or item.get("description") or item.get("language") or ""))
        if len(summary) > 78:
            summary = summary[:75].rstrip() + "..."

        rows.append(
            f'  <text x="{axis_x - 20}" y="{cy + 4}" text-anchor="end" fill="{t["muted"]}" '
            f'font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">{date}</text>\n'
            f'  <circle cx="{axis_x}" cy="{cy}" r="5" fill="{t["dot"]}" stroke="{t["bg"]}" stroke-width="2" />\n'
            f'  <rect x="{axis_x + 24}" y="{y + 4}" width="{width - axis_x - 56}" height="52" '
            f'rx="8" fill="{t["card"]}" stroke="{t["border"]}" stroke-width="1" />\n'
            f'  <text x="{axis_x + 40}" y="{y + 25}" fill="{t["title"]}" font-size="14" font-weight="600" '
            f'font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif">{title}</text>\n'
            f'  <text x="{axis_x + 40}" y="{y + 44}" fill="{t["muted"]}" font-size="12" '
            f'font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif">{summary}</text>'
        )

    line_end = pad_top + max(len(projects) - 1, 0) * row_h + 26
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Project timeline">\n'
        f'  <rect width="{width}" height="{height}" rx="12" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1" />\n'
        f'  <text x="32" y="34" fill="{t["title"]}" font-size="15" font-weight="600" '
        f'font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif">Project Timeline</text>\n'
        f'  <line x1="{axis_x}" y1="{pad_top + 26}" x2="{axis_x}" y2="{line_end}" stroke="{t["axis"]}" stroke-width="1.5" />\n'
        + "\n".join(rows)
        + "\n</svg>\n"
    )


def main() -> int:
    src = Path(os.environ.get("PROJECTS_JSON", "data/projects.json"))
    out_dir = Path(os.environ.get("TIMELINE_DIR", "assets"))
    if not src.exists():
        raise SystemExit(f"Missing input file: {src}")

    projects = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(projects, list):
        raise SystemExit(f"{src} must contain a JSON array.")

    out_dir.mkdir(parents=True, exist_ok=True)
    for theme_name in ("light", "dark"):
        out = out_dir / f"timeline-{theme_name}.svg"
        svg = build_svg(projects, theme_name)
        if not out.exists() or out.read_text(encoding="utf-8") != svg:
            out.write_text(svg, encoding="utf-8")
            print(f"Generated {out} ({len(projects)} entries).")
        else:
            print(f"{out} is already up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

