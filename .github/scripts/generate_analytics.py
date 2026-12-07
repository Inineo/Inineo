import json
import math
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

TOKEN = os.environ["GITHUB_TOKEN"]
USERNAME = os.environ.get("GITHUB_REPOSITORY_OWNER", "Inineo")
OUT_PATH = "assets/analytics.svg"

QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    login
    createdAt
    repositoriesContributedTo(contributionTypes: [COMMIT, PULL_REQUEST, ISSUE, REPOSITORY]) {
      totalCount
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, orderBy: {field: PUSHED_AT, direction: DESC}) {
      totalCount
      nodes {
        stargazerCount
        primaryLanguage { name color }
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 30) {
                totalCount
                nodes {
                  committedDate
                }
              }
            }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
          }
        }
      }
    }
  }
}
"""


def fetch_stats():
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": USERNAME}}).encode(),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "github-analytics-svg",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode())
    if "errors" in payload:
        raise RuntimeError(payload["errors"])
    return payload["data"]["user"]


def donut_svg(cx, cy, r_outer, r_inner, items):
    total = sum(v for _, v, _ in items) or 1
    paths = []
    angle = -math.pi / 2
    for _, val, color in items:
        frac = val / total
        if frac <= 0:
            continue
        if frac >= 0.999:
            paths.append(
                f'<circle cx="{cx}" cy="{cy}" r="{(r_outer + r_inner) / 2}" '
                f'fill="none" stroke="{escape(color)}" stroke-width="{r_outer - r_inner}"/>'
            )
            break
        end_angle = angle + frac * 2 * math.pi
        large = 1 if frac > 0.5 else 0
        x1, y1 = cx + r_outer * math.cos(angle), cy + r_outer * math.sin(angle)
        x2, y2 = cx + r_outer * math.cos(end_angle), cy + r_outer * math.sin(end_angle)
        x3, y3 = cx + r_inner * math.cos(end_angle), cy + r_inner * math.sin(end_angle)
        x4, y4 = cx + r_inner * math.cos(angle), cy + r_inner * math.sin(angle)
        d = (
            f"M {x1:.2f},{y1:.2f} "
            f"A {r_outer},{r_outer} 0 {large},1 {x2:.2f},{y2:.2f} "
            f"L {x3:.2f},{y3:.2f} "
            f"A {r_inner},{r_inner} 0 {large},0 {x4:.2f},{y4:.2f} Z"
        )
        paths.append(f'<path d="{d}" fill="{escape(color)}"/>')
        angle = end_angle
    return "".join(paths)


def lang_legend_svg(x0, y0, items):
    total = sum(v for _, v, _ in items) or 1
    out = []
    for i, (name, val, color) in enumerate(items):
        y = y0 + i * 22
        pct = val / total * 100
        out.append(
            f'<rect x="{x0}" y="{y - 9}" width="10" height="10" rx="2" fill="{escape(color)}"/>'
            f'<text x="{x0 + 16}" y="{y}" class="label">{escape(name)} <tspan class="muted">{pct:.1f}%</tspan></text>'
        )
    return "".join(out)


def build_svg(user):
    repos = user["repositories"]["nodes"]
    total_repos = user["repositories"]["totalCount"]
    total_stars = sum(r["stargazerCount"] for r in repos)
    contributed_to = user["repositoriesContributedTo"]["totalCount"]
    joined_year = user["createdAt"][:4]

    contrib = user["contributionsCollection"]
    cal = contrib["contributionCalendar"]
    total_contrib = cal["totalContributions"]
    total_commits = contrib["totalCommitContributions"]
    total_prs = contrib["totalPullRequestContributions"]
    total_issues = contrib["totalIssueContributions"]

    # Panel 1: Contribution area chart
    weekly = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in cal["weeks"]]
    max_w = max(weekly) or 1
    cx0, cy0, cw, ch = 360, 46, 412, 92
    pts = []
    for i, val in enumerate(weekly):
        x = cx0 + (cw * i / max(len(weekly) - 1, 1))
        y = cy0 + ch - (ch * (val / max_w))
        pts.append((round(x, 1), round(y, 1)))
    line_d = "M " + " L ".join(f"{x},{y}" for x, y in pts)
    area_d = f"{line_d} L {pts[-1][0]},{cy0 + ch} L {pts[0][0]},{cy0 + ch} Z"

    # Panel 3: Commits by hour (UTC+7)
    tz7 = timezone(timedelta(hours=7))
    hours = [0] * 24
    for r in repos[:15]:
        ref = r.get("defaultBranchRef")
        if ref and ref.get("target") and ref["target"].get("history"):
            for node in ref["target"]["history"]["nodes"]:
                dt = datetime.fromisoformat(node["committedDate"].replace("Z", "+00:00")).astimezone(tz7)
                hours[dt.hour] += 1
    max_h = max(hours) or 1
    hx0, hy0, hw, hh = 432, 232, 342, 86
    bar_w_hr = hw / 24
    hour_bars = []
    for h_idx, cnt in enumerate(hours):
        bh = round(hh * (cnt / max_h), 1)
        bx = round(hx0 + h_idx * bar_w_hr + 1.5, 1)
        by = round(hy0 + hh - bh, 1)
        hour_bars.append(f'<rect x="{bx}" y="{by}" width="{round(bar_w_hr - 3, 1)}" height="{max(bh, 1)}" rx="1.5" fill="#58a6ff" opacity="0.85"/>')
    hour_labels = "".join(
        f'<text x="{round(hx0 + h * bar_w_hr + bar_w_hr / 2, 1)}" y="{hy0 + hh + 16}" text-anchor="middle" class="muted">{h}</text>'
        for h in (0, 6, 12, 18, 23)
    )

    # Panel 4: Top Languages by Repo (byte size)
    repo_langs = {}
    commit_langs = {}
    for r in repos:
        for edge in r["languages"]["edges"]:
            name = edge["node"]["name"]
            color = edge["node"]["color"] or "#58a6ff"
            size = edge["size"]
            if name not in repo_langs:
                repo_langs[name] = [0, color]
            repo_langs[name][0] += size

        pl = r.get("primaryLanguage")
        ref = r.get("defaultBranchRef")
        c_cnt = ref["target"]["history"]["totalCount"] if (ref and ref.get("target") and ref["target"].get("history")) else 0
        if pl and c_cnt > 0:
            pname = pl["name"]
            pcolor = pl["color"] or "#58a6ff"
            if pname not in commit_langs:
                commit_langs[pname] = [0, pcolor]
            commit_langs[pname][0] += c_cnt

    top_repo_langs = [(k, v[0], v[1]) for k, v in sorted(repo_langs.items(), key=lambda x: x[1][0], reverse=True)[:5]]
    top_commit_langs = [(k, v[0], v[1]) for k, v in sorted(commit_langs.items(), key=lambda x: x[1][0], reverse=True)[:5]]

    stats_rows = [
        ("Total Stars", f"{total_stars:,}"),
        ("Commits", f"{total_commits:,}"),
        ("Total PRs", f"{total_prs:,}"),
        ("Total Issues", f"{total_issues:,}"),
        ("Contributed to", f"{contributed_to:,}"),
    ]
    stats_svg = "".join(
        f'<text x="24" y="{236 + i * 24}" class="label">{escape(k)}</text>'
        f'<text x="210" y="{236 + i * 24}" text-anchor="end" class="value">{escape(v)}</text>'
        for i, (k, v) in enumerate(stats_rows)
    )

    display_name = escape(user.get("name") or user["login"])
    return f"""<svg width="800" height="540" viewBox="0 0 800 540" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
    .title {{ font-size: 16px; font-weight: 600; fill: #58a6ff; }}
    .panel-title {{ font-size: 15px; font-weight: 600; fill: #58a6ff; }}
    .label {{ font-size: 12px; fill: #c9d1d9; }}
    .muted {{ font-size: 11px; fill: #8b949e; }}
    .value {{ font-size: 13px; font-weight: 600; fill: #ffffff; }}
    @keyframes fadeIn {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
    @keyframes riseUp {{ from {{ transform: scaleY(0); opacity: 0.2; }} to {{ transform: scaleY(1); opacity: 1; }} }}
    @keyframes spinIn {{ from {{ transform: rotate(-120deg) scale(0.85); opacity: 0; }} to {{ transform: rotate(0deg) scale(1); opacity: 1; }} }}
    .fade-in {{ animation: fadeIn 0.7s ease-out both; }}
    .rise {{ transform-box: fill-box; transform-origin: bottom; animation: riseUp 0.9s cubic-bezier(0.22, 1, 0.36, 1) both; }}
    .spin-in {{ transform-box: fill-box; transform-origin: center; animation: spinIn 0.9s cubic-bezier(0.22, 1, 0.36, 1) both; }}
  </style>
  <defs>
    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#58a6ff" stop-opacity="0.38"/>
      <stop offset="100%" stop-color="#58a6ff" stop-opacity="0.02"/>
    </linearGradient>
  </defs>

  <!-- Panel 1: Profile & Contributions -->
  <rect x="0.5" y="0.5" width="799" height="164" rx="10" fill="#0d1117" stroke="#30363d"/>
  <text x="24" y="34" class="title">{display_name} (@{escape(user["login"])})</text>
  <text x="24" y="66" class="label">{total_contrib:,} Contributions in last year</text>
  <text x="24" y="92" class="label">{total_repos:,} Public Repos</text>
  <text x="24" y="118" class="label">Joined GitHub in {joined_year}</text>
  <text x="772" y="32" text-anchor="end" class="muted">contributions in the last year</text>
  <g class="rise">
    <path d="{area_d}" fill="url(#areaGrad)"/>
    <path d="{line_d}" stroke="#58a6ff" stroke-width="2" fill="none"/>
  </g>

  <!-- Panel 2: Stats -->
  <rect x="0.5" y="177.5" width="393" height="174" rx="10" fill="#0d1117" stroke="#30363d"/>
  <text x="24" y="208" class="panel-title">Stats</text>
  <g class="fade-in">{stats_svg}</g>

  <!-- Panel 3: Commits (UTC+7) -->
  <rect x="406.5" y="177.5" width="393" height="174" rx="10" fill="#0d1117" stroke="#30363d"/>
  <text x="432" y="208" class="panel-title">Commits (UTC +7.00)</text>
  <g class="rise">{"".join(hour_bars)}</g>
  {hour_labels}

  <!-- Panel 4: Top Languages by Repo -->
  <rect x="0.5" y="364.5" width="393" height="174" rx="10" fill="#0d1117" stroke="#30363d"/>
  <text x="24" y="395" class="panel-title">Top Languages by Repo</text>
  <g class="fade-in">{lang_legend_svg(24, 424, top_repo_langs)}</g>
  <g class="spin-in">{donut_svg(300, 464, 52, 28, top_repo_langs)}</g>

  <!-- Panel 5: Top Languages by Commit -->
  <rect x="406.5" y="364.5" width="393" height="174" rx="10" fill="#0d1117" stroke="#30363d"/>
  <text x="432" y="395" class="panel-title">Top Languages by Commit</text>
  <g class="fade-in">{lang_legend_svg(432, 424, top_commit_langs)}</g>
  <g class="spin-in">{donut_svg(706, 464, 52, 28, top_commit_langs)}</g>
</svg>
"""


def main():
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    user = fetch_stats()
    svg = build_svg(user)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(svg)


if __name__ == "__main__":
    main()
