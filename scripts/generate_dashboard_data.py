#!/usr/bin/env python3
"""Generate dashboard/data/stats.json for the cross-repo GitHub Pages dashboard.

Uses Python standard library only.
Outputs:
- generated_at, owner, totals (repos, stars, forks, commits_30d, languages)
- languages: [{name, count, pct}]
- repos: [{name, url, description, language, stars, forks, updated_at}]
- recent_commits: [{repo, sha, message, url, date}]
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

API_BASE = "https://api.github.com"


def github_get(url: str, token: str | None, allow_404_409: bool = False) -> tuple[object | None, str | None]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "cross-repo-dashboard",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            link = resp.headers.get("Link")
            return json.loads(resp.read().decode("utf-8")), link
    except urllib.error.HTTPError as exc:
        if allow_404_409 and exc.code in {404, 409}:
            return None, None
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API {exc.code} for {url}: {body}") from exc


def next_page_url(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        match = re.search(r'<([^>]+)>\s*;\s*rel="next"', part)
        if match:
            return match.group(1)
    return None


def fetch_repos(owner: str, token: str | None) -> list[dict]:
    query = urllib.parse.urlencode(
        {"type": "owner", "sort": "updated", "direction": "desc", "per_page": 100}
    )
    url: str | None = f"{API_BASE}/users/{urllib.parse.quote(owner)}/repos?{query}"
    repos: list[dict] = []
    while url:
        data, link = github_get(url, token)
        if not isinstance(data, list):
            break
        repos.extend(data)
        url = next_page_url(link)
    return [
        r for r in repos
        if not r.get("private", False)
        and not r.get("fork", False)
        and not r.get("archived", False)
        and r.get("name", "").lower() != owner.lower()
    ]


def main() -> int:
    owner = os.environ.get("GITHUB_OWNER", "SamiaaZahid").strip() or "SamiaaZahid"
    token = os.environ.get("GITHUB_TOKEN") or None
    out_path = Path(os.environ.get("STATS_OUTPUT", "dashboard/data/stats.json"))
    out_path.parent.mkdir(parents=True, exist_ok=True)

    now_dt = datetime.now(timezone.utc)
    since_30d = (now_dt - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")

    repos = fetch_repos(owner, token)
    lang_counts: Counter[str] = Counter()
    recent_commits: list[dict] = []
    repo_rows: list[dict] = []
    commits_30d_total = 0

    for repo in repos:
        name = repo["name"]
        lang = repo.get("language") or "Other"
        lang_counts[lang] += 1

        repo_rows.append(
            {
                "name": name,
                "url": repo.get("html_url", ""),
                "description": repo.get("description") or "",
                "language": repo.get("language") or "—",
                "stars": int(repo.get("stargazers_count", 0)),
                "forks": int(repo.get("forks_count", 0)),
                "updated_at": repo.get("updated_at") or "",
            }
        )

        # Fetch recent commits in last 30 days (cap per-repo call to keep API usage minimal).
        q = urllib.parse.urlencode({"since": since_30d, "per_page": 30})
        commits_data, _ = github_get(
            f"{API_BASE}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}/commits?{q}",
            token,
            allow_404_409=True,
        )
        if isinstance(commits_data, list):
            commits_30d_total += len(commits_data)
            for c in commits_data[:5]:
                commit_obj = c.get("commit") or {}
                message = (commit_obj.get("message") or "").splitlines()[0].strip()
                author_date = ((commit_obj.get("author") or {}).get("date")) or ""
                recent_commits.append(
                    {
                        "repo": name,
                        "sha": (c.get("sha") or "")[:7],
                        "message": message,
                        "url": c.get("html_url") or "",
                        "date": author_date,
                    }
                )

    recent_commits.sort(key=lambda c: c["date"], reverse=True)
    repo_rows.sort(key=lambda r: (r["stars"], r["updated_at"]), reverse=True)

    total_lang = sum(lang_counts.values()) or 1
    languages = [
        {"name": lang, "count": count, "pct": round((count / total_lang) * 100, 1)}
        for lang, count in lang_counts.most_common()
    ]

    payload = {
        "owner": owner,
        "generated_at": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "totals": {
            "repos": len(repos),
            "stars": sum(r["stars"] for r in repo_rows),
            "forks": sum(r["forks"] for r in repo_rows),
            "commits_30d": commits_30d_total,
            "languages": len([k for k in lang_counts if k != "Other"]),
        },
        "languages": languages,
        "repos": repo_rows,
        "recent_commits": recent_commits[:15],
    }

    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {out_path} ({len(repos)} repos, {len(recent_commits[:15])} recent commits).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
