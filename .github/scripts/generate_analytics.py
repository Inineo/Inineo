import json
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

    # Weekly contribution counts for area chart
    weekly = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in cal["weeks"]]
    max_w = max(weekly) or 1
    cx0, cy0, cw, ch = 430, 62, 338, 64
    pts = []
    for i, val in enumerate(weekly):
        x = cx0 + (cw * i / max(len(weekly) - 1, 1))
        y = cy0 + ch - (ch * (val / max_w))
        pts.append((round(x, 1), round(y, 1)))
    line_d = "M " + " L ".join(f"{x},{y}" for x, y in pts)
    area_d = f"{line_d} L {pts[-1][0]},{cy0 + ch} L {pts[0][0]},{cy0 + ch} Z"

    # Commits by hour (UTC+7) from top 15 recently pushed repos
    tz7 = timezone(timedelta(hours=7))
    hours = [0] * 24
    for r in repos[:15]:
        ref = r.get("defaultBranchRef")
        if ref and ref.get("target") and ref["target"].get("history"):
            for node in ref["target"]["history"]["nodes"]:
                dt = datetime.fromisoformat(node["committedDate"].replace("Z", "+00:00")).astimezone(tz7)
                hours[dt.hour] += 1
    max_h = max(hours) or 1
    hx0, hy0, hw, hh = 430, 294, 338, 52
    bar_w_hr = hw / 24
    hour_bars = []
    for h_idx, cnt in enumerate(hours):
        bh = round(hh * (cnt / max_h), 1)
        bx = round(hx0 + h_idx * bar_w_hr + 1.5, 1)
        by = round(hy0 + hh - bh, 1)
        hour_bars.append(f'<rect x="{bx}" y="{by}" width="{round(bar_w_hr - 3, 1)}" height="{max(bh, 1)}" rx="1.5" fill="#58a6ff" opacity="0.85"/>')

    # Top languages
    lang_totals = {}
    for r in repos:
        for edge in r["languages"]["edges"]:
            name = edge["node"]["name"]
            color = edge["node"]["color"] or "#58a6ff"
            size = edge["size"]
            if name not in lang_totals:
                lang_totals[name] = [0, color]
            lang_totals[name][0] += size
    top_langs = sorted(lang_totals.items(), key=lambda x: x[1][0], reverse=True)[:5]
    total_bytes = sum(v[0] for _, v in top_langs) or 1

    lx0, ly0, lw, lh = 430, 178, 338, 10
    lang_bars = []
    cur_x = lx0
    for i, (_, (size, color)) in enumerate(top_langs):
        w = (lw - (cur_x - lx0)) if i == len(top_langs) - 1 else round(lw * (size / total_bytes), 2)
        lang_bars.append(f'<rect x="{cur_x}" y="{ly0}" width="{max(w, 0)}" height="{lh}" fill="{escape(color)}"/>')
        cur_x += w

    lang_legend = []
    for idx, (name, (size, color)) in enumerate(top_langs):
        pct = size / total_bytes * 100
        col = idx % 2
        row = idx // 2
        lx = 430 + col * 172
        ly = 208 + row * 22
        lang_legend.append(
            f'<circle cx="{lx + 4}" cy="{ly - 4}" r="4" fill="{escape(color)}"/>'
            f'<text x="{lx + 14}" y="{ly}" class="label">{escape(name)} <tspan class="muted">{pct:.1f}%</tspan></text>'
        )

    stats = [
        ("Contributions", f"{total_contrib:,}"),
        ("Total Stars", f"{total_stars:,}"),
        ("Commits", f"{total_commits:,}"),
        ("Pull Requests", f"{total_prs:,}"),
        ("Issues", f"{total_issues:,}"),
        ("Public Repos", f"{total_repos:,}"),
        ("Contributed To", f"{contributed_to:,}"),
        ("Joined GitHub", joined_year),
    ]
    stat_items = []
    for idx, (label, val) in enumerate(stats):
        col = idx % 2
        row = idx // 2
        sx = 32 + col * 185
        sy = 168 + row * 48
        stat_items.append(
            f'<text x="{sx}" y="{sy}" class="muted">{escape(label)}</text>'
            f'<text x="{sx}" y="{sy + 18}" class="value">{escape(val)}</text>'
        )

    display_name = escape(user.get("name") or user["login"])
    return f"""<svg width="800" height="370" viewBox="0 0 800 370" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
    .title {{ font-size: 16px; font-weight: 600; fill: #58a6ff; }}
    .subtitle {{ font-size: 13px; font-weight: 600; fill: #c9d1d9; }}
    .label {{ font-size: 12px; fill: #c9d1d9; }}
    .muted {{ font-size: 11px; fill: #8b949e; }}
    .value {{ font-size: 15px; font-weight: 600; fill: #ffffff; }}
  </style>
  <defs>
    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#58a6ff" stop-opacity="0.35"/>
      <stop offset="100%" stop-color="#58a6ff" stop-opacity="0.02"/>
    </linearGradient>
    <clipPath id="barClip"><rect x="{lx0}" y="{ly0}" width="{lw}" height="{lh}" rx="5"/></clipPath>
  </defs>
  <rect x="0.5" y="0.5" width="799" height="369" rx="10" fill="#0d1117" stroke="#30363d"/>
  <text x="32" y="38" class="title">{display_name} (@{escape(user["login"])})</text>
  <text x="32" y="58" class="muted">GitHub Activity &amp; Repository Overview</text>
  <text x="430" y="38" class="subtitle">Contributions (Last Year)</text>
  <path d="{area_d}" fill="url(#areaGrad)"/>
  <path d="{line_d}" stroke="#58a6ff" stroke-width="2" fill="none"/>
  <line x1="32" y1="140" x2="768" y2="140" stroke="#21262d" stroke-width="1"/>
  {"".join(stat_items)}
  <line x1="400" y1="154" x2="400" y2="348" stroke="#21262d" stroke-width="1"/>
  <text x="430" y="166" class="subtitle">Top Languages</text>
  <g clip-path="url(#barClip)">{"".join(lang_bars)}</g>
  {"".join(lang_legend)}
  <text x="430" y="284" class="subtitle">Commits by Hour (UTC+7)</text>
  {"".join(hour_bars)}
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
