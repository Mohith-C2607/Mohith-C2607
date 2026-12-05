#!/usr/bin/env python3
"""
render.py - animated SVG profile cards for github.com/Mohith-C2607

    pip install fonttools pillow
    GITHUB_TOKEN=... python profile/render.py          # live data  -> profile/cards/*.svg + README.md
    STATIC=1 python profile/render.py                  # final animation frame, no motion
    CARDS_DIR=/tmp/out python profile/render.py        # write the cards somewhere else

Environment
    GITHUB_TOKEN   GraphQL token (the Action passes the built-in one). Without it, or if the API is
                   unreachable, every affected card is drawn from deterministic SAMPLE data and says so.
    STATIC=1       render the final frame of every animation and emit no animation at all
    CARDS_DIR      output directory (default profile/cards)
    RENDER_DATE    YYYY-MM-DD, pin "today" for reproducible output

Rank formula (GitHub Stats card)   score = 100 * sum(weight_i * min(1, ln(1+v_i) / ln(1+target_i)))
    commits 0.30 (target 1500) | pull requests 0.20 (150) | stars 0.20 (200)
    issues 0.10 (100) | followers 0.10 (100) | public repos 0.10 (50)
    S >= 90 | A+ >= 78 | A >= 65 | A- >= 52 | B+ >= 38 | B below.  Missing metrics count as 0 and the
    card says "partial" when any metric is unavailable.

Trophy thresholds (bronze / silver / gold)
    commits 100/500/1500 | stars 5/25/100 | pull requests 5/25/100 | public repos 5/15/30
    followers 5/25/100 | issues 5/20/50 | account age 1/3/5 years.  Below bronze = "locked".
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import io
import json
import math
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from fontTools import subset as ft_subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent
OUT = Path(os.environ.get("CARDS_DIR") or ROOT / "cards")
STATIC = os.environ.get("STATIC", "") == "1"
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
TODAY = dt.date.fromisoformat(os.environ["RENDER_DATE"]) if os.environ.get("RENDER_DATE") else dt.date.today()

# --------------------------------------------------------------------------- profile (confirmed details only)
USER = "Mohith-C2607"
PROFILE = dict(
    name="Mohith C",
    year="3rd Year",
    college="Sri Krishna College of Technology",
    location="Coimbatore, India",
    roles=["AI/ML Developer", "Software Developer", "Python Developer", "Java Developer"],
    interests="AI  ·  ML  ·  Software Development  ·  Data Engineering  ·  DSA",
    status="building",
)
LINKS = {  # only verified destinations are rendered
    "github": ("GitHub", f"https://github.com/{USER}", "github"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com/in/mohith-c-981309326", "linkedin"),
    "leetcode": ("LeetCode", "https://leetcode.com/u/Mohith-c/", "leetcode"),
}
PLATFORMS = [  # competitive programming: only platforms with confirmed numbers
    dict(name="LeetCode", icon="leetcode", solved=120, url="https://leetcode.com/u/Mohith-c/", color="tangerine"),
]
# Optional verified repository URLs. Leave empty until real ones exist; cards are then not clickable.
PROJECT_URLS: dict[str, str] = {}

PROJECTS = [
    dict(key="insureflow", name="InsureFlow", color="tangerine", lang="Java", match=["insureflow"],
         card_desc="Insurance management platform for policies, claims, assessments and role-based workflows.",
         tech=["react", "springboot", "java", "mysql", "REST APIs", "jsonwebtokens"]),
    dict(key="churnguard", name="ChurnGuard", color="blush", lang="Python", match=["churnguard"],
         card_desc="AI-powered churn prediction that explains risk factors and supports targeted retention campaigns.",
         tech=["react", "springboot", "java", "python", "fastapi", "scikitlearn", "XGBoost", "SHAP", "mysql"]),
    dict(key="attendance", name="AR-Based Smart Attendance System", color="sage", lang="Python",
         match=["attendance"],
         card_desc="AI-powered attendance system using facial recognition to identify people and manage records.",
         tech=["react", "springboot", "fastapi", "python", "InsightFace", "postgresql"]),
    dict(key="etl", name="E-commerce Data Ingestion and ETL Pipeline", color="butter", lang="Python",
         match=["etl", "ingestion"],
         card_desc="Extracts product data from REST APIs, cleans it with Pandas and loads it into PostgreSQL.",
         tech=["python", "REST APIs", "pandas", "postgresql", "SQL"]),
]
# 36 tools on three rings. Entries starting with "~" are monograms (no logo exists / concept, not a product).
# Core stack and project technologies first; the rest are related tools - edit freely.
RINGS = [
    ("// languages & web", "tangerine", ["python", "java", "~SQL", "javascript", "html5", "css", "react", "redux",
                                         "nodedotjs", "vite", "~REST", "jsonwebtokens"]),
    ("// backend, data & ml", "sage", ["springboot", "fastapi", "apachemaven", "postgresql", "mysql", "pandas", "numpy",
                                       "scikitlearn", "~XGB", "~SHAP", "~IF", "jupyter"]),
    ("// tools & practice", "butter", ["git", "github", "githubactions", "postman", "intellijidea", "swagger", "opencv",
                                       "docker", "~AI", "~ML", "~DSA", "~ETL"]),
]
TOOL_NAMES = {"~SQL": "SQL", "~REST": "REST API", "~XGB": "XGBoost", "~SHAP": "SHAP", "~IF": "InsightFace",
              "~AI": "AI", "~ML": "Machine Learning", "~DSA": "DSA", "~ETL": "ETL", "css": "CSS3",
              "redux": "Redux Toolkit", "apachemaven": "Maven", "scikitlearn": "Scikit-learn"}
ORBIT = ["python", "java", "react", "springboot", "postgresql", "fastapi", "scikitlearn", "mysql"]

# --------------------------------------------------------------------------- palette
BG, BORDER, TEXT, MUTED = "#0F1012", "#26292E", "#F3EEE6", "#A29C94"
TANG, BUTTER, SAGE, BLUSH = "#FF8A3D", "#FFD45C", "#8FD694", "#FF9EB1"
ACCENT = {"tangerine": TANG, "butter": BUTTER, "sage": SAGE, "blush": BLUSH}
HEAT = ["#1C1E22", "#2E4429", "#4C7A38", "#8FD694", "#FFD45C", "#FF8A3D"]
PANEL, PANEL2, INK = "#15171A", "#1B1D21", "#17120C"
W_FULL, W_HALF, RADIUS = 1280, 630, 18


# --------------------------------------------------------------------------- small helpers
def esc(s) -> str:
    return html.escape(str(s), quote=True)


def n(v) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


def hex2rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb2hex(c) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(x)))) for x in c)


def mix(a: str, b: str, t: float) -> str:
    ca, cb = hex2rgb(a), hex2rgb(b)
    return rgb2hex([ca[i] + (cb[i] - ca[i]) * t for i in range(3)])


def lum(h: str) -> float:
    r, g, b = [x / 255 for x in hex2rgb(h)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def darken(h: str, k: float) -> str:
    return mix(h, "#000000", k)


def lighten(h: str, k: float) -> str:
    return mix(h, "#FFFFFF", k)


def fmt(v, suffix="") -> str:
    if v is None:
        return "—"
    return f"{v:,}{suffix}" if isinstance(v, int) else f"{v}{suffix}"


def fdate(d: dt.date) -> str:
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def fshort(d: dt.date) -> str:
    return f"{d.strftime('%b')} {d.day}"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


# --------------------------------------------------------------------------- fonts
FONT_FILES = {
    "b5": ("BG", 500, "bricolage-grotesque-latin-500-normal.woff"),
    "b7": ("BG", 700, "bricolage-grotesque-latin-700-normal.woff"),
    "b8": ("BG", 800, "bricolage-grotesque-latin-800-normal.woff"),
    "m": ("FM", 400, "fragment-mono-latin-400-normal.woff"),
}


class Fonts:
    """Loads the source fonts once, measures text from hmtx and subsets per card."""

    def __init__(self):
        self.ttf, self.cmap, self.hmtx, self.upm = {}, {}, {}, {}
        for k, (_, _, fn) in FONT_FILES.items():
            t = TTFont(ROOT / "fonts" / fn)
            self.ttf[k] = t
            self.cmap[k] = t.getBestCmap()
            self.hmtx[k] = t["hmtx"]
            self.upm[k] = t["head"].unitsPerEm
        self._cache: dict = {}

    def width(self, key: str, s: str, size: float) -> float:
        cm, hm, up = self.cmap[key], self.hmtx[key], self.upm[key]
        total = 0
        for ch in s:
            g = cm.get(ord(ch))
            total += hm[g][0] if g else up * 0.55
        return total / up * size

    def subset_b64(self, key: str, chars: str) -> str:
        chars = "".join(sorted(set(chars) | {" "}))
        ck = (key, chars)
        if ck in self._cache:
            return self._cache[ck]
        font = TTFont(ROOT / "fonts" / FONT_FILES[key][2])
        opts = ft_subset.Options()
        opts.flavor = "woff"
        opts.layout_features = ["kern", "liga"]
        opts.hinting = False
        opts.name_IDs = [1, 2]
        opts.notdef_outline = True
        sub = ft_subset.Subsetter(opts)
        sub.populate(text=chars)
        sub.subset(font)
        font.flavor = "woff"
        buf = io.BytesIO()
        font.save(buf)
        out = b64(buf.getvalue())
        self._cache[ck] = out
        return out

    def wrap(self, key, s, size, max_w):
        lines, cur = [], ""
        for word in s.split(" "):
            t = (cur + " " + word).strip()
            if cur and self.width(key, t, size) > max_w:
                lines.append(cur)
                cur = word
            else:
                cur = t
        if cur:
            lines.append(cur)
        return lines


FONTS = Fonts()



# --------------------------------------------------------------------------- card
class Card:
    """One SVG file. Collects defs/body/css, tracks used glyphs per font and text boxes for QA."""

    def __init__(self, name: str, w: int, h: int, title: str):
        self.name, self.w, self.h, self.title = name, w, h, title
        self.defs, self.body, self.css, self.motion_css = [], [], [], []
        self.chars = {k: set() for k in FONT_FILES}
        self.boxes: list = []
        self._n = 0
        self.notes: list = []

    def nid(self, p="i") -> str:
        self._n += 1
        return f"{p}{self._n}"

    def add(self, s: str):
        self.body.append(s)

    def d(self, s: str):
        self.defs.append(s)

    def style(self, s: str):
        self.css.append(s)

    def motion(self, s: str):
        """Animation rules. Dropped in STATIC mode, and wrapped in a no-preference media query otherwise."""
        if not STATIC:
            self.motion_css.append(s)

    def smil(self, s: str) -> str:
        return "" if STATIC else s

    def text(self, x, y, s, font="b7", size=16, fill=TEXT, anchor="start", cls="", extra="", ov=True, track=True) -> str:
        s = str(s)
        self.chars[font].update(s)
        w = FONTS.width(font, s, size)
        x0 = x if anchor == "start" else (x - w if anchor == "end" else x - w / 2)
        if track:
            self.boxes.append((x0, x0 + w, y - size * 0.76, y + size * 0.2, s, ov))
        a = "" if anchor == "start" else f' text-anchor="{anchor}"'
        c = f"{font} {cls}".strip()
        return (f'<text x="{n(x)}" y="{n(y)}" class="{c}" font-size="{n(size)}" fill="{fill}"{a}'
                f'{(" " + extra) if extra else ""}>{esc(s)}</text>')

    def frame(self, fill=BG, stroke=BORDER) -> str:
        return (f'<rect x=".5" y=".5" width="{self.w - 1}" height="{self.h - 1}" rx="{RADIUS}" fill="{fill}" '
                f'stroke="{stroke}"/>')

    def sample_tag(self, x=None, y=30):
        x = self.w - 28 if x is None else x
        t = "SAMPLE DATA"
        wd = FONTS.width("m", t, 11) + 20
        self.add(f'<g><rect x="{n(x - wd)}" y="{y - 15}" width="{n(wd)}" height="22" rx="11" fill="none" '
                 f'stroke="{BUTTER}" stroke-dasharray="3 3"/>'
                 + self.text(x - wd / 2, y, t, "m", 11, BUTTER, "middle", ov=False) + "</g>")

    def render(self) -> str:
        fonts = []
        for k, (fam, wt, _) in FONT_FILES.items():
            if self.chars[k]:
                fonts.append(f"@font-face{{font-family:'{fam}';font-weight:{wt};font-style:normal;"
                             f"src:url(data:font/woff;base64,{FONTS.subset_b64(k, ''.join(self.chars[k]))}) "
                             f"format('woff')}}")
        base = (".b5,.b7,.b8{font-family:'BG','Segoe UI',Arial,sans-serif}.b5{font-weight:500}.b7{font-weight:700}"
                ".b8{font-weight:800}.m{font-family:'FM',ui-monospace,Menlo,Consolas,monospace;font-weight:400}")
        css = "".join(fonts) + base + "".join(self.css)
        if self.motion_css:
            css += "@media (prefers-reduced-motion:no-preference){" + "".join(self.motion_css) + "}"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{esc(self.title)}">'
                f"<title>{esc(self.title)}</title><style>{css}</style>"
                f"<defs>{''.join(self.defs)}</defs>{''.join(self.body)}</svg>")


# --------------------------------------------------------------------------- logos
def logo(slug: str, x: float, y: float, size: float, color: str, extra: str = "") -> str:
    """simple-icons glyph (24x24 grid) centred on x,y."""
    ic = ICONS[slug]
    s = size / 24
    tr = f'transform="translate({n(x - size / 2)} {n(y - size / 2)}) scale({n(s)})"'
    if ic.get("stroke"):
        return (f'<path d="{ic["path"]}" {tr} fill="none" stroke="{color}" stroke-width="1.9" '
                f'stroke-linecap="round" stroke-linejoin="round"{extra}/>')
    rule = ' fill-rule="evenodd"' if ic.get("evenodd") else ""
    return f'<path d="{ic["path"]}" {tr} fill="{color}"{rule}{extra}/>'


def brand_on_dark(slug: str) -> str:
    h = "#" + ICONS[slug]["hex"]
    return lighten(h, 0.55) if lum(h) < 0.2 else h


def brand_on_cream(slug: str) -> str:
    h = "#" + ICONS[slug]["hex"]
    return darken(h, 0.42) if lum(h) > 0.55 else h


def monogram(c: Card, label: str, x, y, size, color) -> str:
    fs = size * (0.46 if len(label) <= 2 else 0.36 if len(label) == 3 else 0.29)
    return c.text(x, y + fs * 0.36, label, "b8", fs, color, "middle", ov=False, track=False)


# --------------------------------------------------------------------------- data
def http(url, data=None, headers=None, tries=3, timeout=25):
    h = {"User-Agent": "profile-cards-renderer"}
    h.update(headers or {})
    shown = url.split("?")[0]
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            log(f"  http {e.code}: {shown}")
            return None
        except Exception as e:  # noqa: BLE001 - network failure of any kind degrades gracefully
            if attempt < tries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            log(f"  unreachable ({type(e).__name__}): {shown}")
            return None
    return None


SIMPLE_ICONS_VERSION = "16.39.0"
CUSTOM_ICONS = {  # original glyphs (24x24) for marks that simple-icons no longer ships
    "java": dict(title="Java", hex="E76F00", stroke=True,
                 path="M8.5 3.2c1.6 1.5-1.4 2.4.3 4M12.2 2.4c1.9 1.7-1.6 2.7.2 4.6M5 11.2h11v3.3a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4zM16 12.2h1.3a2 2 0 0 1 0 4H16M4 21h13"),
    "linkedin": dict(title="LinkedIn", hex="0A66C2", evenodd=True,
                     path="M4.5 3h15A1.5 1.5 0 0 1 21 4.5v15a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 19.5v-15A1.5 1.5 0 0 1 4.5 3zM6 10v8h2.5v-8zM7.25 6.2a1.45 1.45 0 1 0 0 2.9 1.45 1.45 0 0 0 0-2.9zM10.5 10v8H13v-4.3c0-1.1.6-1.8 1.5-1.8s1.3.6 1.3 1.7V18h2.5v-4.9c0-2-1.1-3.3-2.9-3.3-1.1 0-1.9.5-2.4 1.2V10z"),
}


def icon_slugs() -> list[str]:
    slugs = {k for _, _, ks in RINGS for k in ks if not k.startswith("~")}
    slugs |= set(ORBIT) | {i for pr in PROJECTS for i in pr["tech"] if i.islower() and i.isalnum()} | {v[2] for v in LINKS.values()}
    slugs |= {pf["icon"] for pf in PLATFORMS}
    return sorted(slugs - set(CUSTOM_ICONS))


def build_icons() -> dict | None:
    """Rebuild profile/icons.json from the simple-icons npm tarball (pure Python, no Node)."""
    import tarfile
    raw = http(f"https://registry.npmjs.org/simple-icons/-/simple-icons-{SIMPLE_ICONS_VERSION}.tgz", timeout=90)
    if not raw:
        return None
    out = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
        meta = {e["slug"]: e for e in json.load(tf.extractfile("package/data/simple-icons.json"))}
        for slug in icon_slugs():
            try:
                f = tf.extractfile(f"package/icons/{slug}.svg")
            except KeyError:
                f = None
            if not f or slug not in meta:
                log(f"  icon missing in simple-icons: {slug}")
                continue
            svg = f.read().decode()
            out[slug] = dict(title=meta[slug]["title"], hex=meta[slug]["hex"], path=re.search(r'<path d="([^"]+)"', svg).group(1))
    out.update(CUSTOM_ICONS)
    return out


def load_icons() -> dict:
    f = ROOT / "icons.json"
    if os.environ.get("REFRESH_ICONS") == "1" or not f.exists():
        built = build_icons()
        if built:
            f.write_text(json.dumps(built, separators=(",", ":"), sort_keys=True))
            log(f"icons.json rebuilt ({len(built)} icons)")
        elif not f.exists():
            raise SystemExit("icons.json is missing and could not be rebuilt (npm registry unreachable)")
    return json.loads(f.read_text())


ICONS = load_icons()


def gql(query: str, variables: dict):
    if not TOKEN:
        return None
    body = json.dumps({"query": query, "variables": variables}).encode()
    raw = http("https://api.github.com/graphql", body,
               {"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json"})
    if not raw:
        return None
    js = json.loads(raw)
    if js.get("errors") and not js.get("data"):
        log("  graphql: " + "; ".join(e.get("message", "?") for e in js["errors"])[:200])
        return None
    return js.get("data")


Q_PROFILE = """
query($login:String!,$after:String){ user(login:$login){
  createdAt followers{totalCount}
  pullRequests{totalCount} issues{totalCount}
  repositoriesContributedTo(first:1,contributionTypes:[COMMIT,ISSUE,PULL_REQUEST,REPOSITORY]){totalCount}
  pub: repositories(privacy:PUBLIC,ownerAffiliations:OWNER){totalCount}
  repositories(first:100,after:$after,privacy:PUBLIC,ownerAffiliations:OWNER,isFork:false){
    pageInfo{hasNextPage endCursor}
    nodes{name url isPrivate stargazerCount primaryLanguage{name}
      languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}
}}"""
Q_CAL = """
query($login:String!,$from:DateTime!,$to:DateTime!){ user(login:$login){
  contributionsCollection(from:$from,to:$to){ totalCommitContributions
    contributionCalendar{ totalContributions weeks{ contributionDays{ date contributionCount } } } }
}}"""


def sample_data() -> dict:
    rnd = random.Random(2607)
    days = {}
    start = TODAY - dt.timedelta(days=3 * 365)
    d = start
    while d <= TODAY:
        base = 0.55 if d.weekday() < 5 else 0.3
        ramp = 0.4 + 0.6 * ((d - start).days / (3 * 365))
        burst = 1.0 + (2.2 if (d.toordinal() // 17) % 5 == 0 else 0)
        days[d] = int(rnd.random() < base * ramp * burst) * rnd.choice([1, 1, 2, 3, 4, 6, 9, 14]) if rnd.random() < 0.9 else 0
        d += dt.timedelta(days=1)
    return dict(
        created=start, followers=24, pubrepos=18, stars=47, prs=38, issues=12, contributed=9, commits=int(sum(days.values()) * 0.82),
        days=days, languages=[("Python", "#3572A5", 612000), ("Java", "#b07219", 488000), ("JavaScript", "#f1e05a", 241000),
                              ("TypeScript", "#3178c6", 133000), ("HTML", "#e34c24", 72000), ("CSS", "#663399", 38000)],
        repos=[], sample=dict(profile=True, calendar=True, languages=True))


def load_data() -> dict:
    log("fetching GitHub data ...")
    D = dict(created=None, followers=None, pubrepos=None, stars=None, prs=None, issues=None, contributed=None,
             commits=None, days=None, languages=None, repos=[], sample=dict(profile=False, calendar=False, languages=False))
    prof = gql(Q_PROFILE, {"login": USER, "after": None})
    u = (prof or {}).get("user")
    if u:
        D["created"] = dt.date.fromisoformat(u["createdAt"][:10])
        D["followers"] = u["followers"]["totalCount"]
        D["prs"], D["issues"] = u["pullRequests"]["totalCount"], u["issues"]["totalCount"]
        D["contributed"] = u["repositoriesContributedTo"]["totalCount"]
        D["pubrepos"] = u["pub"]["totalCount"]
        nodes, page = list(u["repositories"]["nodes"]), u["repositories"]["pageInfo"]
        for _ in range(9):
            if not page["hasNextPage"]:
                break
            more = (gql(Q_PROFILE, {"login": USER, "after": page["endCursor"]}) or {}).get("user")
            if not more:
                break
            nodes += more["repositories"]["nodes"]
            page = more["repositories"]["pageInfo"]
        D["stars"] = sum(r["stargazerCount"] for r in nodes)
        bytes_by = {}
        for r in nodes:
            for e in (r["languages"] or {}).get("edges", []):
                nm = e["node"]["name"]
                old = bytes_by.get(nm, (e["node"].get("color"), 0))
                bytes_by[nm] = (old[0] or e["node"].get("color"), old[1] + e["size"])
        D["languages"] = sorted(((k, v[0], v[1]) for k, v in bytes_by.items()), key=lambda t: -t[2])
        D["repos"] = [dict(name=r["name"], url=r["url"], private=r["isPrivate"],
                           lang=(r.get("primaryLanguage") or {}).get("name")) for r in nodes]
        # contribution calendars, one request per year since the account was created
        days, commits, ok = {}, 0, True
        y = D["created"].year
        while y <= TODAY.year:
            a = max(D["created"], dt.date(y, 1, 1))
            b = min(TODAY, dt.date(y, 12, 31))
            cal = gql(Q_CAL, {"login": USER, "from": f"{a}T00:00:00Z", "to": f"{b}T23:59:59Z"})
            cc = ((cal or {}).get("user") or {}).get("contributionsCollection")
            if not cc:
                ok = False
                break
            commits += cc["totalCommitContributions"]
            for wk in cc["contributionCalendar"]["weeks"]:
                for dd in wk["contributionDays"]:
                    days[dt.date.fromisoformat(dd["date"])] = dd["contributionCount"]
            y += 1
        if ok and days:
            D["days"], D["commits"] = days, commits
    if D["created"] is None or D["days"] is None:
        # partial/none -> label sample data per section, never silently mix
        smp = sample_data()
        if D["created"] is None:
            for k in ("created", "followers", "pubrepos", "stars", "prs", "issues", "contributed"):
                D[k] = smp[k]
            D["sample"]["profile"] = True
        if D["days"] is None:
            D["days"], D["commits"] = smp["days"], smp["commits"]
            D["sample"]["calendar"] = True
        if D["languages"] is None:
            D["languages"] = smp["languages"]
            D["sample"]["languages"] = True
    D["languages"] = D["languages"] or []
    D["avatar_bytes"] = http(f"https://avatars.githubusercontent.com/{USER}?s=460", tries=2, timeout=20)
    D["avatar_sample"] = False
    try:
        if D["avatar_bytes"]:
            Image.open(io.BytesIO(D["avatar_bytes"])).verify()
        else:
            raise ValueError("no avatar")
    except Exception:  # noqa: BLE001
        D["avatar_bytes"], D["avatar_sample"] = placeholder_avatar(), True
    D["achievements"] = fetch_achievements()
    return D


def placeholder_avatar() -> bytes:
    im = Image.new("RGB", (240, 240), "#1B1D21")
    dr = ImageDraw.Draw(im)
    for yy in range(240):
        dr.line([(0, yy), (240, yy)], fill=tuple(int(a + (b - a) * yy / 240) for a, b in zip(hex2rgb("#2A2D33"), hex2rgb("#17181B"))))
    dr.ellipse([84, 52, 156, 124], fill=hex2rgb(BLUSH))
    dr.ellipse([40, 136, 200, 330], fill=hex2rgb(TANG))
    dr.pieslice([80, 44, 160, 112], 180, 360, fill=hex2rgb(BUTTER))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def fetch_achievements():
    """(status, items). status: ok | empty | unavailable. Items are only ever parsed from the live page."""
    raw = http(f"https://github.com/{USER}?tab=achievements", tries=2, timeout=25)
    if not raw:
        return "unavailable", []
    page = raw.decode("utf-8", "replace")
    items, seen = [], set()
    for m in re.finditer(r'<a[^>]+href="[^"]*[?&]achievement=([a-z0-9-]+)[^"]*"[^>]*>(.*?)</a>', page, re.S):
        slug, inner = m.group(1), m.group(2)
        if slug in seen:
            continue
        seen.add(slug)
        nm = re.search(r"<h3[^>]*>\s*(.*?)\s*</h3>", inner, re.S)
        alt = re.search(r'alt="(?:Achievement:\s*)?([^"]+)"', inner)
        title = re.sub(r"<[^>]+>", "", (nm.group(1) if nm else alt.group(1) if alt else slug.replace("-", " ").title())).strip()
        tier = re.search(r'achievement-tier-label[^>]*>\s*(x\d+)\s*<', inner)
        items.append(dict(slug=slug, title=html.unescape(title), tier=tier.group(1) if tier else None))
    if items:
        return "ok", items
    return ("empty", []) if "tab=achievements" in page and "Achievements" in page else ("unavailable", [])


# --------------------------------------------------------------------------- derived numbers
def streaks(days: dict):
    """-> (current, longest, total) where each streak is (length, start, end) or None."""
    total = sum(days.values())
    ordered = sorted(days)
    best, run, run_start, prev = (0, None, None), 0, None, None
    for d in ordered:
        if days[d] > 0:
            if prev is not None and (d - prev).days == 1 and run > 0:
                run += 1
            else:
                run, run_start = 1, d
            if run > best[0]:
                best = (run, run_start, d)
        else:
            run = 0
        prev = d
    cur_end = TODAY if days.get(TODAY, 0) > 0 else TODAY - dt.timedelta(days=1)
    d, length = cur_end, 0
    while days.get(d, 0) > 0:
        length += 1
        d -= dt.timedelta(days=1)
    cur = (length, d + dt.timedelta(days=1), cur_end) if length else None
    return cur, (best if best[0] else None), total


def year_grid(days: dict):
    """53 columns x 7 rows (Sun..Sat). Cells after today are None."""
    wk_start = TODAY - dt.timedelta(days=(TODAY.weekday() + 1) % 7)
    first = wk_start - dt.timedelta(weeks=52)
    cols = []
    for c in range(53):
        col = []
        for r in range(7):
            d = first + dt.timedelta(days=c * 7 + r)
            col.append(None if d > TODAY else (d, days.get(d, 0)))
        cols.append(col)
    return cols


def levels_for(counts: list[int]):
    nz = sorted(c for c in counts if c > 0)
    if not nz:
        return lambda c: 0
    q = [nz[min(len(nz) - 1, int(len(nz) * p))] for p in (0.2, 0.4, 0.6, 0.8)]
    return lambda c: 0 if c <= 0 else 1 + sum(c > t for t in q)


def heat(level: int) -> str:
    return HEAT[level]


RANK_W = [("commits", 0.30, 1500), ("prs", 0.20, 150), ("stars", 0.20, 200), ("issues", 0.10, 100),
          ("followers", 0.10, 100), ("pubrepos", 0.10, 50)]


def rank_of(D: dict):
    score, missing = 0.0, False
    for key, w, target in RANK_W:
        v = D.get(key)
        if v is None:
            missing = True
            continue
        score += w * min(1.0, math.log1p(v) / math.log1p(target))
    score *= 100
    letter = "S" if score >= 90 else "A+" if score >= 78 else "A" if score >= 65 else "A-" if score >= 52 else "B+" if score >= 38 else "B"
    return letter, score, missing


def account_years(D: dict):
    return None if D["created"] is None else round((TODAY - D["created"]).days / 365.25, 1)


# =========================================================================== CARDS
def avatar_assets(D: dict) -> dict:
    im = Image.open(io.BytesIO(D["avatar_bytes"])).convert("RGB")
    w, h = im.size
    s = min(w, h)
    im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))

    def jpeg(px, q):
        buf = io.BytesIO()
        im.resize((px, px), Image.LANCZOS).save(buf, "JPEG", quality=q, optimize=True)
        return b64(buf.getvalue())

    g = 24
    small = im.resize((g, g), Image.BOX)
    tiles = []
    for j in range(g):
        for i in range(g):
            if (i - (g - 1) / 2) ** 2 + (j - (g - 1) / 2) ** 2 <= (g / 2) ** 2:
                tiles.append((i, j, rgb2hex(small.getpixel((i, j)))))
    return dict(big=jpeg(240, 84), small=jpeg(96, 82), tiles=tiles, grid=g)


def weekly_totals(D: dict):
    cols = year_grid(D["days"])
    return [sum(cell[1] for cell in col if cell) for col in cols[1:]]  # 52 weeks


def year_total(D: dict) -> int:
    return sum(cell[1] for col in year_grid(D["days"]) for cell in col if cell)


def rrect(x, y, w, h, tl, tr, br, bl) -> str:
    return (f"M{n(x + tl)} {n(y)}H{n(x + w - tr)}Q{n(x + w)} {n(y)} {n(x + w)} {n(y + tr)}V{n(y + h - br)}"
            f"Q{n(x + w)} {n(y + h)} {n(x + w - br)} {n(y + h)}H{n(x + bl)}Q{n(x)} {n(y + h)} {n(x)} {n(y + h - bl)}"
            f"V{n(y + tl)}Q{n(x)} {n(y)} {n(x + tl)} {n(y)}Z")


# --------------------------------------------------------------------------- 1. header
ICON_PIN = "M11 20.5s6-5.2 6-10.2a6 6 0 1 0-12 0c0 5 6 10.2 6 10.2zM11 12.6a2.3 2.3 0 1 0 0-4.6 2.3 2.3 0 0 0 0 4.6z"
ICON_CAP = "M1.5 8.5 11 4l9.5 4.5L11 13zM5.5 11v4.2c0 1.4 2.5 2.6 5.5 2.6s5.5-1.2 5.5-2.6V11M20.5 8.5v5.5"
ICON_SPARK = "M11 2.5v5M11 14.5v5M2.5 11h5M14.5 11h5M5.2 5.2l3 3M13.8 13.8l3 3M16.8 5.2l-3 3M8.2 13.8l-3 3"


def card_header(D: dict) -> Card:
    c = Card("header", W_FULL, 480, f"{PROFILE['name']} - AI/ML and Software Developer, GitHub profile")
    AX, AY, PR = 250, 240, 104
    av = D["av"]
    c.d(f'<clipPath id="avclip"><circle cx="{AX}" cy="{AY}" r="{PR}"/></clipPath>')
    c.d(f'<linearGradient id="ringg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{TANG}"/>'
        f'<stop offset=".5" stop-color="{BUTTER}"/><stop offset="1" stop-color="{SAGE}"/></linearGradient>')
    c.d(f'<radialGradient id="glow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="{TANG}" stop-opacity=".16"/>'
        f'<stop offset="1" stop-color="{TANG}" stop-opacity="0"/></radialGradient>')
    c.d('<linearGradient id="scang" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.d(f'<linearGradient id="nameul" x1="0" x2="1"><stop offset="0" stop-color="{TANG}"/><stop offset="1" stop-color="{BUTTER}"/></linearGradient>')
    c.add(c.frame())
    c.add(f'<circle cx="{AX}" cy="{AY}" r="262" fill="url(#glow)"/>')

    # contribution halo: 52 radial bars (weekly totals, heat colours)
    wk = weekly_totals(D)
    lv = levels_for(wk)
    mx = max(wk) or 1
    bars = []
    for i, v in enumerate(wk):
        a = i * 360 / 52
        ln = 6 + 34 * (v / mx)
        col = heat(lv(v))
        bars.append(f'<g transform="rotate({n(a)} {AX} {AY})"><line class="bar" x1="{AX}" y1="{AY - 130}" x2="{AX}" '
                    f'y2="{n(AY - 130 - ln)}" stroke="{col}" stroke-width="4.2" stroke-linecap="round" '
                    f'style="animation-delay:-{n(i * 0.11)}s"/></g>')
    c.add("".join(bars))
    # orbit track + logos
    c.add(f'<circle cx="{AX}" cy="{AY}" r="198" fill="none" stroke="#33373D" stroke-width="1.5" stroke-dasharray="2 9" stroke-linecap="round"/>')
    orb = []
    for k, slug in enumerate(ORBIT):
        ang = math.radians(k * 45 - 90)
        x, y = AX + 198 * math.cos(ang), AY + 198 * math.sin(ang)
        orb.append(f'<g transform="translate({n(x)} {n(y)})"><g class="uprt"><circle r="20" fill="{PANEL}" stroke="#2E3238"/>'
                   + logo(slug, 0, 0, 22, brand_on_dark(slug)) + "</g></g>")
    c.add('<g class="orbit">' + "".join(orb) + "</g>")
    # gradient ring + avatar
    c.add(f'<g class="ring"><circle cx="{AX}" cy="{AY}" r="115" fill="none" stroke="url(#ringg)" stroke-width="5"/>'
          f'<circle cx="{AX}" cy="{AY}" r="115" fill="none" stroke="{BG}" stroke-width="5" stroke-dasharray="3 22" opacity=".85"/></g>')
    c.add(f'<circle cx="{AX}" cy="{AY}" r="{PR + 3}" fill="{PANEL}"/>')
    if not STATIC:
        g = av["grid"]
        ts = PR * 2 / g
        rnd = random.Random(14)
        tl = []
        for idx, (i, j, col) in enumerate(av["tiles"]):
            ang = rnd.uniform(0, math.tau)
            dist = rnd.uniform(130, 300)
            dx, dy, rot = math.cos(ang) * dist, math.sin(ang) * dist, rnd.randint(-200, 200)
            tl.append(f'<rect class="tile" x="{n(AX - PR + i * ts)}" y="{n(AY - PR + j * ts)}" width="{n(ts + 0.6)}" '
                      f'height="{n(ts + 0.6)}" fill="{col}" style="--dx:{n(dx)}px;--dy:{n(dy)}px;--r:{rot}deg;'
                      f'animation-delay:{n((idx % 40) * 0.022)}s"/>')
        c.add("".join(tl))
    photo = (f'<g class="photo" clip-path="url(#avclip)"><image href="data:image/jpeg;base64,{av["big"]}" '
             f'x="{AX - PR}" y="{AY - PR}" width="{PR * 2}" height="{PR * 2}" preserveAspectRatio="xMidYMid slice"/></g>')
    c.add(photo)
    if not STATIC:
        c.add(f'<g clip-path="url(#avclip)"><rect class="scan" x="{AX - PR - 44}" y="{AY - PR}" width="44" height="{PR * 2}" fill="url(#scang)"/></g>')
    c.add(f'<circle cx="{AX}" cy="{AY}" r="{PR}" fill="none" stroke="#000" stroke-opacity=".35" stroke-width="1.5"/>')
    # status bubble
    st = PROFILE["status"]
    sw = FONTS.width("m", st, 13) + 40
    bx, by = AX + 66, AY + 92
    c.add(f'<g><path d="M{bx + 14} {by + 25}l-10 12 20-8z" fill="{PANEL}" stroke="#2E3238"/>'
          f'<rect x="{bx}" y="{by}" width="{n(sw)}" height="28" rx="14" fill="{PANEL}" stroke="#2E3238"/>'
          f'<rect x="{bx + 8}" y="{by + 12}" width="1" height="1" fill="none"/>'
          f'<circle class="pulse" cx="{bx + 17}" cy="{by + 14}" r="4.5" fill="{SAGE}"/>'
          + c.text(bx + 29, by + 19, st, "m", 13, TEXT) + "</g>")
    if D["avatar_sample"]:
        c.add(c.text(AX, AY + PR + 128, "placeholder avatar - live avatar unreachable", "m", 10, BUTTER, "middle", ov=False))

    # ---- right column
    x0 = 540
    parts = [("~/github", SAGE), ("$", TANG), ("whoami", TEXT)]
    px, prompt = x0, []
    for s, col in parts:
        prompt.append(c.text(px, 66, s, "m", 20, col, ov=False))
        px += FONTS.width("m", s, 20) + FONTS.width("m", " ", 20)
    c.add('<g class="fu" style="animation-delay:.1s">' + "".join(prompt) + "</g>")
    c.add('<g class="fu" style="animation-delay:.25s">' + c.text(x0 - 3, 142, PROFILE["name"], "b8", 70, TEXT) +
          f'<rect x="{x0}" y="158" width="96" height="6" rx="3" fill="url(#nameul)"/></g>')
    # typewriter roles
    ry, rs = 218, 30
    pw = FONTS.width("m", "> ", rs)
    rx = x0 + pw
    adv = FONTS.width("m", "a", rs)
    c.add(c.text(x0, ry, ">", "m", rs, MUTED, ov=False))
    kf_all = []
    for i, role in enumerate(PROFILE["roles"]):
        w = adv * len(role)
        nst = len(role)
        extra_hidden = "" if i == 0 else ""
        c.add(f'<g class="rl rl{i}">' + c.text(rx, ry, role, "m", rs, BUTTER, ov=False)
              + f'<rect class="cov cov{i}" x="{n(rx - 2)}" y="{ry - 30}" width="{n(w + 4)}" height="42" fill="{BG}"/>'
              + f'<g class="cur cur{i}"><rect class="blk" x="{n(rx + 2)}" y="{ry - 25}" width="{n(adv * 0.62)}" height="31" fill="{TANG}"/></g></g>')
        c.style(f".cov{i}{{transform-origin:{n(rx + w + 2)}px 0;transform:scale({1 if i else 0},1)}}.rl{i}{{display:{'inline' if i == 0 else 'none'}}}"
                f".cur{i}{{opacity:{1 if i == 0 else 0};transform:translateX({n(w if i == 0 else 0)}px)}}")
        c.motion(f"@keyframes ty{i}{{0%{{transform:scaleX(1);animation-timing-function:steps({nst},end)}}"
                 f"7.5%{{transform:scaleX(0)}}19%{{transform:scaleX(0);animation-timing-function:steps({nst},start)}}"
                 f"24%,100%{{transform:scaleX(1)}}}}"
                 f"@keyframes tc{i}{{0%{{opacity:0;transform:translateX(0);animation-timing-function:steps({nst},end)}}"
                 f"0.4%{{opacity:1}}7.5%{{transform:translateX({n(w)}px)}}19%{{transform:translateX({n(w)}px);animation-timing-function:steps({nst},start)}}"
                 f"24%{{transform:translateX(0);opacity:1}}24.6%,100%{{opacity:0;transform:translateX(0)}}}}"
                 f".rl{i}{{display:inline}}.cov{i}{{animation:ty{i} 16s linear infinite both;animation-delay:{i * 4}s}}"
                 f".cur{i}{{animation:tc{i} 16s linear infinite both;animation-delay:{i * 4}s}}")
    c.motion(".blk{animation:blink 1s steps(2,start) infinite}@keyframes blink{50%{opacity:0}}")
    # info lines
    info = [(ICON_PIN, PROFILE["location"], None), (ICON_CAP, PROFILE["college"], PROFILE["year"]),
            (ICON_SPARK, PROFILE["interests"], None)]
    for k, (path, label, chip) in enumerate(info):
        y = 270 + k * 38
        row = [f'<g transform="translate({x0} {y - 17})"><path d="{path}" fill="none" stroke="{[TANG, BUTTER, SAGE][k]}" '
               f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></g>',
               c.text(x0 + 36, y, label, "b5", 20, TEXT)]
        if chip:
            tx = x0 + 36 + FONTS.width("b5", label, 20) + 14
            cw = FONTS.width("m", chip, 12) + 20
            row.append(f'<rect x="{n(tx)}" y="{y - 17}" width="{n(cw)}" height="24" rx="12" fill="{BUTTER}" fill-opacity=".14" stroke="{BUTTER}" stroke-opacity=".55"/>'
                       + c.text(tx + cw / 2, y, chip, "m", 12, BUTTER, "middle"))
        c.add(f'<g class="fu" style="animation-delay:{n(0.45 + k * 0.12)}s">' + "".join(row) + "</g>")
    # stats row
    stats = [("followers", D["followers"], TANG), ("stars", D["stars"], BUTTER), ("repositories", D["pubrepos"], SAGE),
             ("contributions / yr", year_total(D), BLUSH)]
    for k, (lab, val, col) in enumerate(stats):
        x = x0 + k * 179
        c.add(f'<g class="fu" style="animation-delay:{n(0.9 + k * 0.1)}s"><rect x="{x}" y="382" width="159" height="68" rx="14" fill="{PANEL}" stroke="{BORDER}"/>'
              f'<rect x="{x + 14}" y="396" width="18" height="3" rx="1.5" fill="{col}"/>'
              + c.text(x + 14, 440, fmt(val), "b8", 30, col) + c.text(x + 14, 415, lab, "m", 11.5, MUTED) + "</g>")
    if D["sample"]["profile"] or D["sample"]["calendar"]:
        c.sample_tag(1240, 36)

    c.style(f".fu{{opacity:1}}")
    c.motion(f""".ring{{transform-origin:{AX}px {AY}px;animation:spin 9s linear infinite}}@keyframes spin{{to{{transform:rotate(360deg)}}}}
.orbit{{transform-origin:{AX}px {AY}px;animation:spin 48s linear infinite}}
.uprt{{transform-origin:0 0;animation:spinr 48s linear infinite}}@keyframes spinr{{to{{transform:rotate(-360deg)}}}}
.bar{{transform-origin:{AX}px {AY - 130}px;animation:breathe 2.6s ease-in-out infinite alternate}}
@keyframes breathe{{from{{transform:scaleY(.25)}}to{{transform:scaleY(1)}}}}
.tile{{transform-box:fill-box;transform-origin:center;animation:tilein 14s cubic-bezier(.2,.8,.2,1) infinite both}}
@keyframes tilein{{0%{{opacity:0;transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.3)}}18%{{opacity:1;transform:none}}62%{{opacity:1;transform:none}}78%,100%{{opacity:0;transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.3)}}}}
.photo{{animation:photoin 14s ease-in-out infinite both}}@keyframes photoin{{0%,17%{{opacity:0}}25%,62%{{opacity:1}}70%,100%{{opacity:0}}}}
.scan{{animation:scan 14s ease-in-out infinite both}}
@keyframes scan{{0%,26%{{transform:translateX(0);opacity:0}}27%{{opacity:1}}43%{{transform:translateX(250px);opacity:1}}44%,100%{{transform:translateX(250px);opacity:0}}}}
.pulse{{animation:pulse 1.8s ease-in-out infinite}}@keyframes pulse{{50%{{opacity:.35}}}}
.fu{{animation:fu .8s cubic-bezier(.2,.8,.2,1) both}}@keyframes fu{{from{{opacity:0;transform:translateY(14px)}}to{{opacity:1;transform:none}}}}""")
    return c


# --------------------------------------------------------------------------- 2. about (chat)
CHAT = [("What do you work on?", "AI/ML and Software Development."),
        ("Where do you study?", "Sri Krishna College of Technology."),
        ("What technologies do you use?", "Python, Java, React, Spring Boot and PostgreSQL."),
        ("What interests you?", "Artificial Intelligence and Machine Learning."),
        ("What are you building?", "InsureFlow and ChurnGuard."),
        ("What else are you exploring?", "Smart Attendance and Data Engineering."),
        ("What is your current focus?", "Software Development and Machine Learning."),
        ("What is your goal?", "Build useful, scalable software powered by technology.")]


def card_about(D: dict) -> Card:
    pitch, y0 = 78, 124
    H = y0 + len(CHAT) * pitch + 96
    c = Card("about", W_FULL, H, "About Mohith C as a chat conversation")
    av = D["av"]
    c.d('<clipPath id="mini"><circle cx="64" cy="48" r="24"/></clipPath>')
    c.add(c.frame())
    c.add(f'<path d="{rrect(.5, .5, W_FULL - 1, 96, 18, 18, 0, 0)}" fill="{PANEL}"/><line x1="0" y1="96.5" x2="{W_FULL}" y2="96.5" stroke="{BORDER}"/>')
    c.add(f'<circle cx="64" cy="48" r="27" fill="none" stroke="url(#chr)" stroke-width="2"/>')
    c.d(f'<linearGradient id="chr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{TANG}"/><stop offset="1" stop-color="{BUTTER}"/></linearGradient>')
    c.add(f'<image href="data:image/jpeg;base64,{av["small"]}" x="40" y="24" width="48" height="48" clip-path="url(#mini)" preserveAspectRatio="xMidYMid slice"/>')
    c.add(f'<circle cx="83" cy="68" r="8" fill="{PANEL}"/><circle class="pulse" cx="83" cy="68" r="5.5" fill="{SAGE}"/>')
    c.add(c.text(106, 44, PROFILE["name"], "b7", 22, TEXT))
    c.add(c.text(106, 68, "online · usually replies in a commit", "m", 14, SAGE))
    c.add(c.text(W_FULL - 36, 54, "about.chat", "m", 13, MUTED, "end"))
    T, STEP = 22.0, 1.15
    t0 = 1.0
    for i, (q, a) in enumerate(CHAT):
        for side, msg, k in (("L", q, 2 * i), ("R", a, 2 * i + 1)):
            tw = FONTS.width("b5", msg, 18)
            bw, bh = tw + 44, 42
            y = y0 + i * pitch + (0 if side == "L" else 36)
            x = 40 if side == "L" else W_FULL - 40 - bw
            fill, tcol = ("#25282D", TEXT) if side == "L" else (TANG, INK)
            path = rrect(x, y, bw, bh, 21, 21, 21 if side == "L" else 6, 6 if side == "L" else 21)
            ox = x + (0 if side == "L" else bw)
            c.add(f'<g class="msg" id="m{k}" style="transform-origin:{n(ox)}px {n(y + bh)}px"><path d="{path}" fill="{fill}"/>'
                  + c.text(x + 22, y + 27, msg, "b5", 18, tcol) + "</g>")
            # typing indicator sits where the message will appear
            dx = x + 18 if side == "L" else W_FULL - 40 - 70 + 18
            ind_x = 40 if side == "L" else W_FULL - 40 - 70
            c.add(f'<g class="typ" id="t{k}"><path d="{rrect(ind_x, y + 3, 70, 36, 18, 18, 18 if side == "R" else 5, 5 if side == "R" else 18)}" '
                  f'fill="{"#25282D" if side == "L" else TANG}"/>'
                  + "".join(f'<circle class="dot" cx="{n(ind_x + 22 + d * 13)}" cy="{y + 21}" r="3.8" fill="{"#A29C94" if side == "L" else INK}" style="animation-delay:{n(d * .15)}s"/>' for d in range(3))
                  + "</g>")
            ts = t0 + k * STEP
            p = ts / T * 100
            a0 = max(0.0, (ts - 0.72)) / T * 100
            c.motion(f"@keyframes mk{k}{{0%,{n(p - .01)}%{{opacity:0;transform:translateY(10px) scale(.9)}}{n(p + 1.1)}%{{opacity:1;transform:scale(1.04)}}"
                     f"{n(p + 2.1)}%,93%{{opacity:1;transform:none}}97%,100%{{opacity:0;transform:none}}}}"
                     f"#m{k}{{animation:mk{k} {T}s infinite both}}"
                     f"@keyframes tk{k}{{0%,{n(a0 - .01)}%{{opacity:0}}{n(a0)}%,{n(p - .01)}%{{opacity:1}}{n(p)}%,100%{{opacity:0}}}}"
                     f"#t{k}{{animation:tk{k} {T}s infinite both}}")
    c.style(".typ{display:none}")
    c.motion(".typ{display:inline}.dot{animation:bounce .9s ease-in-out infinite}@keyframes bounce{0%,60%,100%{transform:translateY(0)}30%{transform:translateY(-6px)}}"
             ".dot{transform-box:fill-box;transform-origin:center}.pulse{animation:pulse 1.8s ease-in-out infinite}@keyframes pulse{50%{opacity:.35}}")
    iy = H - 70
    c.add(f'<rect x="40" y="{iy}" width="{W_FULL - 80}" height="48" rx="24" fill="{PANEL}" stroke="{BORDER}"/>')
    c.add(c.text(68, iy + 30, "Say hi — or open an issue.", "b5", 17, MUTED))
    c.add(f'<circle cx="{W_FULL - 64}" cy="{iy + 24}" r="18" fill="{TANG}"/><path d="M{W_FULL - 71} {iy + 24}h12m-5-5 5 5-5 5" fill="none" stroke="{INK}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>')
    return c


# --------------------------------------------------------------------------- 3. tech stack
def ball_defs(c: Card, keys: list[str], R=25):
    c.d('<radialGradient id="bg" cx=".36" cy=".3" r=".85"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".55" stop-color="#E7E0D4"/>'
        '<stop offset="1" stop-color="#B7AD9E"/></radialGradient>')
    c.d('<radialGradient id="brim" cx=".5" cy=".5" r=".5"><stop offset=".74" stop-color="#3b3226" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#3b3226" stop-opacity=".5"/></radialGradient>')
    c.d('<radialGradient id="bsh" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#000" stop-opacity=".6"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>')
    for key in keys:
        if key.startswith("~"):
            glyph = monogram(c, key[1:], 0, 0, 30, "#3A3226")
        else:
            glyph = logo(key, 0, 0, 29, brand_on_cream(key))
        c.d(f'<g id="ball-{key.strip("~")}"><ellipse cx="0" cy="{R + 6}" rx="{R * .8}" ry="5.5" fill="url(#bsh)"/>'
            f'<circle r="{R}" fill="url(#bg)"/><circle r="{R}" fill="url(#brim)"/>{glyph}'
            f'<ellipse cx="-8.5" cy="-13" rx="10" ry="5.6" transform="rotate(-32 -8.5 -13)" fill="#fff" opacity=".7"/></g>')


def card_tech(D: dict) -> Card:
    H = 470
    c = Card("tech-stack", W_FULL, H, "Technology stack on three rotating 3D rings")
    c.add(c.frame())
    c.add(c.text(40, 58, "Tech Stack", "b8", 28, TEXT))
    c.add(c.text(40, 82, "tools I work with and am learning — not a proficiency ranking", "m", 13, MUTED))
    ball_defs(c, [k for _, _, ks in RINGS for k in ks])
    cxs, cy, rx, ry = [213, 640, 1067], 292, 176, 66
    tilts, dirs, periods = [-9, 9, -9], [1, -1, 1], [40, 46, 52]
    S = 36
    live, still = [], []
    for ri, (title, col, keys) in enumerate(RINGS):
        cx, tilt = cxs[ri], math.radians(tilts[ri])
        acc = ACCENT[col]
        c.d(f'<radialGradient id="floor{ri}" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="{acc}" stop-opacity=".16"/><stop offset="1" stop-color="{acc}" stop-opacity="0"/></radialGradient>')
        c.d(f'<clipPath id="back{ri}"><rect x="{cx - 320}" y="{cy - 280}" width="640" height="280" transform="rotate({tilts[ri]} {cx} {cy})"/></clipPath>')
        c.d(f'<clipPath id="front{ri}"><rect x="{cx - 320}" y="{cy}" width="640" height="280" transform="rotate({tilts[ri]} {cx} {cy})"/></clipPath>')
        ringtop = c.text(cx, 142, title, "m", 15, acc, "middle")
        base = [f'<g transform="rotate({tilts[ri]} {cx} {cy})"><ellipse cx="{cx}" cy="{cy + 34}" rx="{rx + 30}" ry="{ry + 22}" fill="url(#floor{ri})"/>'
                f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="#13151A" fill-opacity=".7"/></g>',
                ringtop]
        line = (f'<g transform="rotate({tilts[ri]} {cx} {cy})"><ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="none" stroke="{acc}" '
                f'stroke-opacity=".55" stroke-width="1.6" stroke-dasharray="3 7" stroke-linecap="round"/></g>')
        N = len(keys)

        def sample(k, s):
            th = 2 * math.pi * k / N + dirs[ri] * 2 * math.pi * s / S
            x, y, dep = rx * math.cos(th), ry * math.sin(th), math.sin(th)
            X = cx + x * math.cos(tilt) - y * math.sin(tilt)
            Y = cy + x * math.sin(tilt) + y * math.cos(tilt)
            t = (dep + 1) / 2
            return X, Y, 0.78 + 0.4 * t, 0.5 + 0.5 * t

        back_items, front_items, still_items = [], [], []
        for k, key in enumerate(keys):
            pts = [sample(k, s) for s in range(S + 1)]
            tr = ";".join(f"{n(p[0])},{n(p[1])}" for p in pts)
            sc = ";".join(n(p[2]) for p in pts)
            op = ";".join(n(p[3]) for p in pts)
            dur = periods[ri]
            anim = (f'<animateTransform attributeName="transform" type="translate" values="{tr}" dur="{dur}s" repeatCount="indefinite"/>'
                    f'<animateTransform attributeName="transform" type="scale" additive="sum" values="{sc}" dur="{dur}s" repeatCount="indefinite"/>'
                    f'<animate attributeName="opacity" values="{op}" dur="{dur}s" repeatCount="indefinite"/>')
            item = f'<g>{anim}<use href="#ball-{key.strip("~")}"/></g>'
            back_items.append(item)
            front_items.append(item)
            x, y, s_, o_ = pts[0]
            depth = (s_ - .78) / .4
            still_items.append((depth, f'<g transform="translate({n(x)} {n(y)}) scale({n(s_)})" opacity="{n(o_)}"><use href="#ball-{key.strip("~")}"/></g>'))
        live.append("".join(base) + f'<g clip-path="url(#back{ri})">{"".join(back_items)}</g>' + line
                    + f'<g clip-path="url(#front{ri})">{"".join(front_items)}</g>')
        still.append("".join(base) + line + "".join(s for _, s in sorted(still_items)))
    c.add('<g class="live">' + "".join(live) + "</g>" if not STATIC else "")
    c.add('<g class="still">' + "".join(still) + "</g>")
    c.style(".live{display:inline}.still{display:inline}" if STATIC else ".live{display:inline}.still{display:none}")
    if not STATIC:
        c.style("@media (prefers-reduced-motion:reduce){.live{display:none}.still{display:inline}}")
    # legend of names under rings
    for ri, (title, col, keys) in enumerate(RINGS):
        names = ", ".join(TOOL_NAMES.get(k, ICONS[k]["title"] if k in ICONS else k.strip("~")) for k in keys)
        lines = FONTS.wrap("m", names, 11.5, 380)
        for li, ln in enumerate(lines[:3]):
            c.add(c.text(cxs[ri], 412 + li * 16, ln, "m", 11.5, MUTED, "middle"))
    return c


# --------------------------------------------------------------------------- 4a. GitHub stats (isometric bars + rank coin)
def card_stats(D: dict) -> Card:
    c = Card("github-stats", W_HALF, 520, "GitHub stats as isometric bars with a rank coin")
    c.add(c.frame())
    c.add(c.text(32, 54, "GitHub Stats", "b8", 26, TEXT))
    c.add(c.text(32, 76, "isometric · log-scaled bars", "m", 12, MUTED))
    metrics = [("Commits", D["commits"], TANG), ("PRs", D["prs"], BUTTER), ("Issues", D["issues"], SAGE),
               ("Stars", D["stars"], BLUSH), ("Followers", D["followers"], TANG), ("Repos", D["pubrepos"], BUTTER)]
    mx = max([v for _, v, _ in metrics if v is not None] + [1])
    a, b, step, cy, HM = 27, 13.5, 66, 424, 250
    xs = [66 + i * step for i in range(6)]
    c.add(f'<rect x="{xs[0] - a - 18}" y="{cy - b - 4}" width="{xs[-1] - xs[0] + 2 * a + 36}" height="{2 * b + 22}" rx="12" fill="#14161A" stroke="{BORDER}"/>')
    for gx in range(xs[0] - a - 6, xs[-1] + a + 8, 22):
        c.add(f'<line x1="{gx}" y1="{cy - b}" x2="{gx}" y2="{cy + b + 10}" stroke="#202328"/>')
    for i, (lab, v, col) in enumerate(metrics):
        h = 6 if v is None else 10 + (HM - 10) * math.log1p(v) / math.log1p(mx)
        bx, dl = xs[i], i * 0.14
        left, right, top = darken(col, .16), darken(col, .4), lighten(col, .22)
        c.add(f'<g class="bf" style="--dl:{dl}s"><polygon points="{bx - a},{n(cy - h)} {bx},{n(cy - h + b)} {bx},{n(cy + b)} {bx - a},{cy}" fill="{left}"/>'
              f'<polygon points="{bx},{n(cy - h + b)} {bx + a},{n(cy - h)} {bx + a},{cy} {bx},{n(cy + b)}" fill="{right}"/></g>'
              f'<g class="bt" style="--dl:{dl}s;--h:{n(h)}px"><polygon points="{bx},{n(cy - h - b)} {bx + a},{n(cy - h)} {bx},{n(cy - h + b)} {bx - a},{n(cy - h)}" fill="{top}"/></g>')
        c.add(f'<g class="bv" style="--dl:{dl}s">' + c.text(bx, cy - h - b - 12, fmt(v) if v is not None else "n/a", "b8", 17, col, "middle") + "</g>")
        c.add(c.text(bx, cy + b + 33, lab, "b5", 13, MUTED, "middle"))
    letter, score, partial = rank_of(D)
    kx, ky = 528, 150
    c.d('<radialGradient id="gold" cx=".34" cy=".28" r=".9"><stop offset="0" stop-color="#FFF4C2"/><stop offset=".45" stop-color="#F6C649"/>'
        '<stop offset="1" stop-color="#A9730F"/></radialGradient>')
    fs = 44 if len(letter) == 1 else 38
    c.add(f'<ellipse cx="{kx}" cy="{ky + 70}" rx="46" ry="8" fill="#000" opacity=".4"/>'
          f'<g class="coin"><circle cx="{kx}" cy="{ky + 8}" r="52" fill="#8A5F12"/><circle cx="{kx}" cy="{ky}" r="52" fill="url(#gold)"/>'
          f'<circle cx="{kx}" cy="{ky}" r="43" fill="none" stroke="#9A6A10" stroke-width="2" stroke-dasharray="2 5" stroke-linecap="round"/>'
          f'<circle cx="{kx}" cy="{ky}" r="52" fill="none" stroke="#FFF1B5" stroke-opacity=".6" stroke-width="1.5"/>'
          + c.text(kx - 1, ky + fs * .36 - 1, letter, "b8", fs, "#FFE9A6", "middle", ov=False)
          + c.text(kx, ky + fs * .36, letter, "b8", fs, "#6B4508", "middle", ov=False) + "</g>")
    c.add(c.text(kx, ky + 100, "RANK", "m", 12, MUTED, "middle"))
    c.add(c.text(kx, ky + 120, f"score {score:.0f}/100", "b7", 15, TEXT, "middle"))
    if partial:
        c.add(c.text(kx, ky + 138, "partial data", "m", 11, BUTTER, "middle"))
    c.add(c.text(32, 500, "rank = weighted log-score of the six metrics — formula in render.py", "m", 11, MUTED))
    if D["sample"]["profile"] or D["sample"]["calendar"]:
        c.sample_tag(W_HALF - 24, 38)
    c.style(".coin{transform-box:fill-box;transform-origin:center}")
    c.motion(""".bf{transform-origin:0 424px;animation:grow 10s cubic-bezier(.2,.9,.3,1.05) infinite both;animation-delay:var(--dl)}
