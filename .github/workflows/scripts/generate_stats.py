#!/usr/bin/env python3
"""Generate self-hosted Tokyo Night GitHub statistics SVGs for amar-codes02."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import urllib.request
from pathlib import Path

GRAPHQL_URL = "https://api.github.com/graphql"


def graphql_query(query: str, token: str) -> dict:
    """Execute a GitHub GraphQL API request using the provided token."""
    payload = json.dumps({"query": query}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "amar-codes02-stats-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    return data


def fetch_user_stats(username: str, token: str) -> dict:
    """Fetch profile metadata, repositories, languages, and multi-year contributions."""
    meta_query = f"""
    query {{
      user(login: "{username}") {{
        name
        createdAt
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {{
          totalCount
          nodes {{
            name
            stargazerCount
            languages(first: 10, orderBy: {{field: SIZE, direction: DESC}}) {{
              edges {{
                size
                node {{ name color }}
              }}
            }}
          }}
        }}
        pullRequests(first: 1) {{ totalCount }}
        issues(first: 1) {{ totalCount }}
      }}
    }}
    """
    base = graphql_query(meta_query, token)["data"]["user"]
    created_year = int(base["createdAt"][:4])
    current_year = dt.datetime.now(dt.timezone.utc).year

    aliases = []
    for yr in range(created_year, current_year + 1):
        aliases.append(
            f'y{yr}: contributionsCollection(from: "{yr}-01-01T00:00:00Z", to: "{yr}-12-31T23:59:59Z") {{'
            " totalCommitContributions"
            " contributionCalendar { totalContributions weeks { contributionDays { contributionCount date } } }"
            " }"
        )
    contrib_query = f'query {{ user(login: "{username}") {{ {" ".join(aliases)} }} }}'
    contrib_data = graphql_query(contrib_query, token)["data"]["user"]
    base.update(contrib_data)
    return base


def compute_metrics(user: dict) -> dict:
    """Aggregate all-time stats, streaks, and language breakdown from GraphQL data."""
    repos = user["repositories"]["nodes"]
    total_repos = user["repositories"]["totalCount"]
    total_stars = sum(r["stargazerCount"] for r in repos)
    total_prs = user["pullRequests"]["totalCount"]
    total_issues = user["issues"]["totalCount"]

    lang_totals: dict[str, dict] = {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            lname = edge["node"]["name"]
            lcolor = edge["node"].get("color") or "#70a5fd"
            if lname not in lang_totals:
                lang_totals[lname] = {"size": 0, "color": lcolor}
            lang_totals[lname]["size"] += edge["size"]

    total_commits = 0
    total_contributions = 0
    day_counts: dict[str, int] = {}

    for key, val in sorted(user.items()):
        if not key.startswith("y") or not isinstance(val, dict):
            continue
        total_commits += val.get("totalCommitContributions", 0)
        cal = val.get("contributionCalendar", {})
        total_contributions += cal.get("totalContributions", 0)
        for week in cal.get("weeks", []):
            for day in week.get("contributionDays", []):
                day_counts[day["date"]] = day["contributionCount"]

    today_str = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    sorted_days = sorted((d, c) for d, c in day_counts.items() if d <= today_str)

    longest_streak = 0
    running = 0
    for _, cnt in sorted_days:
        if cnt > 0:
            running += 1
            if running > longest_streak:
                longest_streak = running
        else:
            running = 0

    # Current streak allows today to still be 0 if yesterday had a contribution
    current_streak = 0
    if sorted_days:
        idx = len(sorted_days) - 1
        if sorted_days[idx][1] == 0 and idx > 0 and sorted_days[idx - 1][1] > 0:
            idx -= 1
        while idx >= 0 and sorted_days[idx][1] > 0:
            current_streak += 1
            idx -= 1

    sorted_langs = sorted(
        ((k, v["size"], v["color"]) for k, v in lang_totals.items()),
        key=lambda x: x[1],
        reverse=True,
    )

    return {
        "display_name": user.get("name") or "amar-codes02",
        "total_stars": total_stars,
        "total_commits": total_commits,
        "total_prs": total_prs,
        "total_issues": total_issues,
        "public_repos": total_repos,
        "total_contributions": total_contributions,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "languages": sorted_langs,
        "updated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
    }


def format_bytes(num_bytes: int) -> str:
    """Format byte size cleanly for display."""
    if num_bytes >= 1_000_000:
        return f"{num_bytes / 1_000_000:.2f} MB"
    if num_bytes >= 1_000:
        return f"{num_bytes / 1_000:.1f} KB"
    return f"{num_bytes} B"


def render_stats_svg(m: dict) -> str:
    """Render the Tokyo Night GitHub statistics card SVG."""
    title = html.escape(f"{m['display_name']}'s GitHub Stats")
    rows = [
        ("Total Contributions", str(m["total_contributions"]), "M8 1.5l1.8 3.7 4.1.6-3 2.9.7 4.1L8 10.9l-3.6 1.9.7-4.1-3-2.9 4.1-.6z"),
        ("Total Commits", str(m["total_commits"]), "M11.93 8.5a4.002 4.002 0 0 1-7.86 0H.75a.75.75 0 0 1 0-1.5h3.32a4.002 4.002 0 0 1 7.86 0h3.32a.75.75 0 0 1 0 1.5h-3.32Z"),
        ("Pull Requests &amp; Stars", f"{m['total_prs']} PRs · {m['total_stars']} ★", "M7.177 3.073L9.573.677A.25.25 0 0 1 10 .854v4.792a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 0-.354zM3.75 2.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5zm-2.25.75a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0V5.372A2.25 2.25 0 0 1 1.5 3.25zM11 2.5h-1V4h1a1 1 0 0 1 1 1v5.628a2.251 2.251 0 1 0 1.5 0V5A2.5 2.5 0 0 0 11 2.5zm1 10.25a.75.75 0 1 1 1.5 0 .75.75 0 0 1-1.5 0zM3.75 12a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5z"),
        ("Public Repositories", str(m["public_repos"]), "M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8Z"),
        ("Longest / Current Streak", f"{m['longest_streak']}d / {m['current_streak']}d", "M8 0a8 8 0 1 1 0 16A8 8 0 0 1 8 0ZM1.5 8a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Zm7-3.25v2.992l2.028.812a.75.75 0 0 1-.557 1.392l-2.5-1A.75.75 0 0 1 7 8.25v-3.5a.75.75 0 0 1 1.5 0Z"),
    ]

    row_svg = []
    for idx, (label, val, d_path) in enumerate(rows):
        y = 58 + idx * 25
        row_svg.append(
            f'<g transform="translate(24, {y})">'
            f'<svg x="0" y="0" width="16" height="16" viewBox="0 0 16 16" fill="#bf91f3"><path fill-rule="evenodd" d="{d_path}"/></svg>'
            f'<text x="26" y="12.5" class="label">{label}:</text>'
            f'<text x="220" y="12.5" class="value">{html.escape(val)}</text>'
            f"</g>"
        )

    # Ring progress visual on the right showing activity summary
    contrib = m["total_contributions"]
    ring_r = 46
    ring_c = 2 * 3.14159265 * ring_r
    fill_ratio = min(1.0, max(0.2, contrib / 150.0))
    dash_offset = ring_c * (1.0 - fill_ratio)

    return f"""<svg width="495" height="195" viewBox="0 0 495 195" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="title-stats">
  <title id="title-stats">{title}</title>
  <style>
    .header {{ font: 700 16px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #70a5fd; }}
    .label {{ font: 600 13px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #a9b1d6; }}
    .value {{ font: 700 13px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #38bdae; }}
    .ring-num {{ font: 700 22px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #70a5fd; }}
    .ring-sub {{ font: 600 10px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #a9b1d6; }}
    .footer {{ font: 500 10px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #565f89; }}
  </style>
  <rect x="0.5" y="0.5" rx="8" width="494" height="194" fill="#1a1b27" stroke="#292e42"/>
  <text x="24" y="34" class="header">{title}</text>
  {"".join(row_svg)}
  <g transform="translate(412, 102)">
    <circle cx="0" cy="0" r="{ring_r}" stroke="#292e42" stroke-width="7" fill="none"/>
    <circle cx="0" cy="0" r="{ring_r}" stroke="#38bdae" stroke-width="7" fill="none"
            stroke-linecap="round" stroke-dasharray="{ring_c:.2f}" stroke-dashoffset="{dash_offset:.2f}"
            transform="rotate(-90)"/>
    <text x="0" y="1" text-anchor="middle" class="ring-num">{contrib}</text>
    <text x="0" y="17" text-anchor="middle" class="ring-sub">Contributions</text>
  </g>
  <text x="471" y="182" text-anchor="end" class="footer">Synced {m['updated_utc']}</text>
</svg>
"""


def render_langs_svg(m: dict) -> str:
    """Render the Tokyo Night Top Languages card SVG."""
    langs = m["languages"][:4]
    total_size = sum(sz for _, sz, _ in langs) or 1

    bar_x = 24
    bar_w = 447
    bar_segments = []
    cur_x = float(bar_x)
    for idx, (name, sz, color) in enumerate(langs):
        seg_w = (sz / total_size) * bar_w
        if idx == len(langs) - 1:
            seg_w = (bar_x + bar_w) - cur_x
        bar_segments.append(
            f'<rect x="{cur_x:.2f}" y="52" width="{max(seg_w, 2):.2f}" height="10" fill="{html.escape(color)}"/>'
        )
        cur_x += seg_w

    step = 24 if len(langs) > 3 else 36
    start_y = 88 if len(langs) > 3 else 92
    legend_items = []
    for idx, (name, sz, color) in enumerate(langs):
        pct = (sz / total_size) * 100.0
        y = start_y + idx * step
        size_label = format_bytes(sz)
        track_w = 447
        fill_w = max(4.0, (pct / 100.0) * track_w)
        track = (
            f'<rect x="0" y="8" width="{track_w}" height="5" rx="2.5" fill="#292e42"/>'
            f'<rect x="0" y="8" width="{fill_w:.2f}" height="5" rx="2.5" fill="{html.escape(color)}"/>'
            if len(langs) <= 3
            else ""
        )
        legend_items.append(
            f'<g transform="translate(24, {y})">'
            f'<circle cx="6" cy="-4" r="5" fill="{html.escape(color)}"/>'
            f'<text x="18" y="0" class="lang-name">{html.escape(name)}</text>'
            f'<text x="447" y="0" text-anchor="end" class="lang-pct">{pct:.2f}% · {html.escape(size_label)}</text>'
            f'{track}'
            f"</g>"
        )

    return f"""<svg width="495" height="195" viewBox="0 0 495 195" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="title-langs">
  <title id="title-langs">Most Used Languages</title>
  <style>
    .header {{ font: 700 16px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #70a5fd; }}
    .lang-name {{ font: 600 13px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #a9b1d6; }}
    .lang-pct {{ font: 600 12.5px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #38bdae; }}
    .footer {{ font: 500 10px 'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif; fill: #565f89; }}
  </style>
  <defs>
    <clipPath id="bar-clip">
      <rect x="24" y="52" width="447" height="10" rx="5"/>
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" rx="8" width="494" height="194" fill="#1a1b27" stroke="#292e42"/>
  <text x="24" y="34" class="header">Most Used Languages</text>
  <g clip-path="url(#bar-clip)">
    {"".join(bar_segments)}
  </g>
  {"".join(legend_items)}
  <text x="471" y="182" text-anchor="end" class="footer">Across {m['public_repos']} public repos · {m['updated_utc']}</text>
</svg>
"""


def main() -> None:
    out_dir = Path(os.environ.get("OUTPUT_DIR", "assets"))
    out_dir.mkdir(parents=True, exist_ok=True)

    snapshot = os.environ.get("SNAPSHOT_JSON")
    if snapshot:
        with open(snapshot, "r", encoding="utf-8") as f:
            user = json.load(f)["data"]["user"]
    else:
        token = os.environ["GITHUB_TOKEN"]
        username = os.environ.get("GITHUB_USER", "amar-codes02")
        user = fetch_user_stats(username, token)

    metrics = compute_metrics(user)
    (out_dir / "github-stats.svg").write_text(render_stats_svg(metrics), encoding="utf-8")
    (out_dir / "top-langs.svg").write_text(render_langs_svg(metrics), encoding="utf-8")
    print(f"Generated SVGs in {out_dir}: contributions={metrics['total_contributions']}, commits={metrics['total_commits']}")


if __name__ == "__main__":
    main()
