import json
import os
import urllib.request
from xml.sax.saxutils import escape

TOKEN = os.environ["GITHUB_TOKEN"]
USERNAME = os.environ.get("GITHUB_REPOSITORY_OWNER", "Inineo")
OUT_PATH = "assets/analytics.svg"

QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    login
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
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

    contrib = user["contributionsCollection"]
    total_contrib = contrib["contributionCalendar"]["totalContributions"]
    total_commits = contrib["totalCommitContributions"]
    total_prs = contrib["totalPullRequestContributions"]
    total_issues = contrib["totalIssueContributions"]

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

    bar_x, bar_y, bar_w, bar_h = 430, 72, 330, 10
    bar_segments = []
    cur_x = bar_x
    for i, (name, (size, color)) in enumerate(top_langs):
        w = (bar_w - (cur_x - bar_x)) if i == len(top_langs) - 1 else round(bar_w * (size / total_bytes), 2)
        bar_segments.append(f'<rect x="{cur_x}" y="{bar_y}" width="{max(w, 0)}" height="{bar_h}" fill="{escape(color)}"/>')
        cur_x += w

    legend_items = []
    for idx, (name, (size, color)) in enumerate(top_langs):
        pct = size / total_bytes * 100
        col = idx % 2
        row = idx // 2
        lx = 430 + col * 170
        ly = 108 + row * 28
        legend_items.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="4.5" fill="{escape(color)}"/>'
            f'<text x="{lx + 16}" y="{ly}" class="label">{escape(name)} <tspan class="muted">{pct:.1f}%</tspan></text>'
        )

    stats = [
        ("Contributions", f"{total_contrib:,}"),
        ("Total Stars", f"{total_stars:,}"),
        ("Commits", f"{total_commits:,}"),
        ("Pull Requests", f"{total_prs:,}"),
        ("Issues", f"{total_issues:,}"),
        ("Public Repos", f"{total_repos:,}"),
    ]
    stat_items = []
    for idx, (label, val) in enumerate(stats):
        col = idx % 2
        row = idx // 2
        sx = 32 + col * 185
        sy = 84 + row * 42
        stat_items.append(
            f'<text x="{sx}" y="{sy}" class="muted">{escape(label)}</text>'
            f'<text x="{sx}" y="{sy + 18}" class="value">{escape(val)}</text>'
        )

    display_name = escape(user.get("name") or user["login"])
    return f"""<svg width="800" height="220" viewBox="0 0 800 220" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
    .title {{ font-size: 16px; font-weight: 600; fill: #58a6ff; }}
    .subtitle {{ font-size: 13px; font-weight: 600; fill: #c9d1d9; }}
    .label {{ font-size: 12px; fill: #c9d1d9; }}
    .muted {{ font-size: 11px; fill: #8b949e; }}
    .value {{ font-size: 15px; font-weight: 600; fill: #ffffff; }}
  </style>
  <rect x="0.5" y="0.5" width="799" height="219" rx="10" fill="#0d1117" stroke="#30363d"/>
  <text x="32" y="38" class="title">{display_name} (@{escape(user["login"])})</text>
  <line x1="32" y1="52" x2="768" y2="52" stroke="#21262d" stroke-width="1"/>
  {"".join(stat_items)}
  <line x1="400" y1="68" x2="400" y2="194" stroke="#21262d" stroke-width="1"/>
  <text x="430" y="38" class="subtitle">Top Languages</text>
  <clipPath id="barClip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5"/></clipPath>
  <g clip-path="url(#barClip)">{"".join(bar_segments)}</g>
  {"".join(legend_items)}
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