@keyframes grow{0%{transform:scaleY(.001)}12%{transform:scaleY(1)}91%{transform:scaleY(1)}100%{transform:scaleY(.001)}}
.bt{animation:rise 10s cubic-bezier(.2,.9,.3,1.05) infinite both;animation-delay:var(--dl)}
@keyframes rise{0%{transform:translateY(var(--h))}12%{transform:none}91%{transform:none}100%{transform:translateY(var(--h))}}
.bv{animation:pop 10s ease infinite both;animation-delay:var(--dl)}
@keyframes pop{0%,10%{opacity:0;transform:translateY(10px) scale(.7)}16%{opacity:1;transform:translateY(-3px) scale(1.12)}20%,90%{opacity:1;transform:none}97%,100%{opacity:0;transform:none}}
.bv{transform-box:fill-box;transform-origin:center}
.coin{animation:flip 6s ease-in-out infinite}
@keyframes flip{0%,82%{transform:scaleX(1)}91%{transform:scaleX(.03)}100%{transform:scaleX(1)}}""")
    return c


# --------------------------------------------------------------------------- 4b. languages (tilted 3D donut)
LANG_FALLBACK = [TANG, BUTTER, SAGE, BLUSH, "#C9A27A", "#8AA6C9", "#6B6F76"]


def card_languages(D: dict) -> Card:
    c = Card("languages", W_HALF, 520, "Most used languages as a tilted 3D donut chart")
    c.add(c.frame())
    c.add(c.text(32, 54, "Most Used Languages", "b8", 26, TEXT))
    c.add(c.text(32, 76, "by bytes · public, non-fork repositories", "m", 12, MUTED))
    langs = [(nm, col, by) for nm, col, by in D["languages"] if by > 0]
    total = sum(by for _, _, by in langs)
    if D["sample"]["languages"]:
        c.sample_tag(W_HALF - 24, 38)
    if total == 0:
        c.add(c.text(W_HALF / 2, 270, "No language data detected yet", "b7", 20, MUTED, "middle"))
        c.add(c.text(W_HALF / 2, 298, "slices appear once public repositories contain code", "m", 12, MUTED, "middle"))
        return c
    top = langs[:6]
    rest = sum(by for _, _, by in langs[6:])
    if rest:
        top.append(("Other", "#6B6F76", rest))
    cx, cy, R, RY, r, ry, depth = 196, 292, 140, 70, 68, 33, 32
    segs, ang = [], -math.pi / 2
    for i, (nm, col, by) in enumerate(top):
        span = 2 * math.pi * by / total
        segs.append((nm, col or LANG_FALLBACK[i % len(LANG_FALLBACK)], by, ang, ang + span))
        ang += span

    def arc(rx_, ry_, a0, a1, dy=0.0):
        k = max(2, int(abs(a1 - a0) / math.radians(3)) + 1)
        return [(cx + rx_ * math.cos(a0 + (a1 - a0) * j / (k - 1)), cy + dy + ry_ * math.sin(a0 + (a1 - a0) * j / (k - 1))) for j in range(k)]

    def clip(a0, a1, lo, hi):
        o0, o1 = max(a0, lo), min(a1, hi)
        return (o0, o1) if o1 - o0 > 1e-4 else None

    def poly(pts):
        return " ".join(f"{n(x)},{n(y)}" for x, y in pts)

    c.add(f'<ellipse cx="{cx}" cy="{cy + depth + 8}" rx="{R + 8}" ry="{RY + 8}" fill="#000" opacity=".35"/>')
    for i, (nm, col, by, a0, a1) in enumerate(segs):
        parts = []
        for lo, hi in ((-math.pi / 2, 0), (math.pi, 1.5 * math.pi)):  # far inner wall, seen through the hole
            seg = clip(a0, a1, lo, hi)
            if seg:
                p0 = arc(r, ry, seg[0], seg[1])
                parts.append(f'<polygon points="{poly(p0 + [(x, y + depth) for x, y in reversed(p0)])}" fill="{darken(col, .6)}"/>')
        fr = clip(a0, a1, 0, math.pi)
        if fr:
            p0 = arc(R, RY, fr[0], fr[1])
            parts.append(f'<polygon points="{poly(p0 + [(x, y + depth) for x, y in reversed(p0)])}" fill="{darken(col, .4)}" stroke="{darken(col, .55)}" stroke-width=".6"/>')
        topf = arc(R, RY, a0, a1) + arc(r, ry, a1, a0)
        parts.append(f'<polygon points="{poly(topf)}" fill="{col}" stroke="{BG}" stroke-width="1.2" stroke-linejoin="round"/>')
        inner = "".join(parts)
        lift = ' class="lift"' if i == 0 else ""
        c.add(f'<g class="sl" style="--dl:{n(i * 0.14)}s"><g{lift}>{inner}</g></g>')
    ly0 = 152
    for i, (nm, col, by, a0, a1) in enumerate(segs):
        y = ly0 + i * 50
        c.add(f'<g class="lg" style="--dl:{n(.6 + i * .1)}s"><rect x="370" y="{y - 14}" width="14" height="14" rx="4" fill="{col}"/>'
              + c.text(394, y, nm, "b7", 17, TEXT) + c.text(W_HALF - 26, y, f"{by / total * 100:.1f}%", "m", 15, MUTED, "end")
              + f'<rect x="370" y="{y + 10}" width="{W_HALF - 396}" height="5" rx="2.5" fill="#202328"/>'
              f'<rect x="370" y="{y + 10}" width="{n(max(3, (W_HALF - 396) * by / total))}" height="5" rx="2.5" fill="{col}"/></g>')
    c.add(c.text(32, 500, f"{len(langs)} language{'s' if len(langs) != 1 else ''} detected · colours from GitHub linguist", "m", 11, MUTED))
    c.style(".lift{transform:translateY(-10px)}")
    c.motion(""".sl{animation:drop 12s cubic-bezier(.3,.7,.3,1) infinite both;animation-delay:var(--dl)}
