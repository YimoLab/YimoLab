#!/usr/bin/env python3
"""Generate the three telemetry SVGs from GitHub's own GraphQL API."""

import json
import os
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

LOGIN = os.environ.get("GITHUB_LOGIN", "YimoLab")
TOKEN = os.environ["GITHUB_TOKEN"]
OUT = os.environ.get("OUT_DIR", "dist")

API = "https://api.github.com/graphql"
BG = "F5F8FB"
INK = "0A1A2B"
MUTED = "334E68"
BLUE = "0B63F6"
BLUES = ["0B63F6", "3D82F8", "6BA2FA", "99C2FC", "C7E1FE", "E5F0FD"]
HEAT = ["EBF2F9", "D3E2F2", "B7CEE8", "7FA8DC", BLUE]
FONT = (
    "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,"
    "'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Noto Sans CJK SC',sans-serif"
)

TEXT = {
    "zh": {
        "stats_title": "GITHUB / 遥测",
        "contributions": "贡献",
        "followers": "关注者",
        "repositories": "仓库",
        "stars": "星标",
        "since": "始于 {year} · 仅 GitHub 侧",
        "langs_title": "主要语言",
        "no_repos": "暂无公开仓库",
        "graph_title": "贡献活跃度 · 近 365 天",
        "less": "少",
        "more": "多",
    },
    "en": {
        "stats_title": "GITHUB / TELEMETRY",
        "contributions": "CONTRIBUTIONS",
        "followers": "FOLLOWERS",
        "repositories": "REPOSITORIES",
        "stars": "STARS",
        "since": "SINCE {year} · GITHUB-SIDE ONLY",
        "langs_title": "TOP LANGUAGES",
        "no_repos": "No public repositories yet",
        "graph_title": "CONTRIBUTION ACTIVITY · LAST 365 DAYS",
        "less": "LESS",
        "more": "MORE",
    },
}


