#!/usr/bin/env python3

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from types import SimpleNamespace

# ─────────────────────────────────────────────────────────────────────────
# CONFIG — edit this block, re-run the script, commit the SVGs.
# ─────────────────────────────────────────────────────────────────────────

USERNAME = "ishankgupta95"
NAME = "Ishank Gupta"
ROLE = "Project Lead at Persistent"
# Typed by hand: the API only knows the age of the GitHub account.
EXPERIENCE = "10 years of software engineering experience"
FALLBACK_SINCE = datetime(2016, 1, 15, tzinfo=timezone.utc)
# `slugs` is a list because one shipped thing is not always one repo — dharmagya
# is an app and a website, and the row should read as the whole product.
BAYS = [
    {"label": "panchang", "slugs": ["ishankgupta95/panchang"],
     "stack": "TypeScript", "note": "Go · ephemeris core", "status": "npm"},
    {"label": "dharmagya", "stack": "React Native", "status": "app store",
     "slugs": ["ishankgupta95/dharmagya", "ishankgupta95/dharmagya-website"],
     "note": "ios · android · web"},
    {"label": "transmute", "slugs": ["ishankgupta95/transmute"],
     "stack": "WebAssembly", "note": "browser only", "status": "live"},
    {"label": "onstage", "slugs": ["ishankgupta95/OnStage"],
     "stack": "Canvas", "note": "store assets", "status": "live"},
    {"label": "pc vitals", "slugs": ["ishankgupta95/PCVitals"],
     "stack": "C#", "note": "windows taskbar", "status": "live"},
]

# The npm package kept its name when the GitHub repo was renamed to `panchang`.
NPM_PACKAGES = ["panchang-ts"]

# Devotional texts stored as TypeScript: content, not code, and big enough to
# drown out everything else in the language mix.
CONTENT_REPOS = {"ishankgupta95/hindu-devotional-texts"}

# Commits authored from an email GitHub cannot link back to the account are
# invisible to an author-filtered history. Anything here counts as ours.
# `ishank195` is a typo that git config carried for years across several repos —
# adding the address to the GitHub account would fix attribution at the source.
AUTHOR_EMAILS = {"ishank1995@gmail.com", "ishank195@gmail.com"}

CHIP_COLORS = {
    "TypeScript": "#3178c6", "JavaScript": "#f1e05a", "Go": "#00add8",
    "Rust": "#dea584", "Python": "#3572a5", "Java": "#b07219",
    "Kotlin": "#a97bff", "Swift": "#f05138", "Objective-C": "#438eff",
    "C": "#555555", "C++": "#f34b7d", "C#": "#178600", "Ruby": "#701516",
    "PHP": "#4f5d95", "Dart": "#00b4ab", "Shell": "#89e051",
    "HTML": "#e34c26", "CSS": "#563d7c", "SCSS": "#c6538c",
    "Makefile": "#427819", "Dockerfile": "#384d54", "Vue": "#41b883",
    "React Native": "#61dafb", "WebAssembly": "#654ff0",
    "Next.js": "#8b8b8b", "Canvas": "#e0a03a",
}


def chip_color(name):
    if name in CHIP_COLORS:
        return CHIP_COLORS[name]
    return f"hsl({sum(ord(c) * 7 for c in name) % 360}, 52%, 56%)"

# ─────────────────────────────────────────────────────────────────────────
# Layout — totals, a trend line and a language bar, for desktop and phone.
# ─────────────────────────────────────────────────────────────────────────

FONT = ("-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',"
        "Helvetica,Arial,sans-serif")

LEGEND_GAP = 28


def layout(**spec):
    g = SimpleNamespace(**spec)
    g.legend_w = (g.col_w - LEGEND_GAP) / 2
    return g


# Keyed by filename suffix. The README picks one by viewport width: scaled down
# to a phone, the desktop panel's captions shrink to about 5px.
LAYOUTS = {
    "": layout(
        w=840, h=308, pad=36, text=13, stacked=False,
        name_size=22, name_y=50, role_y=72, exp_y=50,
        total_cols=4, total_row=0, totals_y=132,
        col_w=360, trend_y=196, langs_y=196, legend_row=20),
    "_mobile": layout(
        w=400, h=560, pad=24, text=14, stacked=True,
        name_size=24, name_y=50, role_y=75, exp_y=96,
        total_cols=2, total_row=78, totals_y=156,
        col_w=352, trend_y=304, langs_y=430, legend_row=24),
}