@keyframes drop{0%{opacity:0;transform:translateY(-120px)}7%{opacity:1;transform:translateY(9px)}10%{transform:translateY(-4px)}12%,91%{opacity:1;transform:none}97%,100%{opacity:0;transform:translateY(-24px)}}
.lift{animation:lift 6s ease-in-out infinite}
@keyframes lift{0%,30%{transform:none}45%,78%{transform:translateY(-16px)}95%,100%{transform:none}}
.lg{animation:lg 12s ease infinite both;animation-delay:var(--dl)}
@keyframes lg{0%,4%{opacity:0;transform:translateX(14px)}12%,91%{opacity:1;transform:none}97%,100%{opacity:0}}""")
    return c


# --------------------------------------------------------------------------- 5. streak
FLAME_OUT = "M0 -28C4 -17 15 -12 15 2C15 13 8 21 0 21C-9 21 -15 13 -15 4C-15 -3 -11 -7 -8 -12C-6 -8 -4 -6 -2 -8C-2 -15 -2 -22 0 -28Z"
FLAME_IN = "M0 -6C2 -1 8 1 8 8C8 14 4 18 0 18C-5 18 -8 14 -8 9C-8 5 -4 3 -3 -1C-1 1 0 1 0 -6Z"


def card_streak(D: dict) -> Card:
    c = Card("streak", W_FULL, 292, "Contribution streak: total, current and longest")
    c.add(c.frame())
    cur, best, total = streaks(D["days"])
    c.add(c.text(40, 44, "// contribution streak", "m", 13, MUTED))
    if D["sample"]["calendar"]:
        c.sample_tag(W_FULL - 28, 40)
    for x in (426, 853):
        c.add(f'<line x1="{x}" y1="70" x2="{x}" y2="250" stroke="{BORDER}"/>')

    def span(s):
        return "no active streak" if not s else (fdate(s[1]) if s[1] == s[2] else f"{fdate(s[1])} – {fdate(s[2])}")
    c1 = 213
    c.add(f'<g class="fu" style="--dl:.1s">' + c.text(c1, 152, f"{total:,}", "b8", 76, TANG, "middle")
          + c.text(c1, 194, "Total contributions", "b7", 19, TEXT, "middle")
          + c.text(c1, 220, f"{fdate(D['created'])} – Present", "m", 13, MUTED, "middle") + "</g>")
    c3 = 1067
    if best:
        c.add(f'<g class="fu" style="--dl:.5s">' + c.text(c3, 152, f"{best[0]}", "b8", 76, SAGE, "middle")
              + c.text(c3 + FONTS.width("b8", f"{best[0]}", 76) / 2 + 10, 152, "days", "m", 15, MUTED)
              + c.text(c3, 194, "Longest streak", "b7", 19, TEXT, "middle")
              + c.text(c3, 220, span(best), "m", 13, MUTED, "middle") + "</g>")
    cx, cy, rr = 640, 148, 70
    circ = 2 * math.pi * rr
    ln, longest = (cur[0] if cur else 0), (best[0] if best else 1)
    prog = min(1.0, ln / max(1, longest))
    c.d(f'<linearGradient id="sg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{TANG}"/><stop offset="1" stop-color="{BUTTER}"/></linearGradient>')
    c.add(f'<circle cx="{cx}" cy="{cy}" r="{rr}" fill="none" stroke="#202328" stroke-width="10"/>'
          f'<circle class="pr" cx="{cx}" cy="{cy}" r="{rr}" fill="none" stroke="url(#sg)" stroke-width="10" stroke-linecap="round" '
          f'stroke-dasharray="{n(circ)}" stroke-dashoffset="{n(circ * (1 - prog))}" transform="rotate(-90 {cx} {cy})" style="--c:{n(circ)};--o:{n(circ * (1 - prog))}"/>')
    c.add(f'<circle cx="{cx}" cy="{cy - rr}" r="26" fill="{BG}"/><g transform="translate({cx} {cy - rr + 6})"><g class="flame">'
          f'<path d="{FLAME_OUT}" fill="{TANG}"/><path class="fin" d="{FLAME_IN}" fill="{BUTTER}"/></g></g>')
    c.add(c.text(cx, cy + 16, f"{ln}", "b8", 56, TEXT, "middle") + c.text(cx, cy + 38, "days", "m", 13, MUTED, "middle"))
    c.add(c.text(cx, 250, "Current streak", "b7", 19, BUTTER, "middle") + c.text(cx, 272, span(cur), "m", 13, MUTED, "middle"))
    c.style(".flame,.fin{transform-box:fill-box;transform-origin:50% 100%}")
    c.motion(""".flame{animation:flick 1.1s ease-in-out infinite alternate}.fin{animation:flick 0.8s ease-in-out infinite alternate-reverse}
