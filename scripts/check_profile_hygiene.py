#!/usr/bin/env python3
"""Scan public, non-fork, non-archived owner repos for missing metadata.

Checks each repo (excluding the profile repo itself) for missing:
- description
- topics
- license
- README

Creates or updates ONE open issue titled:
  "Profile Hygiene Report: Repos Missing Metadata"
with label `hygiene`.

Uses Python standard library only.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API_BASE = "https://api.github.com"
ISSUE_TITLE = "Profile Hygiene Report: Repos Missing Metadata"
ISSUE_LABEL = "hygiene"
ISSUE_LABEL_COLOR = "fbca04"
ISSUE_LABEL_DESCRIPTION = "Repository metadata and profile hygiene tracking"
CHECK_MARKER_START = "<!-- HYGIENE_REPORT:START -->"
CHECK_MARKER_END = "<!-- HYGIENE_REPORT:END -->"


def github_request(
    method: str,
    url: str,
    token: str | None,
    payload: dict | None = None,
    allow_404: bool = False,
) -> tuple[int, object | None, str | None]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "profile-hygiene-checker",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    data_bytes = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            parsed = json.loads(raw) if raw else None
            return resp.status, parsed, resp.headers.get("Link")
    except urllib.error.HTTPError as exc:
        if allow_404 and exc.code == 404:
            return 404, None, None
        body = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"GitHub API error {exc.code} for {method} {url}: {body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"Network error for {method} {url}: {exc}") from exc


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
        _, data, link = github_request("GET", url, token)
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
    filtered.sort(key=lambda r: (r.get("name") or "").lower())
    return filtered


def has_readme(owner: str, repo_name: str, token: str | None) -> bool:
    url = f"{API_BASE}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo_name)}/readme"
    status, _, _ = github_request("GET", url, token, allow_404=True)
    return status == 200


def scan_repos(owner: str, repos: list[dict], token: str | None) -> list[dict]:
    findings: list[dict] = []
    for repo in repos:
        name = repo["name"]
        missing: list[str] = []

        if not (repo.get("description") or "").strip():
            missing.append("description")
        if not repo.get("topics"):
            missing.append("topics")
        if not repo.get("license"):
            missing.append("license")
        if not has_readme(owner, name, token):
            missing.append("README")

        if missing:
            findings.append(
                {
                    "name": name,
                    "html_url": repo.get("html_url", ""),
                    "missing": missing,
                }
            )
    return findings


def build_report_core(total_scanned: int, findings: list[dict]) -> str:
    if not findings:
        return (
            f"All **{total_scanned}** scanned public repositories have a description, "
            "topics, license, and README."
        )

    lines = [
        f"Scanned **{total_scanned}** public, non-fork, non-archived repositories "
        f"(excluding profile repo). **{len(findings)}** need metadata updates:",
        "",
        "| Repository | Missing Description | Missing Topics | Missing License | Missing README |",
        "| --- | :---: | :---: | :---: | :---: |",
    ]

    for item in findings:
        name = item["name"]
        url = item["html_url"]
        link = f"[{name}]({url})" if url else name
        missing = set(item["missing"])
        lines.append(
            "| "
            + " | ".join(
                [
                    link,
                    "Missing" if "description" in missing else "OK",
                    "Missing" if "topics" in missing else "OK",
                    "Missing" if "license" in missing else "OK",
                    "Missing" if "README" in missing else "OK",
                ]
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "### Checklist",
            "- Add a concise repository **description** (About gear icon on repo page).",
            "- Add relevant **topics** for discoverability.",
            "- Add a **LICENSE** file (e.g., MIT).",
            "- Add a **README.md** explaining what the project does and how to run it.",
        ]
    )
    return "\n".join(lines)


def build_issue_body(core: str) -> str:
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return (
        "Automated weekly profile hygiene scan.\n\n"
        f"{CHECK_MARKER_START}\n"
        f"{core}\n"
        f"{CHECK_MARKER_END}\n\n"
        f"_Last checked: {checked_at}_"
    )


def extract_core(body: str) -> str | None:
    if CHECK_MARKER_START not in body or CHECK_MARKER_END not in body:
        return None
    start = body.index(CHECK_MARKER_START) + len(CHECK_MARKER_START)
    end = body.index(CHECK_MARKER_END)
    if end < start:
        return None
    return body[start:end].strip()


def ensure_label(target_repo: str, token: str) -> None:
    label_url = f"{API_BASE}/repos/{target_repo}/labels/{urllib.parse.quote(ISSUE_LABEL)}"
    status, _, _ = github_request("GET", label_url, token, allow_404=True)
    if status == 200:
        return

    create_url = f"{API_BASE}/repos/{target_repo}/labels"
    github_request(
        "POST",
        create_url,
        token,
        payload={
            "name": ISSUE_LABEL,
            "color": ISSUE_LABEL_COLOR,
            "description": ISSUE_LABEL_DESCRIPTION,
        },
    )


def find_existing_issue(target_repo: str, token: str) -> dict | None:
    query = urllib.parse.urlencode({"state": "open", "per_page": 100})
    url: str | None = f"{API_BASE}/repos/{target_repo}/issues?{query}"

    while url:
        _, data, link = github_request("GET", url, token)
        if not isinstance(data, list):
            raise SystemExit(f"Unexpected API response for {url}: expected list")
        for issue in data:
            if "pull_request" in issue:
                continue
            if issue.get("title") == ISSUE_TITLE:
                return issue
        url = next_page_url(link)

    return None


def main() -> int:
    target_repo = os.environ.get("GITHUB_REPOSITORY", "SamiaaZahid/SamiaaZahid").strip()
    owner = os.environ.get("GITHUB_OWNER") or target_repo.split("/")[0]
    token = os.environ.get("GITHUB_TOKEN") or None
    dry_run = os.environ.get("DRY_RUN", "").lower() in {"1", "true", "yes"}

    repos = fetch_owner_repos(owner, token)
    findings = scan_repos(owner, repos, token)
    core = build_report_core(len(repos), findings)
    body = build_issue_body(core)

    if dry_run:
        print(f"DRY_RUN=true — scanned {len(repos)} repos, {len(findings)} with missing metadata.")
        print(body)
        return 0

    if not token:
        raise SystemExit("GITHUB_TOKEN is required to create or update the hygiene report issue.")

    existing = find_existing_issue(target_repo, token)

    if not findings and existing is None:
        print(f"All {len(repos)} repos passed hygiene checks. No issue created.")
        return 0

    ensure_label(target_repo, token)

    if existing is None:
        create_url = f"{API_BASE}/repos/{target_repo}/issues"
        github_request(
            "POST",
            create_url,
            token,
            payload={
                "title": ISSUE_TITLE,
                "body": body,
                "labels": [ISSUE_LABEL],
            },
        )
        print(f"Created issue '{ISSUE_TITLE}' with {len(findings)} flagged repos.")
        return 0

    existing_labels = [lbl["name"] for lbl in existing.get("labels", []) if isinstance(lbl, dict) and "name" in lbl]
    needs_label = ISSUE_LABEL not in existing_labels
    existing_core = extract_core(existing.get("body") or "")

    if existing_core == core.strip() and not needs_label:
        print(f"Existing issue #{existing['number']} is already up to date. No update needed.")
        return 0

    updated_labels = existing_labels if not needs_label else [*existing_labels, ISSUE_LABEL]
    issue_url = f"{API_BASE}/repos/{target_repo}/issues/{existing['number']}"
    github_request(
        "PATCH",
        issue_url,
        token,
        payload={
            "title": ISSUE_TITLE,
            "body": body,
            "labels": updated_labels,
        },
    )
    print(f"Updated issue #{existing['number']} with {len(findings)} flagged repos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
