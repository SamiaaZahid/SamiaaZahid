#!/usr/bin/env python3
"""Generate a weekly GitHub activity digest across SamiaaZahid's public repos.

Uses Python standard library only.
- Summarizes last 7 days of commits, open PRs, and failing workflow runs.
- Writes `weekly-digest.md` for workflow artifact upload.
- Opens an issue labeled `digest` on the target repository.
- Optionally sends notifications via:
    - Telegram (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`)
    - Generic webhook / email relay (`DIGEST_WEBHOOK_URL`)
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API_BASE = "https://api.github.com"
DIGEST_LABEL = "digest"
DIGEST_LABEL_COLOR = "0e8a16"
DIGEST_LABEL_DESC = "Automated weekly repository activity digest"


def github_request(
    method: str,
    url: str,
    token: str | None,
    payload: dict | None = None,
    allow_error_codes: set[int] | None = None,
) -> tuple[int, object | None, str | None]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "weekly-digest-bot",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None), resp.headers.get("Link")
    except urllib.error.HTTPError as exc:
        if allow_error_codes and exc.code in allow_error_codes:
            return exc.code, None, None
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API {exc.code} for {method} {url}: {body}") from exc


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
        _, data, link = github_request("GET", url, token)
        if not isinstance(data, list):
            break
        repos.extend(data)
        url = next_page_url(link)
    return [
        r for r in repos
        if not r.get("private", False) and not r.get("fork", False) and not r.get("archived", False)
    ]


def collect_repo_stats(owner: str, repo: dict, since_iso: str, token: str | None) -> dict:
    name = repo["name"]
    q_commits = urllib.parse.urlencode({"since": since_iso, "per_page": 100})
    _, commits_data, _ = github_request(
        "GET",
        f"{API_BASE}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}/commits?{q_commits}",
        token,
        allow_error_codes={404, 409},
    )
    commits = commits_data if isinstance(commits_data, list) else []

    _, prs_data, _ = github_request(
        "GET",
        f"{API_BASE}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}/pulls?state=open&per_page=100",
        token,
        allow_error_codes={404},
    )
    open_prs = prs_data if isinstance(prs_data, list) else []

    q_runs = urllib.parse.urlencode({"status": "failure", "per_page": 30})
    _, runs_data, _ = github_request(
        "GET",
        f"{API_BASE}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}/actions/runs?{q_runs}",
        token,
        allow_error_codes={403, 404},
    )
    failing_runs = []
    if isinstance(runs_data, dict):
        for run in runs_data.get("workflow_runs") or []:
            created = run.get("created_at") or ""
            if created >= since_iso:
                failing_runs.append(run)

    return {
        "name": name,
        "html_url": repo.get("html_url", ""),
        "commits": len(commits),
        "open_prs": len(open_prs),
        "failing_runs": failing_runs,
    }


def render_digest(owner: str, stats: list[dict], since_dt: datetime, now_dt: datetime) -> str:
    total_commits = sum(s["commits"] for s in stats)
    total_prs = sum(s["open_prs"] for s in stats)
    total_failures = sum(len(s["failing_runs"]) for s in stats)

    lines = [
        f"# Weekly GitHub Digest — {now_dt.strftime('%Y-%m-%d')}",
        "",
        f"Window: `{since_dt.strftime('%Y-%m-%d')}` to `{now_dt.strftime('%Y-%m-%d')}` UTC across **{len(stats)}** public repos for **{owner}**.",
        "",
        f"- **Commits:** {total_commits}",
        f"- **Open PRs:** {total_prs}",
        f"- **Failing workflow runs:** {total_failures}",
        "",
        "| Repository | Commits (7d) | Open PRs | Failing Checks (7d) |",
        "| --- | :---: | :---: | :---: |",
    ]

    active = sorted(stats, key=lambda s: (s["commits"], len(s["failing_runs"]), s["open_prs"]), reverse=True)
    for item in active:
        link = f"[{item['name']}]({item['html_url']})" if item["html_url"] else item["name"]
        lines.append(f"| {link} | {item['commits']} | {item['open_prs']} | {len(item['failing_runs'])} |")

    failures_list = [
        (item["name"], run)
        for item in active
        for run in item["failing_runs"]
    ]
    if failures_list:
        lines.extend(["", "## Failing Checks"])
        for repo_name, run in failures_list[:15]:
            wf_name = run.get("name") or "Workflow"
            run_url = run.get("html_url") or ""
            created = (run.get("created_at") or "")[:10]
            lines.append(f"- **{repo_name}** — [{wf_name}]({run_url}) ({created})")

    return "\n".join(lines) + "\n"


def ensure_label(target_repo: str, token: str) -> None:
    status, _, _ = github_request(
        "GET",
        f"{API_BASE}/repos/{target_repo}/labels/{urllib.parse.quote(DIGEST_LABEL)}",
        token,
        allow_error_codes={404},
    )
    if status == 200:
        return
    github_request(
        "POST",
        f"{API_BASE}/repos/{target_repo}/labels",
        token,
        payload={"name": DIGEST_LABEL, "color": DIGEST_LABEL_COLOR, "description": DIGEST_LABEL_DESC},
    )


def send_telegram(text: str, bot_token: str, chat_id: str) -> None:
    url = f"https://api.telegram.org/bot{urllib.parse.quote(bot_token)}/sendMessage"
    payload = {"chat_id": chat_id, "text": text[:3900], "disable_web_page_preview": True}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        resp.read()
    print("Sent Telegram digest notification.")


def send_webhook(url: str, title: str, markdown: str) -> None:
    payload = {"title": title, "content": markdown}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        resp.read()
    print("Sent webhook digest notification.")


def main() -> int:
    target_repo = os.environ.get("GITHUB_REPOSITORY", "SamiaaZahid/SamiaaZahid").strip()
    owner = os.environ.get("GITHUB_OWNER") or target_repo.split("/")[0]
    token = os.environ.get("GITHUB_TOKEN") or None
    out_file = Path(os.environ.get("DIGEST_OUTPUT", "weekly-digest.md"))

    now_dt = datetime.now(timezone.utc)
    since_dt = now_dt - timedelta(days=7)
    since_iso = since_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    repos = fetch_repos(owner, token)
    stats = [collect_repo_stats(owner, r, since_iso, token) for r in repos]
    markdown = render_digest(owner, stats, since_dt, now_dt)

    out_file.write_text(markdown, encoding="utf-8")
    print(f"Wrote digest artifact to {out_file} ({len(repos)} repos scanned).")

    title = f"Weekly Digest: {now_dt.strftime('%Y-%m-%d')}"

    if token and os.environ.get("CREATE_ISSUE", "true").lower() in {"1", "true", "yes"}:
        ensure_label(target_repo, token)
        github_request(
            "POST",
            f"{API_BASE}/repos/{target_repo}/issues",
            token,
            payload={"title": title, "body": markdown, "labels": [DIGEST_LABEL]},
        )
        print(f"Created issue '{title}' in {target_repo}.")

    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            send_telegram(markdown, tg_token, tg_chat)
        except Exception as exc:
            print(f"Telegram notification failed (non-fatal): {exc}", file=sys.stderr)

    webhook_url = os.environ.get("DIGEST_WEBHOOK_URL", "").strip()
    if webhook_url:
        try:
            send_webhook(webhook_url, title, markdown)
        except Exception as exc:
            print(f"Webhook notification failed (non-fatal): {exc}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