@keyframes flick{from{transform:scale(1,1) skewX(0)}to{transform:scale(1.07,1.12) skewX(-3deg)}}
.pr{animation:prdraw 9s ease-in-out infinite both}
@keyframes prdraw{0%{stroke-dashoffset:var(--c)}22%,90%{stroke-dashoffset:var(--o)}100%{stroke-dashoffset:var(--c)}}
.fu{animation:fu .9s cubic-bezier(.2,.8,.2,1) both;animation-delay:var(--dl)}@keyframes fu{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}""")
    return c


# --------------------------------------------------------------------------- 6. contribution tetris
def card_tetris(D: dict) -> Card:
    H = 440
    c = Card("contribution-tetris", W_FULL, H, "Contribution Tetris - the last 53 weeks of contributions")
    cols = year_grid(D["days"])
    flat = [cell[1] for col in cols for cell in col if cell]
    lvl = levels_for(flat)
    P, CELL, X0, Y0 = 22.4, 19, 58, 214
    T, DT, TS = 16.0, 0.16, 0.7
    c.add(c.frame())
    c.add(c.text(40, 54, "Contribution Tetris", "b8", 28, TEXT))
    c.add(c.text(40, 78, "every square is a day · the last 53 weeks", "m", 13, MUTED))
    c.add(c.text(W_FULL - 40, 54, f"{sum(flat):,} contributions", "b8", 24, TANG, "end"))
    c.add(c.text(W_FULL - 40, 78, "in the last year", "m", 13, MUTED, "end"))
    if D["sample"]["calendar"]:
        c.sample_tag(W_FULL - 40 - 250, 40)
    best = max(((cell[1], ci, ri) for ci, col in enumerate(cols) for ri, cell in enumerate(col) if cell), default=(0, 0, 0))
    last_col = max(ci for ci, col in enumerate(cols) if any(col))
    last_row = max(ri for ri, cell in enumerate(cols[last_col]) if cell)
    # gantry: legs, beam
    gy = 104
    for lx in (30, W_FULL - 38):
        c.add(f'<rect x="{lx}" y="{gy}" width="8" height="{Y0 + 7 * P + 20 - gy}" rx="3" fill="#23262B"/>'
              f'<rect x="{lx - 8}" y="{Y0 + 7 * P + 14}" width="24" height="6" rx="3" fill="#2C3036"/>')
    c.add(f'<rect x="26" y="{gy - 6}" width="{W_FULL - 52}" height="12" rx="5" fill="#2C3036"/><rect x="26" y="{gy - 6}" width="{W_FULL - 52}" height="3" rx="1.5" fill="#3B4048"/>')
    for hx in range(60, W_FULL - 50, 40):
        c.add(f'<path d="M{hx} {gy - 4}l10 8" stroke="#3B4048" stroke-width="1.2"/>')
    # month + weekday labels
    prev_lab, prev_m = -9, None
    for ci, col in enumerate(cols):
        d0 = next((cell[0] for cell in col if cell), None)
        if d0 and d0.month != prev_m:
            if ci - prev_lab >= 3:
                c.add(c.text(X0 + ci * P, Y0 - 10, d0.strftime("%b"), "m", 11, MUTED, ov=False))
                prev_lab = ci
            prev_m = d0.month
    for ri, nm in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        c.add(c.text(X0 - 10, Y0 + ri * P + CELL - 4, nm, "m", 11, MUTED, "end", ov=False))
    # cells
    cells, mask_cells, kfs, rules = [], [], [], []
    for ci, col in enumerate(cols):
        ts = TS + ci * DT
        tc = 12.2 + ci * 0.03
        pc = lambda t: n(t / T * 100)  # noqa: E731
        kfs.append(f"@keyframes tc{ci}{{0%,{pc(ts)}%{{opacity:0;transform:translateY(var(--fy)) scale(.7)}}{pc(ts + .05)}%{{opacity:1}}"
                   f"{pc(ts + .45)}%{{transform:translateY(0) scale(1)}}{pc(ts + .55)}%{{transform:translateY(-9px)}}{pc(ts + .65)}%{{transform:translateY(0)}}"
                   f"{pc(ts + .71)}%{{transform:translateY(-3px)}}{pc(ts + .78)}%,{pc(tc)}%{{opacity:1;transform:translateY(0) scale(1)}}"
                   f"{pc(tc + .25)}%{{opacity:1;transform:scale(1.4)}}{pc(tc + .5)}%,100%{{opacity:0;transform:scale(0)}}}}")
        rules.append(f".c{ci}{{animation:tc{ci} {T}s linear infinite both}}")
        for ri, cell in enumerate(col):
            if not cell:
                continue
            x, y = X0 + ci * P, Y0 + ri * P
            fy = -(y - 150)
            cells.append(f'<rect class="cc c{ci}" x="{n(x)}" y="{n(y)}" width="{CELL}" height="{CELL}" rx="4.5" fill="{heat(lvl(cell[1]))}" style="--fy:{n(fy)}px"/>')
            mask_cells.append(f'<rect x="{n(x)}" y="{n(y)}" width="{CELL}" height="{CELL}" rx="4.5" fill="#fff"/>')
    c.add("".join(cells))
    c.d(f'<mask id="gm" maskUnits="userSpaceOnUse" x="0" y="0" width="{W_FULL}" height="{H}">{"".join(mask_cells)}</mask>')
    c.d('<linearGradient id="swp" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".5"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    if not STATIC:
        c.add(f'<g mask="url(#gm)"><rect class="sweep" x="{X0 - 120}" y="{Y0 - 6}" width="110" height="{7 * P + 8}" fill="url(#swp)"/></g>')
    # today (pulse ring in the same drop column so it appears with its cell)
    tx, ty = X0 + last_col * P, Y0 + last_row * P
    c.add(f'<g class="cc c{last_col}" style="--fy:{n(-(ty - 150))}px"><rect class="tp" x="{n(tx - 1.5)}" y="{n(ty - 1.5)}" width="{CELL + 3}" height="{CELL + 3}" rx="6" fill="none" stroke="{BUTTER}" stroke-width="2"/></g>')
    # tooltip on the busiest day
    if best[0] > 0:
        d_best = cols[best[1]][best[2]][0]
        label = f"{fshort(d_best)} · {best[0]} contributions"
        tw = FONTS.width("b7", label, 13) + 24
        bx = min(max(X0 + best[1] * P + CELL / 2, X0 + tw / 2), W_FULL - 30 - tw / 2)
        by = Y0 + best[2] * P - 44
        c.add(f'<g class="tt"><rect x="{n(bx - tw / 2)}" y="{n(by)}" width="{n(tw)}" height="28" rx="9" fill="{PANEL}" stroke="{TANG}"/>'
              f'<path d="M{n(X0 + best[1] * P + CELL / 2 - 6)} {n(by + 27)}l6 8 6-8z" fill="{PANEL}" stroke="{TANG}"/>'
              f'<path d="M{n(X0 + best[1] * P + CELL / 2 - 5)} {n(by + 27.5)}h10" stroke="{PANEL}" stroke-width="2"/>'
              + c.text(bx, by + 19, label, "b7", 13, TEXT, "middle", ov=False) + "</g>")
        pt0 = (TS + best[1] * DT + 0.9) / T * 100
        kfs.append(f"@keyframes tt{{0%,{n(pt0)}%{{opacity:0;transform:translateY(8px)}}{n(pt0 + 1.5)}%,{n((12.2 + best[1] * .03) / T * 100)}%{{opacity:1;transform:none}}"
                   f"{n((12.2 + best[1] * .03 + .3) / T * 100)}%,100%{{opacity:0;transform:none}}}}")
        rules.append(".tt{animation:tt 16s linear infinite both}")
    # crane
    L0, DOWN = 30, 26
    xs = [X0 + ci * P + CELL / 2 for ci in range(53)]
    tr, cl, cb = [f"0%{{transform:translateX({n(xs[0])}px)}}"], [], []
    for ci in range(53):
        ts = TS + ci * DT
        for t, dy in ((ts - DT / 2, 0), (ts, DOWN), (ts + DT / 2, 0)):
            if t < 0:
                continue
            cl.append(f"{n(t / T * 100)}%{{transform:translateY({dy}px)}}")
            cb.append(f"{n(t / T * 100)}%{{transform:scaleY({n((L0 + dy) / L0)})}}")
        tr.append(f"{n(ts / T * 100)}%{{transform:translateX({n(xs[ci])}px)}}")
    tr += [f"{n(13.2 / T * 100)}%{{transform:translateX({n(xs[-1])}px)}}", f"{n(15.4 / T * 100)}%,100%{{transform:translateX({n(xs[0])}px)}}"]
    cl = [f"0%{{transform:translateY(0)}}"] + cl + [f"{n(14 / T * 100)}%,100%{{transform:translateY(0)}}"]
    cb = [f"0%{{transform:scaleY(1)}}"] + cb + [f"{n(14 / T * 100)}%,100%{{transform:scaleY(1)}}"]
    kfs += [f"@keyframes ctr{{{''.join(tr)}}}", f"@keyframes ccl{{{''.join(cl)}}}", f"@keyframes ccb{{{''.join(cb)}}}"]
    rules += [".trol{animation:ctr 16s linear infinite both}.claw{animation:ccl 16s linear infinite both}.cable{animation:ccb 16s linear infinite both}"]
    sx = xs[-1] if STATIC else xs[0]
    c.add(f'<g class="trol" style="transform:translateX({n(sx)}px)"><rect x="-20" y="{gy + 4}" width="40" height="17" rx="5" fill="{BUTTER}"/>'
          f'<rect x="-20" y="{gy + 4}" width="40" height="5" rx="2.5" fill="{lighten(BUTTER, .35)}"/>'
          f'<circle cx="-11" cy="{gy + 2}" r="4" fill="#3B4048"/><circle cx="11" cy="{gy + 2}" r="4" fill="#3B4048"/>'
          f'<rect class="cable" x="-1" y="{gy + 21}" width="2" height="{L0}" fill="#8B857C" style="transform-origin:0 {gy + 21}px"/>'
          f'<g transform="translate(0 {gy + 21 + L0})"><g class="claw"><rect x="-6" y="-3" width="12" height="7" rx="2" fill="{BUTTER}"/>'
          f'<path d="M-11 2v18M11 2v18M-11 20l4 3M11 20l-4 3" stroke="{BUTTER}" stroke-width="3" stroke-linecap="round" fill="none"/>'
          f'<rect x="-9.5" y="4" width="19" height="19" rx="4.5" fill="{heat(4)}"/></g></g></g>')
    c.add(f'<rect x="{X0 - 6}" y="{Y0 + 7 * P + 8}" width="{53 * P + 6}" height="3" rx="1.5" fill="#23262B"/>')
    # legend
    ly = Y0 + 7 * P + 40
    more_w = FONTS.width("m", "More", 12)
    end_x = W_FULL - 40
    c.add(c.text(end_x, ly + 12, "More", "m", 12, MUTED, "end", ov=False))
    sq0 = end_x - more_w - 10 - 6 * 22 + 6
    for i in range(6):
        c.add(f'<rect x="{n(sq0 + i * 22)}" y="{ly}" width="16" height="16" rx="4" fill="{heat(i)}"/>')
    c.add(c.text(sq0 - 8, ly + 12, "Less", "m", 12, MUTED, "end", ov=False))
    cur, bst, _tot = streaks(D["days"])
    c.add(c.text(40, ly + 12, f"busiest day: {fdate(cols[best[1]][best[2]][0])} · {best[0]} contributions" if best[0] else "no contributions in the last year", "m", 12, MUTED, ov=False))
    c.style(".cc,.sweep,.tt{transform-box:fill-box;transform-origin:center}.tp{transform-box:fill-box;transform-origin:center}")
    c.motion("".join(kfs) + "".join(rules) + f".cc{{opacity:1}}.sweep{{animation:sweep 16s linear infinite both}}"
             f"@keyframes sweep{{0%,{n(9.9 / T * 100)}%{{transform:translateX(0);opacity:0}}{n(10.0 / T * 100)}%{{opacity:1}}{n(12.2 / T * 100)}%{{transform:translateX({n(53 * P + 150)}px);opacity:1}}{n(12.3 / T * 100)}%,100%{{opacity:0;transform:translateX({n(53 * P + 150)}px)}}}}"
             ".tp{animation:tpulse 1.6s ease-out infinite}@keyframes tpulse{0%{transform:scale(1);opacity:1}100%{transform:scale(1.9);opacity:0}}")
    return c


# --------------------------------------------------------------------------- 7. contribution activity (3D ribbon)
def card_activity(D: dict) -> Card:
    H = 450
    c = Card("activity", W_FULL, H, "Contribution activity for the last 60 days as a 3D ribbon")
    c.add(c.frame())
    c.add(c.text(40, 54, "Contribution Activity", "b8", 28, TEXT))
    c.add(c.text(40, 78, "the last 60 days · height = contributions per day", "m", 13, MUTED))
    if D["sample"]["calendar"]:
        c.sample_tag(W_FULL - 40 - 230, 40)
    days = [TODAY - dt.timedelta(days=59 - i) for i in range(60)]
    vals = [D["days"].get(d, 0) for d in days]
    mx = max(vals) or 1
    DX, ZX, ZY, X0, YB, HMAX = 13.2, 34, -19, 96, 372, 170
    hs = [8 + HMAX * v / mx if v else 6 for v in vals] if max(vals) else [6] * 60
    P = lambda i, h, z: (X0 + i * DX + ZX * z, YB - h + ZY * z)  # noqa: E731
    # floor (3 depth units, ribbon sits on z in [1,2])
    fl = [P(0, 0, 0), P(59, 0, 0), P(59, 0, 3), P(0, 0, 3)]
    c.add(f'<polygon points="{" ".join(f"{n(x)},{n(y)}" for x, y in fl)}" fill="#14161A" stroke="{BORDER}"/>')
    for z in (1, 2):
        (xa, ya), (xb, yb) = P(0, 0, z), P(59, 0, z)
        c.add(f'<line x1="{n(xa)}" y1="{n(ya)}" x2="{n(xb)}" y2="{n(yb)}" stroke="#23262B"/>')
    for i in range(0, 60, 5):
        (xa, ya), (xb, yb) = P(i, 0, 0), P(i, 0, 3)
        c.add(f'<line x1="{n(xa)}" y1="{n(ya)}" x2="{n(xb)}" y2="{n(yb)}" stroke="#23262B"/>')
        if i % 10 == 0:
            c.add(c.text(xa, ya + 20, fshort(days[i]), "m", 11, MUTED, "middle", ov=False))
    c.d(f'<linearGradient id="fg" gradientUnits="userSpaceOnUse" x1="0" y1="{YB - HMAX - 20}" x2="0" y2="{YB}"><stop offset="0" stop-color="{TANG}"/><stop offset="1" stop-color="{darken(TANG, .62)}"/></linearGradient>')
    z1, z2 = 1, 2
    segs = []
    for i in range(59):
        t = ((hs[i] + hs[i + 1]) / 2 - 6) / HMAX
        roof = [P(i, hs[i], z1), P(i + 1, hs[i + 1], z1), P(i + 1, hs[i + 1], z2), P(i, hs[i], z2)]
        face = [P(i, hs[i], z1), P(i + 1, hs[i + 1], z1), P(i + 1, 0, z1), P(i, 0, z1)]
        col = mix(BUTTER, TANG, max(0, min(1, t)))
        segs.append(f'<g class="rs" style="--dl:{n(i * 0.03)}s">'
                    f'<polygon points="{" ".join(f"{n(x)},{n(y)}" for x, y in face)}" fill="url(#fg)" stroke="url(#fg)" stroke-width=".6"/>'
                    f'<polygon points="{" ".join(f"{n(x)},{n(y)}" for x, y in roof)}" fill="{col}" stroke="{col}" stroke-width=".6"/></g>')
    end = [P(59, hs[59], z1), P(59, hs[59], z2), P(59, 0, z2), P(59, 0, z1)]
    c.add("".join(segs) + f'<g class="rs" style="--dl:1.8s"><polygon points="{" ".join(f"{n(x)},{n(y)}" for x, y in end)}" fill="{darken(TANG, .45)}"/></g>')
    # ridge path + riding dot
    ridge = [P(i, hs[i], 1.5) for i in range(60)]
    path = "M" + " L".join(f"{n(x)},{n(y)}" for x, y in ridge)
    pk = max(range(60), key=lambda i: vals[i])
    px, py = ridge[pk]
    c.add(f'<g class="live"><circle r="11" fill="{BUTTER}" opacity=".25"><animateMotion dur="7s" repeatCount="indefinite" path="{path}"/></circle>'
          f'<circle r="5" fill="#fff" stroke="{BUTTER}" stroke-width="2.5"><animateMotion dur="7s" repeatCount="indefinite" path="{path}"/></circle></g>' if not STATIC else "")
    c.add(f'<g class="still"><circle cx="{n(px)}" cy="{n(py)}" r="11" fill="{BUTTER}" opacity=".25"/><circle cx="{n(px)}" cy="{n(py)}" r="5" fill="#fff" stroke="{BUTTER}" stroke-width="2.5"/></g>')
    c.style(".live{display:inline}.still{display:inline}" if STATIC else ".live{display:inline}.still{display:none}@media (prefers-reduced-motion:reduce){.live{display:none}.still{display:inline}}")
    if max(vals):
        lab = f"peak · {vals[pk]} on {fshort(days[pk])}"
        tw = FONTS.width("b7", lab, 13) + 22
        tx = min(max(px, 60 + tw / 2), 940 - tw / 2)
        c.add(f'<g class="rs" style="--dl:2s"><line x1="{n(px)}" y1="{n(py - 8)}" x2="{n(px)}" y2="{n(py - 26)}" stroke="{BUTTER}" stroke-dasharray="2 3"/>'
              f'<rect x="{n(tx - tw / 2)}" y="{n(py - 54)}" width="{n(tw)}" height="28" rx="9" fill="{PANEL}" stroke="{BUTTER}"/>'
              + c.text(tx, py - 35, lab, "b7", 13, TEXT, "middle", ov=False) + "</g>")
    else:
        c.add(c.text(560, 220, "No contributions in the last 60 days", "b7", 20, MUTED, "middle"))
    # summary column
    active = sum(1 for v in vals if v)
    items = [("last 60 days", f"{sum(vals):,}", TANG), ("active days", f"{active}", SAGE),
             ("daily average", f"{sum(vals) / 60:.1f}", BUTTER), ("best day", f"{max(vals)}", BLUSH)]
    for k, (lab, val, col) in enumerate(items):
        y = 130 + k * 70
        c.add(f'<g class="fu" style="--dl:{n(.4 + k * .12)}s"><rect x="1030" y="{y - 30}" width="210" height="58" rx="14" fill="{PANEL}" stroke="{BORDER}"/>'
              f'<rect x="1046" y="{y - 14}" width="4" height="26" rx="2" fill="{col}"/>'
              + c.text(1064, y + 8, val, "b8", 28, col) + c.text(1226, y + 4, lab, "m", 12, MUTED, "end") + "</g>")
    c.motion(f""".rs{{transform-origin:0 {YB}px;animation:rise 10s cubic-bezier(.2,.9,.3,1.05) infinite both;animation-delay:var(--dl)}}