def gql(query, variables):
    req = urllib.request.Request(
        API,
        data=json.dumps({"query": query, "variables": variables}).encode("utf-8"),
        headers={
            "Authorization": "bearer " + TOKEN,
            "Content-Type": "application/json",
            "User-Agent": "telemetry-generator",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        body = json.load(response)
    if body.get("errors"):
        raise RuntimeError(json.dumps(body["errors"], ensure_ascii=False))
    return body["data"]


def iso(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def collect_days():
    user = gql(
        "query($login: String!) { user(login: $login) { createdAt } }",
        {"login": LOGIN},
    )["user"]
    created = datetime.strptime(user["createdAt"], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc
    )
    now = datetime.now(timezone.utc)

    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionsCalendar: contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }
    """
    days = []
    total = 0
    for year in range(created.year, now.year + 1):
        start = max(datetime(year, 1, 1, tzinfo=timezone.utc), created)
        end = (
            datetime(year + 1, 1, 1, tzinfo=timezone.utc)
            if year < now.year
            else now
        )
        data = gql(query, {"login": LOGIN, "from": iso(start), "to": iso(end)})
        calendar = (data["user"] or {}).get("contributionsCollection") or {}
        calendar = calendar.get("contributionsCalendar") or {}
        total += calendar.get("totalContributions", 0)
        for week in calendar.get("weeks", []):
            for day in week["contributionDays"]:
                days.append((day["date"], day["contributionCount"]))
    return total, days, created.year


def collect_profile():
    query = """
    query($login: String!, $cursor: String) {
      user(login: $login) {
        followers { totalCount }
        repositories(first: 100, after: $cursor, ownerAffiliations: [OWNER],
                     orderBy: {field: NAME, direction: ASC}) {
          pageInfo { hasNextPage endCursor }
          nodes {
            primaryLanguage { name color }
            stargazerCount
            isFork
          }
        }
      }
    }
    """
    languages = Counter()
    followers = 0
    repos = 0
    stars = 0
    cursor = None
    while True:
        data = gql(query, {"login": LOGIN, "cursor": cursor})["user"]
        followers = data["followers"]["totalCount"]
        result = data["repositories"]
        for repo in result["nodes"]:
            if repo["isFork"]:
                continue
            repos += 1
            stars += repo["stargazerCount"]
            lang = (repo["primaryLanguage"] or {}).get("name")
            if lang:
                languages[lang] += 1
        if not result["pageInfo"]["hasNextPage"]:
            break
        cursor = result["pageInfo"]["endCursor"]
    return followers, repos, stars, languages


def streaks(days):
    active = {datetime.strptime(date, "%Y-%m-%d").date() for date, count in days if count}
    today = datetime.now(timezone.utc).date()
    cursor = today if today in active else today - timedelta(days=1)
    current = 0
    while cursor in active:
        current += 1
        cursor -= timedelta(days=1)

    longest = 0
    run = 0
    previous = None
    for day in sorted(active):
        run = run + 1 if previous and (day - previous).days == 1 else 1
        longest = max(longest, run)
        previous = day
    return current, longest


def svg(body, width, height):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img">'
        f'<rect width="{width}" height="{height}" rx="12" fill="#{BG}"/>{body}</svg>'
    )


def text(x, y, content, size=13, fill=MUTED, weight=400, anchor="start", extra=""):
    return (
        f'<text x="{x}" y="{y}" fill="#{fill}" font-family="{FONT}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}" {extra}>{content}</text>'
    )


def stats_svg(total, followers, repos, stars, since, lang):
    t = TEXT[lang]
    metrics = [
        (t["contributions"], total),
        (t["followers"], followers),
        (t["repositories"], repos),
        (t["stars"], stars),
    ]
    parts = [
        text(20, 30, t["stats_title"], 12, BLUE, 700, extra='letter-spacing="1.4"'),
        '<line x1="20" y1="42" x2="376" y2="42" stroke="#D3E2F2"/>',
    ]
    for index, (label, value) in enumerate(metrics):
        x = 20 + index * 89
        parts.append(text(x, 110, str(value), 32, INK, 700))
        parts.append(text(x, 132, label, 9, MUTED, 600, extra='letter-spacing="0.4"'))
    parts.append(text(20, 160, t["since"].format(year=since), 10, MUTED))
    return svg("".join(parts), 396, 178)


def langs_svg(languages, lang):
    t = TEXT[lang]
    top = languages.most_common(6)
    maximum = top[0][1] if top else 1
    parts = [
        text(20, 30, t["langs_title"], 12, BLUE, 700, extra='letter-spacing="1.4"'),
        '<line x1="20" y1="42" x2="376" y2="42" stroke="#D3E2F2"/>',
    ]
    if not top:
        parts.append(text(20, 90, t["no_repos"], 13, MUTED))
    for index, (name, count) in enumerate(top):
        y = 62 + index * 19
        parts.append(text(20, y + 9, name, 11, INK, 600))
        parts.append(
            f'<rect x="118" y="{y}" width="210" height="11" rx="3" fill="#E5F0FD"/>'
        )
        parts.append(
            f'<rect x="118" y="{y}" width="{max(6, 210 * count / maximum):.1f}" '
            f'height="11" rx="3" fill="#{BLUES[index % len(BLUES)]}"/>'
        )
        parts.append(text(376, y + 9, str(count), 11, MUTED, 600, "end"))
    return svg("".join(parts), 396, 178)


def graph_svg(days, lang):
    t = TEXT[lang]
    by_date = {date: count for date, count in days}
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=364)
    cell, gap, left, top = 13, 3, 34, 26
    parts = [
        text(34, 18, t["graph_title"], 11, BLUE, 700,
             extra='letter-spacing="1.2"'),
    ]
    for week in range(53):
        for weekday in range(7):
            day = start + timedelta(days=week * 7 + weekday)
            if day > end:
                continue
            level = min(4, by_date.get(day.isoformat(), 0))
            x = left + week * (cell + gap)
            y = top + weekday * (cell + gap)
            parts.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3" '
                f'fill="#{HEAT[level]}"/>'
            )
    parts.append(text(34, 146, t["less"], 10, MUTED))
    for index, color in enumerate(HEAT):
        parts.append(
            f'<rect x="{62 + index * 16}" y="136" width="11" height="11" rx="3" '
            f'fill="#{color}"/>'
        )
    parts.append(text(150, 146, t["more"], 10, MUTED))
    return svg("".join(parts), 860, 162)


def main():
    os.makedirs(OUT, exist_ok=True)
    total, days, since = collect_days()
    followers, repos, stars, languages = collect_profile()

    for lang in ("zh", "en"):
        files = {
            f"stats-{lang}.svg": stats_svg(total, followers, repos, stars, since, lang),
            f"langs-{lang}.svg": langs_svg(languages, lang),
            f"graph-{lang}.svg": graph_svg(days, lang),
        }
        for name, content in files.items():
            path = os.path.join(OUT, name)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(content)
            print(f"wrote {path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        import traceback
        print("Telemetry generation failed:", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)