THEMES = {
    "dark": {
        "bg": "#0d1117", "edge": "#262c36", "fg": "#f0f3f6", "dim": "#8d96a0",
        "faint": "#4b535d", "accent": "#4fc3d9",
    },
    "light": {
        "bg": "#ffffff", "edge": "#d8dee4", "fg": "#1f2328", "dim": "#59636e",
        "faint": "#afb8c1", "accent": "#0d7d92",
    },
}

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".loc_cache.json")

# Bumping this re-walks every repo from its root once, repo by repo, and replaces
# the cached totals. Bump it whenever a bug could have left the counts wrong:
#   v2 — the old walk banked a head even when the API cut it short, so anything
#        counted before it may be missing the commits that walk never reached.
#   v3 — attribution ran through GitHub's author filter, which sees only commits
#        whose email is linked to the account. That silently dropped ~82% of the
#        work in repos where *some* commits were linked and most were not.
CACHE_VERSION = 3
HERE = os.path.dirname(os.path.abspath(__file__))
API = "https://api.github.com/graphql"


# ─────────────────────────────────────────────────────────────────────────
# GitHub API
# ─────────────────────────────────────────────────────────────────────────

def _post(query, variables, token):
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(
        API, data=body,
        headers={"Authorization": f"bearer {token}",
                 "Content-Type": "application/json",
                 "User-Agent": USERNAME},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        payload = json.loads(r.read())
    if "errors" in payload:
        raise RuntimeError(payload["errors"])
    return payload["data"]


def _get(path):
    req = urllib.request.Request(
        f"https://api.github.com{path}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": USERNAME},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


USER_QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    id
    createdAt
    repositories(ownerAffiliations: OWNER, isFork: false, first: 100, after: $cursor) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        id
        nameWithOwner
        defaultBranchRef { name }
        languages(first: 12, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""

# No `author:` filter. It only matches commits GitHub has linked to the account,
# and most of these were authored from an address that never was — see
# AUTHOR_EMAILS. Attribution happens in `_own_commit` instead.
HISTORY_QUERY = """
query($owner: String!, $name: String!, $branch: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    ref(qualifiedName: $branch) {
      target {
        ... on Commit {
          history(first: 100, after: $cursor) {
            pageInfo { hasNextPage endCursor }
            nodes {
              oid additions deletions
              author { email user { login } }
            }
          }
        }
      }
    }
  }
}
"""

CONTRIB_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      restrictedContributionsCount
    }
  }
}
"""


def fetch_authenticated(token):
    repos, cursor = [], None
    created_at = None
    repo_total = 0

    while True:
        data = _post(USER_QUERY, {"login": USERNAME, "cursor": cursor}, token)["user"]
        created_at = data["createdAt"]
        block = data["repositories"]
        repo_total = block["totalCount"]
        repos.extend(block["nodes"])
        if not block["pageInfo"]["hasNextPage"]:
            break
        cursor = block["pageInfo"]["endCursor"]

    now = datetime.now(timezone.utc)

    commits = 0
    for year in range(int(created_at[:4]), now.year + 1):
        frm = f"{year}-01-01T00:00:00Z"
        to = f"{year}-12-31T23:59:59Z" if year < now.year else now.strftime("%Y-%m-%dT%H:%M:%SZ")
        c = _post(CONTRIB_QUERY, {"login": USERNAME, "from": frm, "to": to}, token)
        c = c["user"]["contributionsCollection"]
        commits += c["totalCommitContributions"] + c["restrictedContributionsCount"]

    additions, deletions = fetch_loc(
        repos, token, listing_complete=bool(repos) and len(repos) == repo_total)

    return {
        "repos": repo_total, "commits": commits,
        "additions": additions, "deletions": deletions,
        "created_at": created_at,
    }


def _own_commit(node):
    """Is this commit ours? Used only on owned, non-fork repos.

    A commit GitHub could not link to any account (stray `user.email` on some
    old machine) is ours by elimination; one linked to somebody else is not.
    """
    author = node.get("author") or {}
    if (author.get("email") or "").lower() in AUTHOR_EMAILS:
        return True
    login = ((author.get("user") or {}).get("login") or "").lower()
    return login in ("", USERNAME.lower())


def _walk_history(owner, name, branch, token, seen_head):
    """Walk a branch newest-first, stopping at `seen_head`.

    Returns (additions, deletions, tip, counted, matched, complete, emails).
    `complete` is False when the API cut the walk short — the caller has to
    throw that result away rather than bank a head it never earned.
    """
    add = dele = counted = 0
    tip, cursor, emails = None, None, set()

    while True:
        try:
            data = _post(HISTORY_QUERY, {
                "owner": owner, "name": name, "branch": branch, "cursor": cursor,
            }, token)
        except (urllib.error.HTTPError, RuntimeError) as exc:
            print(f"  ! {owner}/{name}: {exc}", file=sys.stderr)
            return add, dele, tip, counted, False, False, emails

        target = (data.get("repository") or {}).get("ref") or {}
        history = (target.get("target") or {}).get("history")
        if not history:
            return add, dele, tip, counted, False, False, emails

        for node in history["nodes"]:
            if node["oid"] == seen_head:
                return add, dele, tip, counted, True, True, emails
            if tip is None:
                tip = node["oid"]
            if not _own_commit(node):
                continue
            emails.add((node.get("author") or {}).get("email") or "?")
            add += node["additions"]
            dele += node["deletions"]
            counted += 1

        if not history["pageInfo"]["hasNextPage"]:
            return add, dele, tip, counted, False, True, emails
        cursor = history["pageInfo"]["endCursor"]


def fetch_loc(repos, token, listing_complete=False):
    cache = load_cache()
    owned = {repo["nameWithOwner"] for repo in repos}
    live = {repo.get("id"): repo["nameWithOwner"] for repo in repos if repo.get("id")}

    # A rename keeps the repo's node id, so the accumulated counts can follow it
    # across instead of restarting from an empty entry.
    for was, entry in list(cache.items()):
        now = live.get(entry.get("id"))
        if now and now != was and now not in cache:
            print(f"  ~ {was} was renamed to {now}", file=sys.stderr)
            cache[now] = cache.pop(was)

    # Whatever is left over is a rename this cache was too old to follow, or a
    # repo that is gone. Keeping it double-counts lines against the new name.
    if listing_complete:
        for stale in sorted(set(cache) - owned):
            print(f"  - dropping stale cache entry {stale}", file=sys.stderr)
            del cache[stale]

    for repo in repos:
        branch_ref = repo.get("defaultBranchRef")
        if not branch_ref:
            continue
        name = repo["nameWithOwner"]
        owner, repo_name = name.split("/", 1)
        branch = branch_ref["name"]
        entry = cache.get(name) or {"head": None, "additions": 0, "deletions": 0}
        rebuilding = entry.get("v") != CACHE_VERSION
        # Start from the root, so the walk below replaces the total rather than
        # topping up one this repo's entry may never have counted in full.
        seen_head = None if rebuilding else entry.get("head")
        if rebuilding and entry.get("head"):
            print(f"  ~ {name}: recounting from the root", file=sys.stderr)

        add, dele, tip, _, matched, complete, emails = _walk_history(
            owner, repo_name, branch, token, seen_head)

        strays = {e for e in emails if e and e not in AUTHOR_EMAILS} - {"?"}
        if strays:
            print(f"  ~ {name}: counted commits from unlinked "
                  f"{', '.join(sorted(strays))} — add to AUTHOR_EMAILS if yours",
                  file=sys.stderr)

        if not complete:
            # Bank nothing: a head saved here would hide every commit the walk
            # never reached, permanently, from the next run onwards.
            print(f"  ! {name}: partial history walk, keeping the previous counts",
                  file=sys.stderr)
            additions = entry["additions"]
            deletions = entry["deletions"]
            head, version = entry.get("head"), entry.get("v")
        elif matched:
            additions = entry["additions"] + add
            deletions = entry["deletions"] + dele
            head, version = tip or seen_head, CACHE_VERSION
        else:
            # Reached the root without meeting the cached head — new repo, or one
            # that was rebased or force-pushed. This walk *is* the whole total.
            additions, deletions, head = add, dele, tip
            version = CACHE_VERSION

        cache[name] = {
            "id": repo.get("id") or entry.get("id"),
            "v": version,
            "head": head,
            "additions": additions,
            "deletions": deletions,
            "languages": {e["node"]["name"]: e["size"]
                          for e in (repo.get("languages") or {}).get("edges") or []}
                         or entry.get("languages", {}),
        }

    with open(CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=1, sort_keys=True)
    return (sum(v["additions"] for v in cache.values()),
            sum(v["deletions"] for v in cache.values()))


def npm_releases(package):
    req = urllib.request.Request(
        f"https://registry.npmjs.org/{package}",
        headers={"Accept": "application/vnd.npm.install-v1+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        versions = json.loads(r.read())["versions"]
    return sum("-" not in version for version in versions)  # skip prereleases


def fetch_npm(packages):
    daily, releases = {}, 0
    for package in packages:
        req = urllib.request.Request(
            f"https://api.npmjs.org/downloads/range/last-year/{package}",
            headers={"Accept": "application/json", "User-Agent": USERNAME})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                points = json.loads(r.read()).get("downloads", [])
        except Exception as exc:
            print(f"  ! npm downloads for {package}: {exc}", file=sys.stderr)
            continue
        for point in points:
            daily[point["day"]] = daily.get(point["day"], 0) + point["downloads"]

    try:
        releases = sum(npm_releases(package) for package in packages)
    except Exception as exc:
        print(f"  ! npm releases: {exc}", file=sys.stderr)

    series = sorted(daily.items())
    starts = range(0, max(len(series) - 6, 0), 7)
    weeks = [sum(v for _, v in series[i:i + 7]) for i in starts]

    first = next((i for i, v in enumerate(weeks) if v), 0)
    return {"weeks": weeks[first:], "total": sum(daily.values()),
            "releases": releases}


def fetch_public():
    """Best-effort public counts when no token is available."""
    user = _get(f"/users/{USERNAME}")
    names, page = [], 1
    while True:
        batch = _get(f"/users/{USERNAME}/repos?per_page=100&page={page}&type=owner")
        if not batch:
            break
        names += [r["full_name"] for r in batch if not r["fork"]]
        if len(batch) < 100:
            break
        page += 1
    cache = load_cache()
    for name in names:
        try:
            langs = _get(f"/repos/{name}/languages")
        except Exception as exc:
            print(f"  ! languages for {name}: {exc}", file=sys.stderr)
            continue
        if langs:
            cache.setdefault(name, {"head": None, "additions": 0, "deletions": 0})
            cache[name]["languages"] = langs
    with open(CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=1, sort_keys=True)

    return {
        "repos": user["public_repos"], "commits": 0,
        "additions": sum(v["additions"] for v in cache.values()),
        "deletions": sum(v["deletions"] for v in cache.values()),
        "created_at": user["created_at"],
    }


# ───────────────────────────────────────────────────────────────────────
# Fallbacks — where readings come from when the API can't answer.
# ───────────────────────────────────────────────────────────────────────

STALE_OK = ("commits", "additions", "deletions", "npm_weeks", "npm_total",
            "npm_releases")


def previous_readings():
    try:
        with open(os.path.join(HERE, "dark_mode.svg")) as f:
            svg = f.read()
    except OSError:
        return None
    found = re.search(r"<!--readings (\{.*?\}) -->", svg, re.S)
    if found:
        return json.loads(found.group(1))
    legacy = re.search(r"<!--stats (\{.*?\}) -->", svg, re.S)
    return json.loads(legacy.group(1)) if legacy else None


def backfill(readings, prev):
    for key in STALE_OK:
        if not readings.get(key) and prev.get(key):
            readings[key] = prev[key]
    return readings


def normalize(readings):
    now = datetime.now(timezone.utc)
    uptime = now - FALLBACK_SINCE
    defaults = {
        "langs": [], "lang_other": 0, "attributed": 0,
        "npm_weeks": [], "npm_total": 0, "npm_releases": 0,
        "npm_packages": NPM_PACKAGES, "shipped": len(BAYS),
        "uptime_y": uptime.days // 365, "uptime_d": uptime.days % 365,
        "repos": 0, "commits": 0, "additions": 0, "deletions": 0,
        "stamp": now.strftime("%Y-%m-%d %H:%M UTC"),
    }
    for key, value in defaults.items():
        readings.setdefault(key, value)
    if not readings.get("bays"):
        readings.update(cache_readings())
    return readings


# ─────────────────────────────────────────────────────────────────────────
# DERIVE — turn raw API data into the numbers actually printed on the panel.
# ─────────────────────────────────────────────────────────────────────────

def load_cache():
    try:
        with open(CACHE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def cache_readings():
    cache = load_cache()
    langs, lang_other, attributed = language_lines(cache)
    code_langs, code_other = language_code(cache)
    return {
        "code_langs": code_langs, "code_other": code_other,
        "langs": langs, "lang_other": lang_other, "attributed": attributed,
        "bays": [{
            "label": bay["label"], "note": bay["note"], "stack": bay["stack"],
            "status": bay["status"],
            "loc": sum(cache.get(slug, {}).get("additions", 0)
                       for slug in bay["slugs"]),
        } for bay in BAYS],
    }


def language_code(cache, top=5):
    """Bytes of code by language, as GitHub measures them: no JSON, no generated
    files. Lines can't say this, since a repo's lines include its test data."""
    sizes = {}
    for repo, entry in cache.items():
        if repo not in CONTENT_REPOS:
            for name, size in (entry.get("languages") or {}).items():
                sizes[name] = sizes.get(name, 0) + size
    ranked = sorted(sizes.items(), key=lambda kv: -kv[1])
    return [list(kv) for kv in ranked[:top]], sum(v for _, v in ranked[top:])


def language_lines(cache, top=5):
    totals = {}
    attributed = 0
    for entry in cache.values():
        added = entry.get("additions", 0)
        sizes = entry.get("languages") or {}
        total_bytes = sum(sizes.values())
        if not added or not total_bytes:
            continue
        attributed += added
        for name, size in sizes.items():
            totals[name] = totals.get(name, 0) + added * size / total_bytes

    ranked = sorted(totals.items(), key=lambda kv: -kv[1])
    head = [[name, round(v)] for name, v in ranked[:top]]
    other = round(sum(v for _, v in ranked[top:]))
    return head, other, attributed


def derive(raw):
    now = datetime.now(timezone.utc)

    since = datetime.fromisoformat(
        (raw.get("created_at") or FALLBACK_SINCE.isoformat()).replace("Z", "+00:00"))
    uptime = now - since

    npm = raw.get("npm") or {}

    readings = {
        "npm_weeks": npm.get("weeks", []), "npm_total": npm.get("total", 0),
        "npm_releases": npm.get("releases", 0),
        "npm_packages": NPM_PACKAGES,
        "shipped": len(BAYS),
        "uptime_y": uptime.days // 365, "uptime_d": uptime.days % 365,
        "repos": raw["repos"], "commits": raw["commits"],
        "additions": raw["additions"], "deletions": raw["deletions"],
        "stamp": now.strftime("%Y-%m-%d %H:%M UTC"),
    }
    readings.update(cache_readings())
    return readings


# ─────────────────────────────────────────────────────────────────────────
# SVG primitives
# ─────────────────────────────────────────────────────────────────────────

def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def txt(x, y, s, size=11, fill="fg", anchor="start", weight=400, track=0, opacity=None):
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    t = f' letter-spacing="{track}"' if track else ""
    w = f' font-weight="{weight}"' if weight != 400 else ""
    o = f' opacity="{opacity}"' if opacity is not None else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" '
            f'class="{fill}"{a}{t}{w}{o}>{esc(s)}</text>')


def comma(n):
    return f"{n:,}"


def short(n):
    """3452460 -> '3.5M', 28140 -> '28.1k'; four digits and under stay exact."""
    if n >= 999_950:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n / 1000:.1f}k"
    return comma(n)


# ─────────────────────────────────────────────────────────────────────────
# Panel sections — each takes the layout `g`, so one set of drawing code
# serves both the desktop panel and the phone one.
# ─────────────────────────────────────────────────────────────────────────

def draw_header(r, t, g):
    out = [txt(g.pad, g.name_y, NAME, size=g.name_size, weight=600),
           txt(g.pad, g.role_y, ROLE, size=g.text, fill="f-dim")]
    if g.stacked:
        out.append(txt(g.pad, g.exp_y, EXPERIENCE, size=g.text, fill="f-dim"))
    else:
        out.append(txt(g.w - g.pad, g.exp_y, EXPERIENCE, size=g.text,
                       fill="f-dim", anchor="end"))
    return out


def totals(r):
    """(reading, caption) pairs. Each only grows, so a quiet month never reads
    as decline. No line count: most of those lines are generated test data."""
    return [
        (short(r["commits"]), "commits"),
        (short(r["npm_total"]), "npm installs a year"),
        (short(r["npm_releases"]), "npm releases"),
        (short(r["shipped"]), "projects shipped"),
    ]


def draw_totals(r, t, g):
    out = []
    width = (g.w - 2 * g.pad) / g.total_cols
    for i, (value, caption) in enumerate(totals(r)):
        x = g.pad + (i % g.total_cols) * width
        y = g.totals_y + (i // g.total_cols) * g.total_row
        out.append(txt(x, y, value, size=34, weight=600, track=-0.8))
        out.append(txt(x, y + 23, caption, size=g.text, fill="f-dim"))
    return out


def draw_trend(r, t, g):
    """Weekly npm installs as a single line with a soft fill under it."""
    x0, x1, y = g.pad, g.pad + g.col_w, g.trend_y
    weeks = r["npm_weeks"]
    out = [txt(x0, y, "npm installs per week", size=g.text, fill="f-dim")]
    if len(weeks) < 2:
        out.append(txt(x0, y + 44, "No data yet", size=g.text, fill="f-dim"))
        return out

    out.append(txt(x1, y, comma(weeks[-1]), size=g.text, weight=600, anchor="end"))
    top, bottom = y + 20, y + 80
    peak = max(max(weeks), 1)
    step = (x1 - x0) / (len(weeks) - 1)
    points = [(x0 + i * step, bottom - (bottom - top) * v / peak)
              for i, v in enumerate(weeks)]
    line = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
    out.append(f'<polygon points="{x0},{bottom} {line} {x1:.1f},{bottom}" '
               f'class="f-accent" opacity="0.12"/>')
    out.append(f'<polyline points="{line}" fill="none" stroke="{t["accent"]}" '
               f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
    ex, ey = points[-1]
    out.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="3.5" class="f-accent"/>')
    return out


def percent(value, total):
    share = 100 * value / total
    return "<1%" if share < 1 else f"{share:.0f}%"


def draw_langs(r, t, g):
    """Slim stacked bar of code by language, legend in two columns."""
    x0, x1, y = g.w - g.pad - g.col_w, g.w - g.pad, g.langs_y
    out = [txt(x0, y, "Languages", size=g.text, fill="f-dim")]

    entries = [(name, value, chip_color(name)) for name, value in r["code_langs"]]
    if r["code_other"]:
        entries.append(("Other", r["code_other"], t["faint"]))
    total = sum(value for _, value, _ in entries)
    if not total:
        out.append(txt(x0, y + 44, "No data yet", size=g.text, fill="f-dim"))
        return out

    bar_y = y + 14
    out.append(f'<clipPath id="langbar"><rect x="{x0}" y="{bar_y}" '
               f'width="{x1 - x0}" height="6" rx="3"/></clipPath>')
    out.append('<g clip-path="url(#langbar)">')
    x = float(x0)
    for _, value, color in entries:
        w = (x1 - x0) * value / total
        out.append(f'<rect x="{x:.1f}" y="{bar_y}" width="{w + 0.5:.1f}" '
                   f'height="6" fill="{color}"/>')
        x += w
    out.append('</g>')

    rows = (len(entries) + 1) // 2
    for i, (name, value, color) in enumerate(entries):
        lx = x0 + (i // rows) * (g.legend_w + LEGEND_GAP)
        ly = y + 42 + (i % rows) * g.legend_row
        out.append(f'<circle cx="{lx + 4}" cy="{ly - 4.5}" r="4" fill="{color}"/>')
        out.append(txt(lx + 16, ly, name, size=g.text))
        out.append(txt(lx + g.legend_w, ly, percent(value, total), size=g.text,
                       fill="f-dim", anchor="end"))
    return out


def advance(text, size):
    """Slightly generous width estimate: these sans faces average about 0.5em."""
    return len(text) * size * 0.55


def check_fit(r):
    problems = []

    cache = load_cache()
    for bay in BAYS:
        for slug in bay["slugs"]:
            if slug not in cache:
                problems.append(f"no cache entry for {slug!r} — renamed, or "
                                f"deleted? the row would silently undercount")

    for suffix, g in LAYOUTS.items():
        where = suffix.strip("_") or "desktop"
        header = g.w - 2 * g.pad if g.stacked else g.w / 2 - g.pad
        for text, size in ((NAME, g.name_size), (ROLE, g.text), (EXPERIENCE, g.text)):
            if advance(text, size) > header:
                problems.append(f"{where}: header text is too long: {text!r}")
        width = (g.w - 2 * g.pad) / g.total_cols
        for value, caption in totals(r):
            if max(advance(value, 34), advance(caption, g.text)) > width - 8:
                problems.append(f"{where}: total overruns its column: "
                                f"{value!r} {caption!r}")
        for name, _ in r["code_langs"]:
            if 16 + advance(name, g.text) + advance("<1%", g.text) > g.legend_w:
                problems.append(f"{where}: language overruns its column: {name!r}")

    if problems:
        for problem in problems:
            print(f"  ! {problem}", file=sys.stderr)
        raise SystemExit("Panel content overflows; shorten the values above.")


def render(theme_name, r, layout=""):
    t, g = THEMES[theme_name], LAYOUTS[layout]
    body = []
    body += draw_header(r, t, g)
    body += draw_totals(r, t, g)
    body += draw_trend(r, t, g)
    body += draw_langs(r, t, g)

    fills = "\n".join(f".f-{k} {{fill: {v};}}" for k, v in t.items())

    return f"""<?xml version='1.0' encoding='UTF-8'?>
