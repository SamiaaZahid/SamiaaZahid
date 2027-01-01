#!/usr/bin/env python3
"""Check live demo URLs in data/demos.json and open/update an issue on failure."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API_BASE = "https://api.github.com"
ISSUE_TITLE = "Demo Health Check: Failing URLs"
LABEL = "demo-health"


def check_url(url: str) -> tuple[int | None, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "demo-health-check"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, "OK" if resp.status == 200 else f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        return exc.code, f"HTTP {exc.code}"
    except Exception as exc:
        return None, str(exc)


def gh_request(method: str, url: str, token: str, payload: dict | None = None, allow_404: bool = False):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Authorization": f"Bearer {token}",
        "User-Agent": "demo-health-check",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        if allow_404 and exc.code == 404:
            return 404, None
        raise RuntimeError(f"GitHub API {exc.code} for {url}") from exc


def main() -> int:
    demos_path = Path(os.environ.get("DEMOS_JSON", "data/demos.json"))
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    token = os.environ.get("GITHUB_TOKEN", "").strip()

    if not demos_path.exists():
        print(f"No {demos_path} found. Skipping.")
        return 0

    demos = json.loads(demos_path.read_text(encoding="utf-8"))
    failures: list[tuple[str, str, str]] = []
    for entry in demos:
        name = str(entry.get("name") or entry.get("url") or "Demo")
        url = str(entry.get("url") or "").strip()
        if not url:
            continue
        status, reason = check_url(url)
        print(f"{name}: {url} -> {reason}")
        if status != 200:
            failures.append((name, url, reason))

    if not failures:
        print("All demo URLs returned HTTP 200.")
        return 0

    if not token or not repo:
        print(f"{len(failures)} failing demo URL(s); missing GITHUB_TOKEN/GITHUB_REPOSITORY to open issue.")
        return 1

    st, _ = gh_request("GET", f"{API_BASE}/repos/{repo}/labels/{urllib.parse.quote(LABEL)}", token, allow_404=True)
    if st == 404:
        gh_request(
            "POST",
            f"{API_BASE}/repos/{repo}/labels",
            token,
            payload={"name": LABEL, "color": "d73a4a", "description": "Automated live demo health alerts"},
        )

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rows = "\n".join(f"| {n} | {u} | {r} |" for n, u, r in failures)
    body = (
        f"Automated daily demo health check detected **{len(failures)}** non-200 endpoint(s) at `{now}`.\n\n"
        "| Demo | URL | Status |\n"
        "| --- | --- | --- |\n"
        f"{rows}\n"
    )

    _, open_issues = gh_request("GET", f"{API_BASE}/repos/{repo}/issues?state=open&per_page=100", token)
    existing = next(
        (i for i in (open_issues or []) if "pull_request" not in i and i.get("title") == ISSUE_TITLE),
        None,
    )
    if existing:
        gh_request(
            "PATCH",
            f"{API_BASE}/repos/{repo}/issues/{existing['number']}",
            token,
            payload={"title": ISSUE_TITLE, "body": body},
        )
        print(f"Updated issue #{existing['number']}.")
    else:
        gh_request(
            "POST",
            f"{API_BASE}/repos/{repo}/issues",
            token,
            payload={"title": ISSUE_TITLE, "body": body, "labels": [LABEL]},
        )
        print(f"Created issue '{ISSUE_TITLE}'.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