@keyframes rise{{0%{{transform:scaleY(.02);opacity:0}}10%{{opacity:1}}24%,90%{{transform:scaleY(1);opacity:1}}98%,100%{{transform:scaleY(.02);opacity:0}}}}
.fu{{animation:fu .9s cubic-bezier(.2,.8,.2,1) both;animation-delay:var(--dl)}}@keyframes fu{{from{{opacity:0;transform:translateY(14px)}}to{{opacity:1;transform:none}}}}""")
    return c


# --------------------------------------------------------------------------- 8. trophy cabinet
TROPHIES = [("Commits", "commits", (100, 500, 1500)), ("Stars", "stars", (5, 25, 100)),
            ("Pull requests", "prs", (5, 25, 100)), ("Repositories", "pubrepos", (5, 15, 30)),
            ("Followers", "followers", (5, 25, 100)), ("Issues", "issues", (5, 20, 50)),
            ("Account age", "years", (1, 3, 5))]
TIERS = ["locked", "bronze", "silver", "gold"]
METAL = {  # one period of a cylindrical gradient: edge, mid, highlight, mid, edge
    "gold": ("#5C3F0B", "#C99A3A", "#FFF0B8", "#F2C14E"), "silver": ("#4B5058", "#A9B0BA", "#F4F7FA", "#C6CCD4"),
    "bronze": ("#4A2A12", "#A9683A", "#F0B27F", "#C98450"), "locked": ("#1F2227", "#373B42", "#565B63", "#42464D")}
TIER_COL = {"gold": "#F2C14E", "silver": "#C6CCD4", "bronze": "#D08A55", "locked": "#6B6F76"}


def tier_of(v, th) -> int:
    return 0 if v is None else sum(v >= t for t in th)


def card_trophies(D: dict) -> Card:
    H = 596
    c = Card("trophies", W_FULL, H, "Trophy cabinet: seven trophies ranked by transparent thresholds")
    c.add(c.frame())
    c.add(c.text(40, 54, "Trophy Cabinet", "b8", 28, TEXT))
    c.add(c.text(40, 78, "bronze / silver / gold by fixed thresholds \u00b7 below bronze stays locked", "m", 13, MUTED))
    if D["sample"]["profile"] or D["sample"]["calendar"]:
        c.sample_tag(W_FULL - 40, 40)
    for tier, (e, m, h, m2) in METAL.items():
        st = f'<stop offset="0" stop-color="{e}"/><stop offset=".3" stop-color="{m}"/><stop offset=".5" stop-color="{h}"/><stop offset=".7" stop-color="{m2}"/><stop offset="1" stop-color="{e}"/>'
        c.d(f'<linearGradient id="gs-{tier}" x1="0" y1="0" x2="1" y2="0" spreadMethod="repeat" gradientTransform="translate(-.18 0)">{st}</linearGradient>')
        anim = ('<animateTransform attributeName="gradientTransform" type="translate" from="0 0" to="1 0" dur="5.5s" repeatCount="indefinite"/>')
        c.d(f'<linearGradient id="g-{tier}" x1="0" y1="0" x2="1" y2="0" spreadMethod="repeat">{st}{c.smil(anim)}</linearGradient>')
        c.style(f".mt-{tier}{{fill:url(#{'gs' if STATIC else 'g'}-{tier})}}")
        if not STATIC:
            c.style(f"@media (prefers-reduced-motion:reduce){{.mt-{tier}{{fill:url(#gs-{tier})}}}}")
    c.d('<linearGradient id="ped" x1="0" x2="1"><stop offset="0" stop-color="#15171A"/><stop offset=".4" stop-color="#3A3E45"/><stop offset="1" stop-color="#15171A"/></linearGradient>')
    c.d(f'<linearGradient id="cone" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{BUTTER}" stop-opacity=".30"/><stop offset="1" stop-color="{BUTTER}" stop-opacity="0"/></linearGradient>')
    c.d(f'<radialGradient id="pool" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="{BUTTER}" stop-opacity=".35"/><stop offset="1" stop-color="{BUTTER}" stop-opacity="0"/></radialGradient>')
    slot = 1200 / 7
    c.add('<g transform="translate(0 56)">')
    for i, (label, key, th) in enumerate(TROPHIES):
        v = account_years(D) if key == "years" else D.get(key)
        t = tier_of(v, th)
        tn = TIERS[t]
        col = TIER_COL[tn]
        cx = 40 + slot * (i + .5)
        k = f"mt-{tn}"
        c.add(f'<polygon points="{n(cx - 9)},62 {n(cx + 9)},62 {n(cx + 86)},352 {n(cx - 86)},352" fill="url(#cone)"/>')
        c.add(f'<rect x="{n(cx - 20)}" y="44" width="40" height="16" rx="5" fill="#2C3036"/><rect x="{n(cx - 20)}" y="44" width="40" height="4" rx="2" fill="#3B4048"/>'
              f'<circle cx="{cx:.1f}" cy="62" r="5" fill="{BUTTER}"/>')
        c.add(f'<ellipse cx="{n(cx)}" cy="305" rx="84" ry="22" fill="url(#pool)"/>')
        # pedestal (cylinder)
        c.add(f'<rect x="{n(cx - 62)}" y="302" width="124" height="54" fill="url(#ped)"/><ellipse cx="{n(cx)}" cy="356" rx="62" ry="14" fill="#1B1D21"/>'
              f'<path d="M{n(cx - 62)} 356a62 14 0 0 0 124 0" fill="url(#ped)"/><ellipse cx="{n(cx)}" cy="302" rx="62" ry="14" fill="#2B2E34" stroke="#3E434B"/>'
              f'<ellipse cx="{n(cx)}" cy="302" rx="50" ry="10" fill="none" stroke="{col}" stroke-opacity=".5"/>')
        c.add(f'<ellipse cx="{n(cx)}" cy="372" rx="70" ry="9" fill="#000" opacity=".35"/>')
        # trophy (floating)
        cup = "M-38 0H38C38 44 22 72 0 78C-22 72-38 44-38 0Z"
        hl = "M-36 9C-66 5-64 48-30 54L-28 45C-50 41-51 19-36 17Z"
        hr = "M36 9C66 5 64 48 30 54L28 45C50 41 51 19 36 17Z"
        plate = tn.upper()
        pw = 84
        trophy = (f'<path d="{hl}" class="{k}"/><path d="{hr}" class="{k}"/><path d="{cup}" class="{k}"/>'
                  f'<ellipse cx="0" cy="0" rx="38" ry="7" fill="#24190A"/><ellipse cx="0" cy="-1" rx="38" ry="7" fill="none" stroke="{lighten(col, .4)}" stroke-width="1.6"/>'
                  f'<path d="M-9 74H9L13 100H-13Z" class="{k}"/><path d="M-30 100H30L35 114H-35Z" class="{k}"/>'
                  f'<rect x="{-pw / 2}" y="114" width="{pw}" height="24" rx="4" class="{k}"/>'
                  f'<path d="M-24 14C-24 40-14 58 0 64" fill="none" stroke="#fff" stroke-opacity=".28" stroke-width="3" stroke-linecap="round"/>'
                  + c.text(.8, 130.8, plate, "m", 11.5, lighten(col, .55), "middle", ov=False, track=False)
                  + c.text(0, 130, plate, "m", 11.5, "#2A1D06" if tn != "locked" else "#0F1012", "middle", ov=False, track=False))
        c.add(f'<g transform="translate({n(cx)} 142)"><g class="bob" style="animation-delay:-{n(i * 0.7)}s">{trophy}</g></g>')
        # label + progress
        val = "n/a" if v is None else (f"{v:g}" if key == "years" else f"{v:,}")
        c.add(c.text(cx, 412, val, "b8", 34, col if tn != "locked" else MUTED, "middle"))
        c.add(c.text(cx, 436, label.upper(), "m", 12.5, MUTED, "middle"))
        nxt = th[t] if t < 3 else None
        prog = 1.0 if nxt is None else (0 if v is None else min(1, v / nxt))
        c.add(f'<rect x="{n(cx - 56)}" y="452" width="112" height="6" rx="3" fill="#202328"/>'
              f'<rect class="pb" x="{n(cx - 56)}" y="452" width="{n(max(0, 112 * prog))}" height="6" rx="3" fill="{TIER_COL[TIERS[min(3, t + 1)]] if nxt else TIER_COL["gold"]}" style="animation-delay:{n(i * .12)}s"/>')
        msg = "top tier reached" if nxt is None else f"next: {TIERS[t + 1]} at {nxt:g}"
        c.add(c.text(cx, 480, msg, "m", 11.5, MUTED, "middle"))
    c.add("</g>")
    c.style(".bob,.pb{transform-box:fill-box}.pb{transform-origin:left center}")
    c.motion(""".bob{animation:bob 4.6s ease-in-out infinite}@keyframes bob{0%,100%{transform:translateY(0)}50%{transform:translateY(-9px)}}