<svg xmlns="http://www.w3.org/2000/svg" width="{g.w}" height="{g.h}"
     viewBox="0 0 {g.w} {g.h}" font-family="{FONT}" role="img"
     aria-label="{esc(NAME)} — GitHub activity readout">
<title>{esc(NAME)} — GitHub activity readout</title>
<style>
text {{fill: {t['fg']};}}
{fills}
</style>
<rect x="0.5" y="0.5" width="{g.w - 1}" height="{g.h - 1}" rx="12" class="f-bg" stroke="{t['edge']}"/>
{chr(10).join(body)}
<!--readings {json.dumps(r, sort_keys=True)} -->
</svg>
"""


def main():
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("ACCESS_TOKEN")
    prev = previous_readings()
    npm = fetch_npm(NPM_PACKAGES)
    failure = None
    try:
        if token:
            raw = fetch_authenticated(token)
        else:
            print("No GITHUB_TOKEN set — public counts only; commit history "
                  "and the activity trace will carry over.", file=sys.stderr)
            raw = fetch_public()
        raw["npm"] = npm
        readings = derive(raw)
        if prev:
            readings = backfill(readings, prev)
    except Exception as exc:
        failure = exc
        print(f"Fetch failed ({exc}); reusing last known readings.", file=sys.stderr)
        readings = prev
        if readings is None:
            raise SystemExit("No cached readings in dark_mode.svg to fall back on.")
        readings.update(cache_readings())

    readings = normalize(readings)
    check_fit(readings)

    for theme in THEMES:
        for suffix in LAYOUTS:
            path = os.path.join(HERE, f"{theme}_mode{suffix}.svg")
            with open(path, "w") as f:
                f.write(render(theme, readings, suffix))
            print(f"wrote {path}")

    # Exit non-zero so the workflow goes red. Exiting clean here once hid two
    # months of failed fetches, until GitHub disabled the schedule as inactive.
    if failure is not None:
        hint = (" — PROFILE_TOKEN has expired or been revoked"
                if getattr(failure, "code", None) == 401 else "")
        raise SystemExit(f"Stats were not refreshed: {failure}{hint}")


if __name__ == "__main__":
    main()
