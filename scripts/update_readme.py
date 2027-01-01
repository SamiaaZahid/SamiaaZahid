#!/usr/bin/env python3
"""Auto-update the Latest Projects table in SamiaaZahid/SamiaaZahid README.md.

Uses Python standard library only.
- Preserves existing README banner, design, and About Me completely untouched.
- Adds `## Latest Projects` with marker comments ONLY if missing.
- Fetches public, non-fork, non-archived owner repos sorted by `updated`
  (excluding the profile repo itself) and renders the top 10.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

START_MARKER = "<!-- PROJECTS:START -->"
END_MARKER = "<!-- PROJECTS:END -->"
SECTION_HEADING = "## Latest Projects"
API_BASE = "https://api.github.com"
TOP_N = 10


def github_get_json(url: str, token: str | None) -> tuple[object, str | None]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "profile-readme-updater",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            link = resp.headers.get("Link")
            return json.loads(resp.read().decode("utf-8")), link
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"GitHub API error {exc.code} for {url}: {body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"Network error for {url}: {exc}") from exc


def next_page_url(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        match = re.search(r'<([^>]+)>\s*;\s*rel="next"', part)
        if match:
            return match.group(1)
    return None


def fetch_owner_repos(owner: str, token: str | None) -> list[dict]:
    query = urllib.parse.urlencode(
        {
            "type": "owner",
            "sort": "updated",
            "direction": "desc",
            "per_page": 100,
        }
    )
    url: str | None = f"{API_BASE}/users/{urllib.parse.quote(owner)}/repos?{query}"
    repos: list[dict] = []

    while url:
        data, link = github_get_json(url, token)
        if not isinstance(data, list):
            raise SystemExit(f"Unexpected API response for {url}: expected list")
        repos.extend(data)
        url = next_page_url(link)

    filtered = [
        repo
        for repo in repos
        if not repo.get("private", False)
        and not repo.get("fork", False)
        and not repo.get("archived", False)
        and repo.get("name", "").lower() != owner.lower()
    ]
    filtered.sort(key=lambda r: r.get("updated_at") or "", reverse=True)
    return filtered[:TOP_N]


FALLBACK_DESCRIPTIONS = {
    "ai-career-guidance": "AI-powered career guidance web app (Wayfinder)",
    "us-mortality-dashboard": "Interactive CDC mortality analytics dashboard built with Streamlit and Plotly",
    "voice-assistant": "Browser-based AI voice assistant built with Web Speech API and Gemini",
    "word-guessing-game": "Python word-guessing CLI game",
    "aws-portfolio": "Personal portfolio deployment on AWS EC2 with Apache2",
    "introduction-to-artificial-intelligence": "Course notebooks and AI fundamentals experiments",
    "careermate-ai": "Flutter mobile app for AI-assisted career guidance",
    "ride-hailing-system": "C++ ride-hailing system implementation",
    "team-stark": "Hackathon project — Top 6 Finalist",
}


def escape_cell(value: str) -> str:
    collapsed = " ".join(value.split())
    return collapsed.replace("|", "\\|")


def render_table(repos: list[dict]) -> str:
    lines = [
        "| Project | Description | Language | Stars |",
        "| --- | --- | --- | --- |",
    ]
    for repo in repos:
        name = repo.get("name") or "—"
        html_url = repo.get("html_url") or ""
        project = f"[{escape_cell(name)}]({html_url})" if html_url else escape_cell(name)
        raw_desc = (repo.get("description") or "").strip()
        if not raw_desc:
            raw_desc = FALLBACK_DESCRIPTIONS.get(name.lower(), "")
        description = escape_cell(raw_desc) or "—"
        language = escape_cell(repo.get("language") or "") or "—"
        stars = str(repo.get("stargazers_count", 0))
        lines.append(f"| {project} | {description} | {language} | {stars} |")

    if len(lines) == 2:
        lines.append("| — | No public repositories found yet. | — | 0 |")

    return "\n".join(lines)


def detect_newline(content: str) -> str:
    return "\r\n" if "\r\n" in content else "\n"


def update_readme_content(content: str, table: str) -> str:
    nl = detect_newline(content)
    table_nl = table.replace("\n", nl)

    has_start = START_MARKER in content
    has_end = END_MARKER in content

    if has_start != has_end:
        raise SystemExit(
            f"Malformed markers in README.md: found {START_MARKER}={has_start}, "
            f"{END_MARKER}={has_end}. Fix markers before running."
        )

    if has_start and has_end:
        start_idx = content.index(START_MARKER)
        end_idx = content.index(END_MARKER)
        if end_idx < start_idx:
            raise SystemExit(
                f"Malformed markers in README.md: {END_MARKER} appears before {START_MARKER}."
            )
        before = content[: start_idx + len(START_MARKER)]
        after = content[end_idx:]
        return f"{before}{nl}{table_nl}{nl}{after}"

    # Markers are missing: preserve existing content completely untouched and append section.
    if content.endswith(nl + nl):
        separator = ""
    elif content.endswith(nl):
        separator = nl
    elif content == "":
        separator = ""
    else:
        separator = nl + nl

    block = f"{SECTION_HEADING}{nl}{nl}{START_MARKER}{nl}{table_nl}{nl}{END_MARKER}{nl}"
    return f"{content}{separator}{block}"


def main() -> int:
    owner = os.environ.get("GITHUB_OWNER", "SamiaaZahid").strip() or "SamiaaZahid"
    token = os.environ.get("GITHUB_TOKEN") or None
    readme_path = Path(os.environ.get("README_PATH", "README.md"))

    if not readme_path.exists():
        raise SystemExit(f"README file not found: {readme_path}")

    original = readme_path.read_bytes().decode("utf-8")
    repos = fetch_owner_repos(owner, token)
    table = render_table(repos)
    updated = update_readme_content(original, table)

    if updated == original:
        print(f"No changes needed for {readme_path} ({len(repos)} repos checked).")
        return 0

    readme_path.write_bytes(updated.encode("utf-8"))
    print(f"Updated {readme_path} with top {len(repos)} repositories.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