.pb{animation:pbg 8s ease-out infinite both}@keyframes pbg{0%{transform:scaleX(0)}18%,92%{transform:scaleX(1)}100%{transform:scaleX(0)}}""")
    return c


# --------------------------------------------------------------------------- 9. achievements
GLYPHS = {  # original line glyphs on a 24x24 grid
    "pull-shark": "M3 19c5 0 8-5 9-15 3 5 6 9 9 10M3 21c3 1 6 0 9-2s6-3 9-2",
    "quickdraw": "M13.5 2.5 5.5 13.5h6l-1.5 8 8.5-12h-6z",
    "yolo": "M5 5h14v14H5zM9 9h.1M15 9h.1M12 12h.1M9 15h.1M15 15h.1",
    "galaxy-brain": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7.5a4.5 4.5 0 1 0 4.5 4.5 2.2 2.2 0 1 0-2.2-2.2",
    "starstruck": "M12 3l2.7 5.6 6.1.8-4.4 4.3 1 6.1L12 17l-5.4 2.8 1-6.1-4.4-4.3 6.1-.8z",
    "pair-extraordinaire": "M8 9.5a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM16 9.5a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM2.5 20c0-4 2.5-6.5 5.5-6.5s5.500 2.500 5.500 6.500M10.500 20c0-4 2.500-6.500 5.500-6.500s5.500 2.500 5.500 6.500",
    "heart-on-your-sleeve": "M12 20.5C4.500 15 3 10 6.200 6.800 8.700 4.600 11 6 12 7.800 13 6 15.300 4.600 17.800 6.800 21 10 19.500 15 12 20.500z",
    "public-sponsor": "M12 20.500C4.500 15 3 10 6.200 6.800 8.700 4.600 11 6 12 7.800 13 6 15.300 4.600 17.800 6.800 21 10 19.500 15 12 20.500z",
    "arctic-code-vault-contributor": "M12 2.500v19M3.800 7.200l16.400 9.600M3.800 16.800l16.400-9.600M9.500 4.500 12 7l2.500-2.500M9.500 19.500 12 17l2.500 2.500",
    "mars-2020-contributor": "M12 5.500a6.500 6.500 0 1 0 0 13 6.500 6.500 0 0 0 0-13zM2.500 14.500c4 2.800 15.500-1 19-5.500",
    "open-sourcerer": "M6 3.500v17M6 9a4 4 0 0 0 4 4h4a4 4 0 0 1 4 4M6 5.500a2 2 0 1 0 0-.1M18 19.500a2 2 0 1 0 0-.1",
    "developer-program-member": "M8 7l-5 5 5 5M16 7l5 5-5 5M13.500 5l-3 14",
    "security-advisory-credit": "M12 2.500l8 3v6.500c0 5-3.500 8-8 9.500-4.500-1.500-8-4.500-8-9.500V5.500zM8.500 12l2.500 2.500 4.500-5",
    "highlight": "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.500 2.500M15.500 15.500 18 18M18 6l-2.500 2.500M8.500 15.500 6 18",
}
GLYPH_DEFAULT = "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 8v8M8 12h8"
TIER_ACCENT = {"x2": "#D08A55", "x3": "#C6CCD4", "x4": "#F2C14E"}


def card_achievements(D: dict) -> Card:
    status, items = D["achievements"]
    cols_n = 8
    rows = max(1, math.ceil(len(items) / cols_n))
    H = 150 + rows * 196 if items else 270
    c = Card("achievements", W_FULL, H, "GitHub achievements as hexagon badges")
    c.add(c.frame())
    c.add(c.text(40, 54, "GitHub Achievements", "b8", 28, TEXT))
    c.add(c.text(40, 78, f"github.com/{USER}?tab=achievements · read at build time", "m", 13, MUTED))
    if not items:
        msg = {"empty": "No achievements earned yet", "unavailable": "Achievements unavailable right now"}[status if status != "ok" else "empty"]
        sub = ("This card refreshes daily and fills in as badges are earned." if status == "empty"
               else "The achievements page could not be read during this build; nothing is shown rather than guessed.")
        c.add(f'<polygon points="{" ".join(f"{n(640 + 30 * math.cos(math.radians(30 + 60 * k)))},{n(160 + 30 * math.sin(math.radians(30 + 60 * k)))}" for k in range(6))}" fill="none" stroke="{BORDER}" stroke-width="2" stroke-dasharray="4 5"/>')
        c.add(c.text(640, 230, msg, "b7", 20, MUTED, "middle"))
        c.add(c.text(640, 254, sub, "m", 12, MUTED, "middle"))
        return c
    R = 50
    for i, it in enumerate(items):
        r_, k_ = divmod(i, cols_n)
        in_row = min(cols_n, len(items) - r_ * cols_n)
        cx = W_FULL / 2 + (k_ - (in_row - 1) / 2) * 148
        cy = 168 + r_ * 196
        acc = TIER_ACCENT.get(it["tier"], SAGE)
        hexp = " ".join(f"{n(R * math.cos(math.radians(30 + 60 * j)))},{n(R * math.sin(math.radians(30 + 60 * j)))}" for j in range(6))
        hexi = " ".join(f"{n((R - 7) * math.cos(math.radians(30 + 60 * j)))},{n((R - 7) * math.sin(math.radians(30 + 60 * j)))}" for j in range(6))
        glyph = GLYPHS.get(it["slug"], GLYPH_DEFAULT)
        chip = ""
        if it["tier"]:
            cw = FONTS.width("b8", it["tier"], 13) + 14
            chip = (f'<rect x="{n(R * .55)}" y="{n(-R - 4)}" width="{n(cw)}" height="20" rx="10" fill="{acc}"/>'
                    + c.text(R * .55 + cw / 2, -R + 10.5, it["tier"], "b8", 13, INK, "middle", ov=False, track=False))
        name_lines = FONTS.wrap("b7", it["title"], 14, 136)[:2]
        names = "".join(c.text(0, R + 34 + li * 18, ln, "b7", 14, TEXT, "middle", track=False) for li, ln in enumerate(name_lines))
        c.add(f'<g transform="translate({n(cx)} {n(cy)})"><g class="hx" style="animation-delay:{n(i * .12)}s"><g class="hf" style="animation-delay:{n(2 + (i * 1.7) % 9)}s">'
              f'<polygon points="{hexp}" fill="{acc}" fill-opacity=".14" stroke="{acc}" stroke-width="3" stroke-linejoin="round"/>'
              f'<polygon points="{hexi}" fill="{PANEL}" stroke="{acc}" stroke-opacity=".35" stroke-linejoin="round"/>'
              f'<g transform="translate(-26 -26) scale(2.17)"><path d="{glyph}" fill="none" stroke="{acc}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></g>'
              f'{chip}</g></g>{names}</g>')
    c.style(".hx,.hf{transform-box:fill-box;transform-origin:center}")
    c.motion(""".hx{animation:hxin 1s cubic-bezier(.2,.9,.3,1.2) both}@keyframes hxin{from{opacity:0;transform:rotate(-150deg) scale(.1)}to{opacity:1;transform:none}}
.hf{animation:hflip 12s ease-in-out infinite}@keyframes hflip{0%,86%{transform:scaleX(1)}90%{transform:scaleX(.04)}94%,100%{transform:scaleX(1)}}""")
    return c


# --------------------------------------------------------------------------- 10. competitive programming
def next_milestone(v: int) -> int:
    return (v // 100 + 1) * 100


def card_competitive(D: dict) -> Card:
    plats = PLATFORMS
    k = len(plats)
    gap, cw = 24, (W_FULL - 24 * (k - 1)) / k
    ch = 216
    c = Card("competitive", W_FULL, ch + 16, "Competitive programming progress")
    cuts = []
    for i, pf in enumerate(plats):
        x, y = i * (cw + gap), 8
        col = ACCENT[pf["color"]]
        c.d(f'<clipPath id="cp{i}"><rect x="{n(x)}" y="{y}" width="{n(cw)}" height="{ch}" rx="{RADIUS}"/></clipPath>')
        c.d(f'<linearGradient id="sh{i}" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".45"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
        solved, goal = pf["solved"], next_milestone(pf["solved"])
        bw = min(cw - 80, 560)
        host = pf["url"].replace("https://", "").rstrip("/")
        inner = (f'<rect x="{n(x)}" y="{y}" width="{n(cw)}" height="{ch}" rx="{RADIUS}" fill="{col}"/>'
                 + logo(pf["icon"], x + cw - 150, y + ch / 2 + 6, 250, INK, ' opacity=".12"')
                 + f'<g class="cpc" style="animation-delay:-{n(i * 1.3)}s">'
                 + f'<circle cx="{n(x + 68)}" cy="{y + 50}" r="28" fill="{INK}" fill-opacity=".1"/>' + logo(pf["icon"], x + 68, y + 50, 32, INK)
                 + c.text(x + 112, y + 63, pf["name"], "b8", 38, INK)
                 + c.text(x + 40, y + 144, f"{solved}", "b8", 72, INK)
                 + c.text(x + 40 + FONTS.width("b8", f"{solved}", 72) + 14, y + 144, "problems solved", "b7", 24, INK)
                 + f'<rect x="{n(x + 40)}" y="{y + 170}" width="{n(bw)}" height="12" rx="6" fill="{INK}" fill-opacity=".16"/>'
                 + f'<rect class="cpb" x="{n(x + 40)}" y="{y + 170}" width="{n(bw * solved / goal)}" height="12" rx="6" fill="{INK}"/>'
                 + c.text(x + 40 + bw + 14, y + 181, f"{solved} / {goal} · next milestone", "m", 13, INK)
                 + c.text(x + cw - 36, y + 50, host, "m", 14, INK, "end")
                 + "</g>"
                 + f'<g clip-path="url(#cp{i})"><rect class="shine" x="{n(x - 200)}" y="{y}" width="160" height="{ch}" fill="url(#sh{i})" style="animation-delay:{n(i * .9)}s"/></g>')
        cuts.append(inner)
    c.add("".join(cuts))
    c.style(".cpb{transform-box:fill-box;transform-origin:left center}")
    c.motion(f""".cpc{{animation:float 5s ease-in-out infinite}}@keyframes float{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY(-4px)}}}}
.cpb{{animation:grow 8s cubic-bezier(.2,.9,.3,1) infinite both}}@keyframes grow{{0%{{transform:scaleX(0)}}16%,92%{{transform:scaleX(1)}}100%{{transform:scaleX(0)}}}}
.shine{{animation:shine 6s ease-in-out infinite}}@keyframes shine{{0%,55%{{transform:translateX(0);opacity:0}}60%{{opacity:1}}85%{{transform:translateX({n(cw + 400)}px);opacity:1}}86%,100%{{transform:translateX({n(cw + 400)}px);opacity:0}}}}""")
    return c


# --------------------------------------------------------------------------- 11. projects
ICON_REPO = "M5 4.5A2.5 2.5 0 0 1 7.500 2H19v15H7.500a1.500 1.500 0 0 0 0 3H19M5 4.500V20"
TECH_TITLE = {"jsonwebtokens": "JWT", "springboot": "Spring Boot", "scikitlearn": "scikit-learn", "fastapi": "FastAPI",
              "mysql": "MySQL", "postgresql": "PostgreSQL", "pandas": "Pandas", "react": "React", "java": "Java", "python": "Python"}


def project_state(p: dict, D: dict):
    """-> (url or None, public_verified). URL only when explicitly supplied or found among public repos."""
    url = PROJECT_URLS.get(p["key"])
    for r in D.get("repos", []):
        nm = re.sub(r"[^a-z0-9]", "", r["name"].lower())
        if not r["private"] and any(m in nm for m in p["match"]):
            return (url or r["url"]), True
    return url, False


def draw_project(c: Card, p: dict, D: dict, x, y, w, h, idx):
    col = ACCENT[p["color"]]
    url, public = project_state(p, D)
    cid = c.nid("pc")
    c.d(f'<clipPath id="{cid}"><rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="{RADIUS}"/></clipPath>')
    c.d(f'<linearGradient id="ps{idx}" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".4"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    pad = 30
    out = [f'<g class="pj" style="animation-delay:-{n(idx * 1.1)}s"><rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="{RADIUS}" fill="{col}"/>',
           f'<g transform="translate({n(x + w - 150)} {n(y + h - 150)}) scale(6.2)" opacity=".1"><path d="{ICON_REPO}" fill="none" stroke="{INK}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></g>',
           f'<g transform="translate({n(x + pad)} {n(y + 28)})"><path d="{ICON_REPO}" transform="scale(.9)" fill="none" stroke="{INK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></g>']
    chip = "Public" if public else "Featured"
    cwid = FONTS.width("m", chip, 12.5) + 24
    out.append(f'<rect x="{n(x + w - pad - cwid)}" y="{n(y + 26)}" width="{n(cwid)}" height="26" rx="13" fill="none" stroke="{INK}" stroke-opacity=".55"/>'
               + c.text(x + w - pad - cwid / 2, y + 44, chip, "m", 12.5, INK, "middle"))
    if url:
        ax, ay = x + w - pad - cwid - 30, y + 39
        out.append(f'<path d="M{n(ax - 7)} {n(ay + 7)}L{n(ax + 7)} {n(ay - 7)}M{n(ax - 2)} {n(ay - 7)}H{n(ax + 7)}V{n(ay + 2)}" fill="none" stroke="{INK}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>')
    name_lines = FONTS.wrap("b8", p["name"], 31, w - 2 * pad)
    for li, ln in enumerate(name_lines[:2]):
        out.append(c.text(x + pad, y + 96 + li * 36, ln, "b8", 31, INK))
    dy = y + 96 + (len(name_lines[:2]) - 1) * 36 + 34
    for li, ln in enumerate(FONTS.wrap("b5", p["card_desc"], 16, w - 2 * pad)[:2]):
        out.append(c.text(x + pad, dy + li * 22, ln, "b5", 16, INK))
    lang = p["lang"]
    lw = FONTS.width("b7", lang, 13.5) + 40
    py = y + 208
    out.append(f'<rect x="{n(x + pad)}" y="{n(py)}" width="{n(lw)}" height="28" rx="14" fill="{INK}"/><circle cx="{n(x + pad + 17)}" cy="{n(py + 14)}" r="5" fill="{col}"/>'
               + c.text(x + pad + 30, py + 19, lang, "b7", 13.5, col))
    cx_, cy_ = x + pad, y + 252
    for t in p["tech"]:
        label = TECH_TITLE.get(t, ICONS[t]["title"] if t in ICONS else t)
        has = t in ICONS
        wd = FONTS.width("b7", label, 13) + 24 + (22 if has else 0)
        if cx_ + wd > x + w - pad:
            cx_, cy_ = x + pad, cy_ + 36
        out.append(f'<rect x="{n(cx_)}" y="{n(cy_)}" width="{n(wd)}" height="28" rx="14" fill="{INK}" fill-opacity=".12"/>'
                   + (logo(t, cx_ + 18, cy_ + 14, 15, INK) if has else "")
                   + c.text(cx_ + 12 + (22 if has else 0), cy_ + 19, label, "b7", 13, INK))
        cx_ += wd + 8
    out.append(f'<g clip-path="url(#{cid})"><rect class="shine" x="{n(x - 220)}" y="{n(y)}" width="160" height="{n(h)}" fill="url(#ps{idx})" style="animation-delay:{n(idx * .8)}s"/></g></g>')
    c.add("".join(out))


PROJ_MOTION = (".pj{animation:float 5.5s ease-in-out infinite}@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-4px)}}"
               ".shine{animation:shine 7s ease-in-out infinite}@keyframes shine{0%,50%{transform:translateX(0);opacity:0}55%{opacity:1}"
               "80%{transform:translateX(900px);opacity:1}81%,100%{transform:translateX(900px);opacity:0}}")


def card_projects(D: dict) -> Card:
    PW, PH, G = 628, 340, 24
    c = Card("projects", W_FULL, 2 * PH + G + 16, "Four featured projects")
    for i, p in enumerate(PROJECTS):
        draw_project(c, p, D, (i % 2) * (PW + G), 8 + (i // 2) * (PH + G), PW, PH, i)
    c.motion(PROJ_MOTION)
    return c


def project_single(i: int):
    def build(D: dict) -> Card:
        c = Card(f"project-{i + 1}", 628, 356, f"Project: {PROJECTS[i]['name']}")
        draw_project(c, PROJECTS[i], D, 0, 8, 628, 340, i)
        c.motion(PROJ_MOTION)
        return c
    return build


# --------------------------------------------------------------------------- 12. links + footer
def social_button(key: str):
    label, url, icon = LINKS[key]
    acc = {"github": SAGE, "linkedin": BLUSH, "leetcode": BUTTER}.get(key, TANG)

    def build(D: dict) -> Card:
        w, h = 260, 68
        c = Card(f"social-{key}", w, h, f"{label} profile link")
        tw = FONTS.width("b7", label, 18)
        total = 28 + 14 + tw
        x0 = (w - total) / 2
        c.add(f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="14" fill="{PANEL}" stroke="{BORDER}"/>')
        c.add(logo(icon, x0 + 14, 31, 26, brand_on_dark(icon)) + c.text(x0 + 42, 38, label, "b7", 18, TEXT))
        c.add(f'<line class="glow" x1="34" y1="56" x2="{w - 34}" y2="56" stroke="{acc}" stroke-width="8" stroke-linecap="round" opacity=".18"/>'
              f'<line class="ul" x1="34" y1="56" x2="{w - 34}" y2="56" stroke="{acc}" stroke-width="2.4" stroke-linecap="round"/>')
        c.style(".ul,.glow{transform-box:fill-box;transform-origin:center}")
        c.motion(".ul{animation:ul 3.2s ease-in-out infinite}@keyframes ul{0%,100%{transform:scaleX(.45)}50%{transform:scaleX(1)}}"
                 ".glow{animation:gl 3.2s ease-in-out infinite}@keyframes gl{0%,100%{opacity:.08;transform:scaleX(.45)}50%{opacity:.32;transform:scaleX(1)}}")
        return c
    return build


FOOTER_TEXT = "Thanks for stopping by — let's build something that scales."


def card_footer(D: dict) -> Card:
    c = Card("footer", W_FULL, 130, "Thanks for stopping by - let's build something that scales.")
    c.add(c.frame())
    fs = 26
    adv = FONTS.width("m", "a", fs)
    tw = FONTS.width("m", FOOTER_TEXT, fs)
    x0 = (W_FULL - tw - adv) / 2
    y = 70
    nst = len(FOOTER_TEXT)
    c.add(c.text(x0, y, FOOTER_TEXT, "m", fs, TEXT)
          + f'<rect class="fcov" x="{n(x0 - 2)}" y="{y - 30}" width="{n(tw + 6)}" height="44" fill="{BG}"/>'
          + f'<g class="fcur"><rect class="fblk" x="{n(x0 + 2)}" y="{y - 24}" width="{n(adv * .62)}" height="31" fill="{TANG}"/></g>')
    c.add(c.text(W_FULL / 2, 108, f"© {TODAY.year} {PROFILE['name']} · cards generated by profile/render.py", "m", 12, MUTED, "middle"))
    c.style(f".fcov{{transform-origin:{n(x0 + tw + 4)}px 0;transform:scaleX(0)}}.fcur{{transform:translateX({n(tw)}px)}}")
    c.motion(f"""@keyframes fty{{0%{{transform:scaleX(1);animation-timing-function:steps({nst},end)}}42%{{transform:scaleX(0)}}88%{{transform:scaleX(0);animation-timing-function:steps({nst},start)}}98%,100%{{transform:scaleX(1)}}}}
@keyframes ftc{{0%{{transform:translateX(0);animation-timing-function:steps({nst},end)}}42%{{transform:translateX({n(tw)}px)}}88%{{transform:translateX({n(tw)}px);animation-timing-function:steps({nst},start)}}98%,100%{{transform:translateX(0)}}}}
.fcov{{animation:fty 12s linear infinite both}}.fcur{{animation:ftc 12s linear infinite both}}
.fblk{{animation:blink 1s steps(2,start) infinite}}@keyframes blink{{50%{{opacity:0}}}}""")
    return c


# =========================================================================== README, workflow, validation, driver
def write_readme(cards: list[Card]) -> Path:
    have = {c.name for c in cards}
    img = lambda name, w, alt: f'<img src="profile/cards/{name}.svg" width="{w}" alt="{esc(alt)}" />'  # noqa: E731
    badge = (f'<img src="https://komarev.com/ghpvc/?username={USER}&amp;label=PROFILE+VIEWS&amp;color=FF8A3D&amp;style=flat-square" '
             f'alt="Profile views" />')
    if all(f"project-{i + 1}" in have for i in range(len(PROJECTS))):
        proj = []
        for i, pr in enumerate(PROJECTS):
            im = img(f"project-{i + 1}", "49%", pr["name"])
            proj.append(f'<a href="{PROJECT_URLS[pr["key"]]}">{im}</a>' if PROJECT_URLS.get(pr["key"]) else im)
        proj_html = f'<p align="center">\n{proj[0]}\n{proj[1]}\n<br />\n{proj[2]}\n{proj[3]}\n</p>'
    else:
        proj_html = f'<p align="center">\n{img("projects", "100%", "Featured projects")}\n</p>'
    nlinks = len(LINKS)
    bw = "13.4%" if nlinks >= 7 else f"{min(20, int(94 / nlinks))}%"
    btns = "\n".join(f'<a href="{u}"><img src="profile/cards/social-{k}.svg" width="{bw}" alt="{esc(lbl)}" /></a>' for k, (lbl, u, _) in LINKS.items())
    full = lambda name, alt: f'<p align="center">\n{img(name, "100%", alt)}\n</p>'  # noqa: E731
    md = f"""<!-- Generated by profile/render.py - edit the script, not this file. -->
<p align="center">
{img("header", "100%", f"{PROFILE['name']} - AI/ML and Software Developer")}
<br />
{badge}
</p>

{full("about", "About me as a chat conversation")}

{full("tech-stack", "Tech stack on three rotating rings")}

<p align="center">
{img("github-stats", "49%", "GitHub stats")}
{img("languages", "49%", "Most used languages")}
</p>

{full("streak", "Contribution streak")}

{full("contribution-tetris", "Contribution Tetris")}

{full("activity", "Contribution activity, last 60 days")}

{full("trophies", "Trophy cabinet")}

{full("achievements", "GitHub achievements")}

{full("competitive", "Competitive programming")}

{proj_html}

<p align="center">
{btns}
</p>

{full("footer", "Thanks for stopping by - let's build something that scales.")}
"""
    path = REPO_ROOT / "README.md"
    path.write_text(md, encoding="utf-8")
    return path


WORKFLOW = """name: profile-cards

on:
  schedule:
    - cron: "17 3 * * *"      # daily, 03:17 UTC
  workflow_dispatch:
  push:
    paths:
      - "profile/**"
      - "!profile/cards/**"

permissions:
  contents: write

concurrency:
  group: profile-cards
  cancel-in-progress: true

jobs:
  render:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install dependencies
        run: pip install fonttools pillow

      - name: Render cards
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: python profile/render.py

      - name: Commit changed cards
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git add profile/cards
          if git diff --cached --quiet; then
            echo "No card changes."
          else
            git commit -m "chore: refresh profile cards"
            git push
          fi
"""


def write_workflow() -> Path:
    path = REPO_ROOT / ".github" / "workflows" / "profile-cards.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(WORKFLOW, encoding="utf-8")
    return path


def validate(cards: list[Card], svgs: dict[str, str]) -> tuple[list[str], list[str]]:
    errors, warns = [], []
    for c in cards:
        s = svgs[c.name]
        tag = f"{c.name}.svg"
        try:
            root = ET.fromstring(s)
        except ET.ParseError as e:
            errors.append(f"{tag}: invalid XML ({e})")
            continue
        if (root.get("width"), root.get("height"), root.get("viewBox")) != (str(c.w), str(c.h), f"0 0 {c.w} {c.h}"):
            errors.append(f"{tag}: width/height/viewBox mismatch")
        if re.search(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", s):
            errors.append(f"{tag}: unescaped ampersand")
        if re.search(r"<script|javascript:|@import|<foreignObject|url\(\s*['\"]?https?:|href=\"https?:", s):
            errors.append(f"{tag}: forbidden construct (script / external reference)")
        ids = set(re.findall(r'\sid="([^"]+)"', s))
        refs = set(re.findall(r"url\(#([^)]+)\)", s)) | set(re.findall(r'href="#([^"]+)"', s))
        if refs - ids:
            errors.append(f"{tag}: dangling references {sorted(refs - ids)}")
        kf = set(re.findall(r"@keyframes ([\w-]+)", s))
        used = set(re.findall(r"animation:\s*([A-Za-z_][\w-]*)", s))
        if used - kf:
            errors.append(f"{tag}: animation without @keyframes {sorted(used - kf)}")
        if STATIC and ("<animate" in s or "@keyframes" in s):
            errors.append(f"{tag}: animation present in STATIC mode")
        if "prefers-reduced-motion" not in s and not STATIC and ("@keyframes" in s):
            errors.append(f"{tag}: animated but no prefers-reduced-motion handling")
        for m in re.finditer(r"data:font/woff;base64,([A-Za-z0-9+/=]+)", s):
            try:
                f = TTFont(io.BytesIO(base64.b64decode(m.group(1))))
                if not f.getBestCmap():
                    errors.append(f"{tag}: embedded font has no glyphs")
            except Exception as e:  # noqa: BLE001
                errors.append(f"{tag}: embedded font unreadable ({e})")
        for m in re.finditer(r"data:image/(?:jpeg|png);base64,([A-Za-z0-9+/=]+)", s):
            try:
                Image.open(io.BytesIO(base64.b64decode(m.group(1)))).verify()
            except Exception as e:  # noqa: BLE001
                errors.append(f"{tag}: embedded image unreadable ({e})")
        for (x0, x1, y0, y1, txt, _) in c.boxes:
            if x0 < 6 or x1 > c.w - 6:
                warns.append(f"{tag}: text leaves the card: {txt!r} ({x0:.0f}..{x1:.0f})")
        bx = [b for b in c.boxes if b[5]]
        for i in range(len(bx)):
            for j in range(i + 1, len(bx)):
                a, b = bx[i], bx[j]
                if min(a[1], b[1]) - max(a[0], b[0]) > 2 and min(a[3], b[3]) - max(a[2], b[2]) > 3:
                    warns.append(f"{tag}: text overlap {a[4]!r} / {b[4]!r}")
    readme = (REPO_ROOT / "README.md").read_text() if (REPO_ROOT / "README.md").exists() else ""
    for rel in re.findall(r'src="(profile/cards/[^"]+)"', readme):
        if not (REPO_ROOT / rel).exists() and OUT.resolve() == (ROOT / "cards").resolve():
            errors.append(f"README references missing file {rel}")
    return errors, warns


def builders() -> list:
    b = [card_header, card_about, card_tech, card_stats, card_languages, card_streak, card_tetris, card_activity,
         card_trophies, card_achievements, card_competitive, card_projects]
    b += [project_single(i) for i, pr in enumerate(PROJECTS) if PROJECT_URLS.get(pr["key"])]
    b += [social_button(k) for k in LINKS]
    b.append(card_footer)
    return b


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.svg"):
        old.unlink()
    D = load_data()
    D["av"] = avatar_assets(D)
    cards = [b(D) for b in builders()]
    svgs = {c.name: c.render() for c in cards}
    for name, svg in svgs.items():
        (OUT / f"{name}.svg").write_text(svg, encoding="utf-8")
    if OUT.resolve() == (ROOT / "cards").resolve() and not STATIC:
        write_readme(cards)
        write_workflow()
    errors, warns = validate(cards, svgs)
    kb = sum(len(v) for v in svgs.values()) / 1024
    log(f"rendered {len(cards)} cards ({kb:.0f} KB){' [STATIC]' if STATIC else ''} -> {OUT}")
    for w in warns:
        log("  warn: " + w)
    for e in errors:
        log("  ERROR: " + e)
    if errors:
        sys.exit(1)
    return D, cards


if __name__ == "__main__":
    main()
