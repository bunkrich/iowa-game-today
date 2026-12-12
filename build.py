#!/usr/bin/env python3
"""Iowa Game Today: static site builder (code-only, no AI in the loop).

Reads data/config.json + data/games.json, writes the site to dist/,
and appends an honest run-log line to data/run-log.jsonl.

  python3 build.py              # production build (clean URLs like /football/)
  python3 build.py --preview    # links end in index.html, for file previews
  python3 build.py --now 2026-12-01T13:00:00Z   # pretend it's this time (tests)
"""
import argparse, json, os, re, shutil, sys, hashlib
from urllib.parse import quote
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

# iOS-style share glyph for the icon-only Share buttons
SHARE_ICON = '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12"/><path d="M7.5 7.5 12 3l4.5 4.5"/><path d="M8 10H6.5A1.5 1.5 0 0 0 5 11.5v8A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5v-8A1.5 1.5 0 0 0 17.5 10H16"/></svg>'

ROOT = Path(__file__).parent
DATA, SRC, DIST = ROOT / "data", ROOT / "src", ROOT / "dist"

ap = argparse.ArgumentParser()
ap.add_argument("--preview", action="store_true")
ap.add_argument("--now")
args = ap.parse_args()

cfg = json.loads((DATA / "config.json").read_text())
db = json.loads((DATA / "games.json").read_text())
SOURCES, GAMES = db["sources"], db["games"]
SERVICES = json.loads((DATA / "services.json").read_text()) if (DATA / "services.json").exists() else {"outlets": {}}
LOCAL_TV = json.loads((DATA / "local_tv.json").read_text()) if (DATA / "local_tv.json").exists() else {"markets": {}}
PLAY_MARK = '<svg viewBox="0 0 10 10" width="12" height="12"><path d="M2 1 L9 5 L2 9 Z" fill="#07070A"/></svg>'
# Anton's letter widths (in em), so the card can size the big channel, score and app name to fit its cell
# at any screen width (styles.css divides the cell's width by this number). Look only: no data in here.
ANTON_EM = {' ': 0.234, '&': 0.52, "'": 0.214, '(': 0.291, ')': 0.291, '+': 0.355, ',': 0.236, '-': 0.311, '.': 0.229, '/': 0.405,
            '0': 0.494, '1': 0.331, '2': 0.494, '3': 0.494, '4': 0.494, '5': 0.494, '6': 0.494, '7': 0.494, '8': 0.494, '9': 0.494,
            ':': 0.242, '?': 0.492, 'A': 0.485, 'B': 0.479, 'C': 0.474, 'D': 0.493, 'E': 0.412, 'F': 0.399, 'G': 0.485, 'H': 0.499,
            'I': 0.227, 'J': 0.466, 'K': 0.472, 'L': 0.397, 'M': 0.746, 'N': 0.498, 'O': 0.486, 'P': 0.472, 'Q': 0.494, 'R': 0.477,
            'S': 0.461, 'T': 0.396, 'U': 0.474, 'V': 0.469, 'W': 0.712, 'X': 0.484, 'Y': 0.446, 'Z': 0.41, 'a': 0.483, 'b': 0.501,
            'c': 0.491, 'd': 0.498, 'e': 0.488, 'f': 0.28, 'g': 0.504, 'h': 0.505, 'i': 0.243, 'j': 0.263, 'k': 0.491, 'l': 0.248,
            'm': 0.758, 'n': 0.499, 'o': 0.497, 'p': 0.501, 'q': 0.498, 'r': 0.347, 's': 0.475, 't': 0.305, 'u': 0.499, 'v': 0.461,
            'w': 0.696, 'x': 0.459, 'y': 0.461, 'z': 0.386, '·': 0.234, '–': 0.311, '’': 0.232}
HOME = ZoneInfo(cfg["home_tz"])
VIEW = ZoneInfo(cfg["default_viewer_tz"])
NOW = (datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now
       else datetime.now(timezone.utc))
TODAY = NOW.astimezone(HOME).date()
SPORTS = {s["id"]: s for s in cfg["sports"]}
SITE = cfg["site_name"]
BASE_URL = f"https://{cfg['domain']}"
warnings, errors = [], []

# ---------- helpers ----------
def e(s): return escape(str(s), quote=True)

def kickoff(g):
    if not g.get("date") or not g["time"].get("value"): return None
    d = datetime.fromisoformat(f"{g['date']}T{g['time']['value']}")
    return d.replace(tzinfo=HOME)

def game_date(g):
    return datetime.fromisoformat(g["date"]).date() if g.get("date") else None

def game_end(g):
    """Last day of the game or event (multi-day tournaments set end_date)."""
    return datetime.fromisoformat(g["end_date"]).date() if g.get("end_date") else game_date(g)

def on_day(g, d):
    return bool(g.get("date")) and game_date(g) <= d <= game_end(g)

# ---------- the rulebook: how sure are we? ----------
# Code decides a fact's status from its sources and when it was checked, so a
# hand edit can't call something Confirmed without the evidence behind it.
#   confirmed = Iowa's game notes list it, OR the network that owns the outlet
#               lists this exact game, OR two independent listings agree
#               (aggregators don't count, and a copy of a release isn't independent),
#               AND we checked it no more than CONFIRM_WINDOW days before the game.
#   listed    = a value with a source that doesn't meet that bar yet
#               ("FOX or FS1" style values are never confirmed: not decided yet).
#   tba       = no value. conflict = two current, specific listings disagree
#               (needs `alternatives` with their own sources).
CONFIRM_WINDOW = 14     # days before the game a confirming check still counts
STALE_DAYS = 2          # a game today/tomorrow whose last check is older than this is stale

def d_(s): return datetime.fromisoformat(s).date() if s else None

def owns(src, value):
    o = src.get("owns")
    return src["kind"] == "broadcaster" if o is None else (value in o)

def evidence(g, fact):
    """Why a fact can be Confirmed, or None. Pure function of sources + outlet."""
    srcs = [dict(SOURCES[s], id=s) for s in fact.get("sources", []) if s in SOURCES]
    ov = g["outlet"].get("value")
    if any(s["kind"] == "official_notes" for s in srcs): return "Iowa's game notes list it"
    if ov and any(s["kind"] == "broadcaster" and owns(s, ov) for s in srcs):
        return f"{ov}'s own listing has this game"
    indep = {s.get("origin", s["id"]) for s in srcs
             if s["kind"] != "aggregator" and not (s["kind"] == "broadcaster" and not owns(s, ov))}
    if len(indep) >= 2: return "two independent listings agree"
    return None

def derive(g, name):
    f = g[name]; gid = g["id"]
    if f.get("status") == "conflict":
        alts = [a for a in f.get("alternatives", []) if a.get("value") and a.get("sources")]
        if alts and f.get("value") and f.get("sources"): return "conflict", "two current listings disagree"
        warnings.append(f"RULE {gid} {name}: marked conflict but has no sourced alternative, shown as listed")
        return ("listed" if f.get("value") else "tba"), None
    if f.get("value") is None: return "tba", None
    if not f.get("sources"):
        warnings.append(f"RULE {gid} {name}: '{f['value']}' has no source")
        return "listed", None
    if name == "outlet" and " or " in f["value"]: return "listed", "network not decided yet"
    why = evidence(g, f); chk = d_(f.get("checked")); gd = game_date(g)
    if why and chk and gd and chk <= gd and (gd - chk).days <= CONFIRM_WINDOW:
        return "confirmed", why
    return "listed", (f"{why}, but our last check was too early to count" if why and chk else None)

def st(fact): return fact.get("_status", "tba")

def clock(dt):
    """6 PM / 6:30 PM — never 'p.m.'"""
    h = dt.hour % 12 or 12
    m = f":{dt.minute:02d}" if dt.minute else ""
    return f"{h}{m} {'AM' if dt.hour < 12 else 'PM'}"

# Day words ("Today", "Tonight", "Tomorrow") are NOT decided at build time: the nightly can start
# hours late, so a baked "Today" goes stale overnight. The HTML holds the plain date (never wrong),
# tagged with data-dw; app.js swaps in the day word from the visitor's clock (Iowa's date).
def plain_date(d, long=False):
    return d.strftime("%a, %b %-d" + (", %Y" if long else ""))

def dw(d, form="label", text=None, eve=False, long=False, tag="span", attrs=""):
    """A date app.js can turn into a day word. form: label | status | cap | lower | note (see app.js)."""
    return (f'<{tag}{attrs} data-dw="{d.isoformat()}" data-dw-form="{form}"{" data-dw-eve" if eve else ""}'
            f'{" data-dw-long" if long else ""}>{text if text is not None else plain_date(d, long)}</{tag}>')

def day_label(d, long=False):
    """HTML: the plain date, which app.js turns into Today / Tomorrow."""
    if d is None: return "Date TBA"
    return dw(d, long=long)

def day_range(g, long=False):
    """HTML: 'Sat, Mar 6' or 'Sat, Mar 6 – Sun, Mar 7' for multi-day events (app.js: 'Through tomorrow')."""
    a, b = game_date(g), game_end(g)
    if a is None or a == b: return day_label(a, long)
    return (f'<span data-dw-from="{a.isoformat()}" data-dw-to="{b.isoformat()}"{" data-dw-long" if long else ""}>'
            f'{plain_date(a)} – {plain_date(b, long)}</span>')

def time_html(g):
    k = kickoff(g)
    if not k and g["time"].get("display"): return f'<span class="time">{e(g["time"]["display"])}</span>'
    if not k: return '<span class="time tba">Time TBA</span>'
    v = k.astimezone(VIEW)
    iso = k.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f'<span class="time" data-start="{iso}">{clock(v)} {cfg["default_viewer_tz_label"]}'
            f' <span class="dim">· {clock(k)} {cfg["home_tz_label"]}</span></span>')

def matchup(g):
    if g.get("event"): return g["opponent"]
    if g["site"] == "away": return f"at {g['opponent']}"
    if g["site"] == "tba": return g["opponent"]
    return f"vs. {g['opponent']}"

def caps(t):
    """Title-case each word without str.title()'s "Men'S" problem."""
    return " ".join(w[:1].upper() + w[1:] for w in t.split())

def title_matchup(g):
    if g.get("event"): return f"Iowa at the {g['opponent']}"
    if g["site"] == "away": return f"Iowa at {g['opponent']}"
    if g["site"] == "tba": return f"Iowa {g['opponent'].lower()}"
    return f"Iowa vs. {g['opponent']}"

BADGE = {"confirmed": ("Confirmed", "ok"), "listed": ("Listed · not yet confirmed", "listed"),
         "tba": ("TBA", "tba"), "conflict": ("Sources disagree", "warn")}

def is_changed(fact):
    """A changed channel or time is flagged for 2 days."""
    chg_on = d_(fact.get("changed_on"))
    return bool(fact.get("changed_from")) and (chg_on is None or (TODAY - chg_on).days <= 2)

def badge(fact, short=False, past=False, bars_only=False):
    """The signal meter: four bars and the status word (styles.css lights the bars from the class:
    confirmed 4 gold, listed 2 gold, TBA none, sources disagree 4 red). The word always shows, so color
    is never the only signal; bars_only keeps the word for screen readers. Then the gray / blue chips."""
    label, cls = BADGE.get(fact.get("_status", fact.get("status", "tba")), BADGE["tba"])
    if short and cls == "listed": label = "Listed"
    if past and cls == "listed": label = "As listed before the game"
    if past and cls == "ok": label = "Confirmed before the game"
    out = (f'<span class="sig {cls}{" mini" if bars_only else ""}"><span class="sig-bars" aria-hidden="true"><i></i><i></i><i></i><i></i></span>'
           f'<span class="{"vh" if bars_only else "sig-w"}">{e(label)}</span></span>')
    if bars_only: return out
    if fact.get("_stale"): out += ' <span class="chip stale">Needs a fresh check</span>'
    if is_changed(fact): out += f' <span class="chip chg">Changed from {e(fact["changed_from"])}</span>'
    return out

def main_outlet(v):
    """The MAIN way to watch: the first one listed ('Peacock/NBCSN' -> 'Peacock', 'BTN and B1G+' -> 'BTN').
    The others still show in The details as 'Also on'. 'FOX or FS1' (not decided) stays as it is."""
    if not v or " or " in v: return v
    parts = [x.strip() for x in re.split(r"/| and ", v) if x.strip()]
    return parts[0] if parts else v

def also_on(v):
    """Every way to watch after the main one."""
    if not v or " or " in v: return []
    return [x.strip() for x in re.split(r"/| and ", v) if x.strip()][1:]

def outlet(g): return main_outlet(g["outlet"].get("value")) or "TBA"

def game_path(g):
    return f"{SPORTS[g['sport']]['slug']}/{g['id'].split('-', 1)[1]}/"

def is_final(g): return "result" in g

def is_past(g):
    """Ended before today and no score entered yet."""
    return bool(g.get("date")) and not is_final(g) and game_end(g) < TODAY

def score_text(g):
    r = g["result"]
    if r.get("text"): return r["text"]
    ot = f' ({r["ot"]})' if r.get("ot") else ""
    return f'{r["iowa"]}–{r["opp"]}{ot}'

def scored(g): return is_final(g) and "iowa" in g["result"]

def record(games):
    w = sum(1 for g in games if scored(g) and g["result"]["iowa"] > g["result"]["opp"])
    l = sum(1 for g in games if scored(g) and g["result"]["iowa"] < g["result"]["opp"])
    return w, l

# Rough game length, used only to flip the "On now" look in the browser.
# We don't have live data, so this is a scheduled window, never a score.
GAME_LEN = {"mbb": timedelta(hours=2, minutes=15), "wbb": timedelta(hours=2, minutes=15),
            "fb": timedelta(hours=3, minutes=45), "wr": timedelta(hours=2, minutes=30)}
VERB = {"fb": "Kicked off", "mbb": "Tipped off", "wbb": "Tipped off"}

def window_attrs(g):
    """data-live-start / data-live-end so app.js can mark a game as on now."""
    k = kickoff(g)
    if not k or is_final(g) or is_past(g): return ""   # in Results: no "On now" / "Likely final" pill
    z = lambda dt: dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    verb = VERB.get(g["sport"], "Started")
    return (f' data-live-start="{z(k)}" data-live-end="{z(k + GAME_LEN.get(g["sport"], timedelta(hours=3)))}"'
            f' data-verb="{verb}"')

def link(root, path):
    if args.preview: return root + (path + "index.html" if path.endswith("/") or path == "" else path)
    return "/" + path

def source_links(ids):
    bits = []
    for sid in ids:
        s = SOURCES.get(sid)
        if not s: errors.append(f"unknown source id {sid}"); continue
        bits.append(f'<a href="{e(s["url"])}" rel="nofollow noopener" target="_blank">{e(s["label"])}</a>')
    return ", ".join(bits) or "none yet"

# ---------- page shell ----------
CSS_V = hashlib.md5((SRC / "styles.css").read_bytes() + (SRC / "app.js").read_bytes()).hexdigest()[:8]

def check_day(g):
    """The newest date this game's channel or start time was checked (never a date in the future)."""
    dates = [d_(g.get(k, {}).get("checked")) for k in ("outlet", "time")]
    dates = [d for d in dates if d and d <= TODAY]
    return max(dates) if dates else None

def check_at(g):
    """The newest check of this game's channel or start time as a moment, when it was written with a time
    ("2026-12-11T09:12", Iowa time). A plain date has no time: None."""
    best = None
    for k in ("outlet", "time"):
        c = g.get(k, {}).get("checked") or ""
        if "T" not in c: continue
        dt = datetime.fromisoformat(c)
        dt = dt.replace(tzinfo=HOME) if dt.tzinfo is None else dt
        if dt.astimezone(HOME).date() <= TODAY and (best is None or dt > best): best = dt
    return best

def at_attr(g, name="data-at"):
    """The check time for the Checked pill (and the home card), only when it belongs to the newest check day."""
    at, day = check_at(g), check_day(g)
    return f' {name}="{iso(at)}"' if at and day and at.astimezone(HOME).date() == day else ""

def updated_pill(games=None, keep=False):
    """'Checked Dec 7' in the header: when this page's own game was last checked (a schedule page: the
    newest check of its games). It never borrows another game's date: with no check date the pill is
    hidden. On home app.js keeps it in step with the card on screen, so the hidden pill stays in the page
    (keep). The dot goes gray when that game needs a fresh check."""
    games = games or []
    dates = [d for d in (check_day(g) for g in games) if d]
    stale = len(games) == 1 and games[0]["outlet"].get("_stale")
    if not dates and not keep: return ""
    last = max(dates) if dates else None
    return (f'<span class="updated{" stale" if stale else ""}" data-pill title="When we last checked this game&#39;s channel or start time"'
            f'{"" if last else " hidden"}><i aria-hidden="true"></i><span class="u-w">Checked </span>'
            f'<span data-day="{last.isoformat() if last else ""}"{at_attr(games[0]) if len(games) == 1 else ""}>{last.strftime("%b %-d") if last else ""}</span></span>')

def nav_label(s):
    """Menu names: the full sport name (Men's basketball), as Brent asked on Dec 10."""
    return s["name"]

def page(path, title, desc, body, jsonld=None, noindex=False, body_class="", top_nav=True, pill_games=None):
    UPDATED_PILL = updated_pill(pill_games, keep=(body_class == "home"))
    depth = path.count("/")
    root = "/" if path == "404.html" else "../" * depth  # a 404 can be served at any depth
    canon = f"{BASE_URL}/{path}"
    an = cfg["analytics"]
    analytics = ""
    if an.get("cloudflare_token") or an.get("umami_website_id"):
        hosts = json.dumps(an.get("hosts", [cfg["domain"]]))
        analytics = ('<script>(()=>{let me=false;try{me=!!localStorage.getItem("umami.disabled")}catch(e){}'
                     f'if(me||!{hosts}.includes(location.hostname))return;')
        if an.get("cloudflare_token"):
            analytics += ('const c=document.createElement("script");c.defer=true;c.src="https://static.cloudflareinsights.com/beacon.min.js";'
                          f'c.dataset.cfBeacon=JSON.stringify({{token:"{an["cloudflare_token"]}"}});document.head.appendChild(c);')
        if an.get("umami_website_id"):
            analytics += ('const s=document.createElement("script");s.defer=true;s.src="https://cloud.umami.is/script.js";'
                          f's.dataset.websiteId="{an["umami_website_id"]}";s.dataset.domains="{",".join(an.get("hosts", []))}";document.head.appendChild(s);')
        analytics += '})();</script>'
    blocks = jsonld if isinstance(jsonld, list) else ([jsonld] if jsonld else [])
    ld = "".join(f'<script type="application/ld+json">{json.dumps(b)}</script>' for b in blocks)
    nav = "".join(f'<a href="{link(root, s["slug"] + "/")}"'
                  f'{' aria-current="page"' if path.startswith(s["slug"] + "/") else ""}>{e(nav_label(s))}</a>' for s in cfg["sports"])
    # iPad and desktop: the same links sit in the header, plus About (styles.css swaps the two menus)
    top_links = nav + f'<a href="{link(root, "about/")}"{' aria-current="page"' if path == "about/" else ""}>About</a>'
    robots = '<meta name="robots" content="noindex,nofollow">' if noindex else ""
    html = f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">{robots}<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{e(title)}</title><meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(canon)}"><meta name="theme-color" content="#07070A">
<meta name="google-site-verification" content="cJL3qqfIbMGr_6oLvdKYVmOojydIpRhFA3YKxfK2aZ4">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(canon)}"><meta property="og:type" content="website">
<meta property="og:image" content="{BASE_URL}/og.png"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(SITE)}: where to watch every Iowa game"><meta property="og:site_name" content="{e(SITE)}"><meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon.ico" sizes="48x48"><link rel="icon" href="{root}icon-192.png" type="image/png" sizes="192x192"><link rel="icon" href="{root}icon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="{root}apple-touch-icon.png"><link rel="manifest" href="{root}site.webmanifest"><meta name="apple-mobile-web-app-title" content="{e(SITE)}">
<link rel="preload" href="{root}anton.woff" as="font" type="font/woff" crossorigin>
<link rel="preload" href="{root}inter-tight.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{root}styles.css?v={CSS_V}">
<script>document.documentElement.classList.add("js")</script>
<script type="speculationrules">{{"prefetch":[{{"source":"document","where":{{"selector_matches":"nav a"}},"eagerness":"moderate"}}]}}</script>{ld}{analytics}
</head><body{f' class="{body_class}"' if body_class else ''}>
<a class="skip" href="#main">Skip to the games</a>
<header class="top"><a class="brand" href="{link(root, '')}"><span class="mark" aria-hidden="true">{PLAY_MARK}</span>{e(SITE)}</a>
<nav class="topnav" aria-label="Site">{top_links}</nav>
{UPDATED_PILL}</header>
{f'<nav class="sports" aria-label="Sports">{nav}</nav>' if top_nav else ''}
<main id="main">{body.replace("<!--NAV-->", f'<nav class="sports" aria-label="Sports">{nav}</nav>')}</main>
<footer><p>Page built <span data-checked="{NOW.strftime('%Y-%m-%dT%H:%M:%SZ')}">{NOW.astimezone(VIEW).strftime('%b %-d')} at {clock(NOW.astimezone(VIEW))} {cfg['default_viewer_tz_label']}</span>.
Channels can change, so every game shows how sure we are and where it came from.</p>
<p><a href="{link(root, 'report/')}">Report a correction</a> · <a href="{link(root, 'about/')}#badges">What the badges mean</a> · <a href="{link(root, 'about/')}">About</a></p>
<p>Independent fan guide. Not affiliated with the University of Iowa, the Big Ten or any network. We link to where to watch and never host streams.</p></footer>
<script src="{root}app.js?v={CSS_V}" defer></script>
</body></html>"""
    out = DIST / path / "index.html" if path.endswith("/") or path == "" else DIST / path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    return root

def root_for(path): return "../" * path.count("/")

# ---------- building blocks ----------
def sched_date(g, result=False):
    """A schedule row's date cell: 'Thu / Dec 10' on two lines ('Dec 7' for a result). The plain date is
    what the HTML holds; app.js turns it into Today / Tomorrow from the visitor's clock."""
    d = game_date(g)
    if d is None: return '<span class="sr-d">TBA</span>'
    text = d.strftime("%b %-d") if result else f'<span>{d.strftime("%a")}</span> <span>{d.strftime("%b %-d")}</span>'
    return dw(d, text=text, attrs=' class="sr-d"')

def row(g, root, more=False):
    """A schedule row on a sport page: date | opponent · tag over the start time | the channel with its small
    signal bars ('App only' under an app-only one). A finished game: date | opponent | W 67–66 and the
    channel it was on. `more` marks the rows app.js folds behind 'Show all N upcoming games'."""
    o = g["outlet"]; os_ = st(o); ch = outlet(g)
    tag = f'<span class="sr-g"> · {e(g["tag"])}</span>' if g.get("tag") else ""
    name = f'<span class="sr-o">{e(matchup(g))}{tag}</span>'
    href = link(root, game_path(g))
    if is_final(g) or is_past(g):
        if scored(g):
            wl = "w" if g["result"]["iowa"] > g["result"]["opp"] else "l"
            res = f'<span class="sr-s {wl}">{wl.upper()} {e(score_text(g))}</span>'
        elif is_final(g): res = f'<span class="sr-s txt">{e(score_text(g))}</span>'
        else: res = f'<span class="sr-s txt">{"Results coming" if g.get("event") else "Score coming"}</span>'
        aired = f'<span class="sr-a"><span class="vh">scheduled on </span>{e(ch)}</span>' if o.get("value") else '<span class="sr-a"></span>'
        return f'<a class="row srow res" href="{href}">{sched_date(g, True)}{name}<span class="sr-r">{res}{aired}</span></a>'
    kind = outlet_kind(o.get("value"))   # "App only" only when there is no TV way at all
    if os_ == "conflict": right = f'<span class="sr-c txt warn">{badge(o, bars_only=True)}Not settled</span>'
    elif os_ == "tba": right = '<span class="sr-c tba">TBA</span>'
    else:
        ao = '<span class="ao">App only</span>' if kind == "streaming" else ""
        cls = (" app" if kind == "streaming" else "") + (" long" if len(ch) >= 10 else "")
        right = f'<span class="sr-c{cls}"><span class="sr-n">{badge(o, bars_only=True)}{e(ch)}</span>{ao}</span>'
    when = f'{day_range(g)} · ' if g.get("date") and game_end(g) != game_date(g) else ""   # a multi-day event: its range
    return (f'<a class="row srow"{window_attrs(g)}{" data-more" if more else ""} href="{href}">{sched_date(g)}'
            f'<span class="sr-m">{name}<span class="sr-t">{when}{time_html(g)}</span></span>{right}</a>')

upcoming = sorted([g for g in GAMES if g.get("date") and not is_final(g) and game_end(g) >= TODAY],
                  key=lambda g: (g["date"], g["time"].get("value") or "99"))
finals = sorted([g for g in GAMES if is_final(g) or is_past(g)], key=lambda g: (g["date"], g["time"].get("value") or ""), reverse=True)
undated = [g for g in GAMES if not g.get("date")]

# ---------- home ----------
# The first screen answers one question for one game, full height (100svh):
# status → matchup → WATCH ON → the channel, huge → your time (Iowa time small)
# → "Stream it on…" (only when checked) → badge → one button → scroll cue.
# app.js picks which game card to show (on now > next up) and fills in the
# countdown and the viewer's own time, so a nightly build stays right all day.
STATUS_VERB = {"fb": "Kicks off", "mbb": "Tips off", "wbb": "Tips off", "wr": "Starts"}

def iso(dt): return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def outlet_parts(o):
    """'Peacock/NBCSN' and 'BTN and B1G+' mean both ways work; 'FOX or FS1' means not decided."""
    if not o or " or " in o: return []
    return [x.strip() for x in re.split(r"/| and ", o) if x.strip()]

def outlet_kind(o):
    """'tv', 'streaming', 'both' (a TV channel plus an app-only stream) or '' if unknown."""
    kinds = {SERVICES.get("outlets", {}).get(p, {}).get("kind") for p in outlet_parts(o)}
    kinds.discard(None)
    if not kinds: return ""
    return kinds.pop() if len(kinds) == 1 else "both"

def _fresh(sv, name):
    chk = d_(sv.get("checked"))
    if not chk: return False
    if (TODAY - chk).days > SERVICES.get("max_age_days", 45):
        warnings.append(f"SERVICES {name}: watch options last checked {chk}, hidden until rechecked")
        return False
    return True

def _fresh_block(block, name):
    chk = d_(block.get("checked"))
    if not chk: return False
    if (TODAY - chk).days > SERVICES.get("max_age_days", 45):
        warnings.append(f"CHANNEL NUMBERS {name}: last checked {chk}, hidden until rechecked")
        return False
    return True

def local_tv_json():
    """Compact ZIP-prefix -> stations map for app.js (only on pages with a local-TV game)."""
    z, m = {}, {}
    for mid, mk in LOCAL_TV.get("markets", {}).items():
        for p in mk["zip3"]: z[p] = mid
        m[mid] = {"n": mk["name"], "s": {net: [v["call"], v["ch"]] for net, v in mk["stations"].items()}}
    return json.dumps({"z": z, "m": m}, separators=(",", ":"))

ICON = {
    "tv": '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><rect x="2" y="4" width="16" height="11" rx="2"/><path d="M7 18h6"/></svg>',
    "stream": '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><rect x="5" y="2" width="10" height="16" rx="2.5"/><path d="M9 7.5l3 2-3 2z" fill="currentColor"/></svg>',
    "radio": '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M4 10a6 6 0 0 1 12 0M7 10a3 3 0 0 1 6 0"/><circle cx="10" cy="13" r="1.5" fill="currentColor"/></svg>'}

def panel(kind, name, body, note=""):
    """One 'Every way to watch' panel on a game page: icon + name in gold, a short note on the right."""
    return (f'<section class="pn" aria-label="{e(name)}"><div class="pn-h"><h3>{ICON[kind]}{e(name)}</h3>'
            + (f'<span class="pn-n">{e(note)}</span>' if note else "") + f'</div>{body}</section>')

def app_parts(name):
    """'FOX One (TV provider login or subscription)' -> (name, note, key, url). The link is the service's own
    website: it opens the installed app on a phone and still works on desktop and TV browsers."""
    urls = SERVICES.get("web", {}).get("urls", {})
    base = name.split(" (")[0].strip()
    note = name[len(base):].strip().strip("()")
    key = base if base in urls else ("Sling" if base.startswith("Sling") else None)
    return base, note[:1].upper() + note[1:], key, (urls[key] if key else "")

def big_row(name, sub, href="", cue="Open", attrs="", rel="noopener"):
    """The big tap row in a panel: the app's name, one short line under it, OPEN › on the right."""
    inner = f'<span class="pb-t"><span class="pb-n">{e(name)}</span>' + (f'<span class="pb-s">{e(sub)}</span>' if sub else "") + '</span>'
    if not href: return f'<div class="pn-big">{inner}</div>'
    return (f'<a class="pn-big" href="{e(href)}" target="_blank" rel="{rel}"{attrs}>{inner}'
            f'<span class="pb-go">{cue} <span aria-hidden="true">&rsaquo;</span></span></a>')

def channel_card(o, root, direct=None):
    """The TV and Stream panels of 'Every way to watch' on a game page.
    TV: for FOX/CBS/NBC/ABC the local station, found from the visitor's approximate area or a ZIP they
    type; DirecTV/DISH numbers (same everywhere) and cable (varies).
    STREAM: the network's or streaming service's own app as the big row, then live-TV apps (no channel
    numbers). `direct` = (url, game id): a checked link straight to this game, shown as the big row.
    Lists hide themselves when their data is stale. Returns (panels, footnote, has_local)."""
    parts = outlet_parts(o)
    outs = SERVICES.get("outlets", {})
    parts = [p for p in parts if p in outs]
    if not parts: return "", "", False
    main = parts[0]
    cn = SERVICES.get("channel_numbers", {})
    nums_ok = _fresh_block(cn, "national")
    local_ok = _fresh_block(LOCAL_TV, "local") if LOCAL_TV.get("markets") else False
    tv_parts = [p for p in parts if outs[p].get("kind") == "tv"]
    multi = len(parts) > 1
    tv, stream, has_local, any_nums, used_direct = [], [], False, False, False
    def app_row(x, first):
        nonlocal used_direct
        base, note, key, url = app_parts(x)
        if direct and first and not used_direct:
            used_direct = True
            return big_row(base, f"{note} · opens the live page" if note else "Opens the live page", direct[0], "Watch",
                           f' data-track="watch_click" data-game="{e(direct[1])}"', "nofollow noopener")
        return big_row(base, note, url, attrs=f' data-track="service_link" data-app="{e(key)}"' if key else "")
    def chip(x):
        base, note, key, url = app_parts(x)
        n = f'<span class="pc-n">{e(note)}</span>' if note else ""
        if not url: return f'<span class="pn-chip">{e(base)}{n}</span>'
        return (f'<a class="pn-chip" href="{e(url)}" target="_blank" rel="noopener" data-track="service_link" '
                f'data-app="{e(key)}">{e(base)}{n}</a>')
    def num_row(k, v):
        num, _, rest = str(v).partition(" (")
        return f'<div><dt>{e(k)}</dt><dd>{e(num)}{f"<span> · {e(rest.rstrip(")"))}</span>" if rest else ""}</dd></div>'
    def group(p, rows, apps=()):
        # With two ways to watch, each group says whose it is, unless its first row already does:
        # a "Peacock" row needs no "Peacock" label, and a live-TV list names its channel itself.
        label = (e(p) if p == main else f"Also on {e(p)}") if multi and apps else ""
        if p == main and apps and app_parts(apps[0])[0] == p: label = ""
        return f'<div class="pn-g">{f"<p class={chr(34)}pn-k{chr(34)}>{label}</p>" if label else ""}{"".join(rows)}</div>'
    for p in parts:
        sv = outs[p]; fresh = _fresh(sv, p)
        if sv.get("kind") == "tv":
            nums = cn.get("outlets", {}).get(p, {}) if nums_ok else {}
            if p in cfg["local_tv_outlets"] and local_ok:
                # The ZIP control sits in the first local box; app.js fills the station and shows the control.
                zbox = form = ""
                if not has_local:
                    zbox = ('<div class="lt-z" data-area-box hidden><span class="lt-zk" id="zip-k">Your ZIP</span>'
                            '<button type="button" class="lt-zb" data-area-change aria-labelledby="zip-k zip-v" aria-expanded="false" '
                            'aria-controls="zip-form"><span id="zip-v" data-zip-out>Set</span></button></div>')
                    form = ('<p class="lt-how" data-area hidden></p>'
                            '<form class="zip" id="zip-form" data-zip-form hidden><label for="zip-in">Your ZIP code</label>'
                            '<input id="zip-in" name="zip" inputmode="numeric" pattern="[0-9]{5}" maxlength="5" autocomplete="postal-code" placeholder="50309">'
                            '<button type="submit" class="btn ghost">Save</button></form>')
                has_local = True
                tv.append(f'<div class="lt" data-local="{e(p)}"><div class="lt-row"><div class="lt-a">'
                          f'<p class="lt-k" data-local-k>{e(p)} near you</p>'
                          f'<p class="lt-st txt" data-local-out>Your local {e(p)} station</p>'
                          f'<p class="lt-n">{"Free with an antenna. " if sv.get("antenna") else ""}'
                          f'Guides list it by name; the number can differ.</p></div>{zbox}</div>{form}</div>')
            elif p in cfg["local_tv_outlets"]:
                tv.append(f'<p class="pn-p">{e(p)} is over the air. The local {e(p)} station carries it in your area'
                          f'{", free with an antenna" if sv.get("antenna") else ""}.</p>')
            elif nums:
                any_nums = True
                rows = "".join(num_row(k, v) for k, v in nums.items())
                cable = [c for c in cn.get("cable", []) if c not in nums]
                if cable: rows += f'<div><dt>Cable</dt><dd>varies<span> · {e(", ".join(cable))}</span></dd></div>'
                tv.append(f'<div class="pn-g"><p class="pn-k">{f"Also on {e(p)}" if p != main else f"{e(p)} channel numbers"}</p>'
                          f'<dl class="nums">{rows}</dl></div>')
            srows = []
            if fresh:
                nums_names = set(nums)
                apps_live = [x for x in sv.get("live_tv", []) if x not in nums_names]
                srows += [app_row(x, p == main and i == 0) for i, x in enumerate(sv.get("apps", []))]
                if apps_live:
                    also = f"Also on {e(p)} · live-TV apps" if multi and p != main and not sv.get("apps") else "Live-TV apps"
                    srows.append(f'<div class="pn-live"><p class="pn-k">{also} · search &ldquo;{e(p)}&rdquo;</p>'
                                 f'<div class="pn-chips">{"".join(chip(x) for x in apps_live)}</div></div>')
            if srows: stream.append(group(p, srows, sv.get("apps", []) if fresh else ()))
        else:
            if fresh and sv.get("apps"):
                stream.append(group(p, [app_row(x, p == main and i == 0) for i, x in enumerate(sv["apps"])], sv["apps"]))
    if direct and not used_direct:
        stream.insert(0, big_row(main, "Opens the live page", direct[0], "Watch",
                                 f' data-track="watch_click" data-game="{e(direct[1])}"', "nofollow noopener"))
    if not tv_parts and stream:
        tv.append('<p class="pn-p">Not on a TV channel. This game is streaming only.</p>')
    if not tv and not stream: return "", "", False
    tv_note = ("Antenna, cable, satellite" if any(outs[p].get("antenna") for p in tv_parts) else "Cable and satellite") if tv_parts else "No TV channel"
    tv_sec = panel("tv", "TV", "".join(tv), tv_note) if tv else ""
    st_sec = panel("stream", "Stream", "".join(stream)) if stream else ""
    # The main way to watch leads: a Peacock game shows Stream first, then "Also on NBCSN" under TV.
    secs = st_sec + tv_sec if outs[main].get("kind") == "streaming" else tv_sec + st_sec
    chk = d_(cn.get("checked")) if (any_nums or has_local) else None
    tv_src = (f'TV numbers from provider lineups and local station listings, checked {chk.strftime("%b %-d")}. ' if chk else "")
    foot = (f'<p class="pn-foot">{tv_src}Streaming lists from published channel lineups. '
            f'Lineups change, so your guide or app is the final word. '
            f'<a href="{link(root, "about/")}#channel-numbers">How this works</a></p>'
            + (f'<script type="application/json" id="local-tv">{local_tv_json()}</script>' if has_local else ""))
    return secs, foot, has_local

def ch_size(text):
    n = len(text)
    return "xl" if n <= 3 else "l" if n <= 5 else "m" if n <= 9 else "s"

def em_w(text):
    """How wide `text` sets in Anton, in em (a touch generous). styles.css divides the cell's width by it."""
    return round(sum(ANTON_EM.get(ch, 0.5) for ch in text) * 1.03 + 0.02, 3)

def fit(text): return f' style="--em:{em_w(text)}"'

def card_date(g, long=False, done=False):
    """The card's date line: the plain date, which app.js turns into Today / Tonight / Tomorrow
    (Yesterday for a result). Never a baked day word."""
    d = game_date(g); k = kickoff(g)
    if d is None: return "Date TBA"
    if game_end(g) != d: return day_range(g, long)
    if done: return dw(d, "cap", long=long)
    return dw(d, "status", eve=bool(k and k.hour >= 17), long=long)

TIME_LABEL = {"fb": "Kickoff", "mbb": "Tip-off", "wbb": "Tip-off", "wr": "Starts"}
BEFORE = {"fb": "kickoff", "mbb": "tip-off", "wbb": "tip-off", "wr": "the first match"}

def first_app(part):
    """The network's own app for a TV channel (e.g. FS1 -> Fox One), only while freshly checked."""
    sv = SERVICES.get("outlets", {}).get(part, {})
    app = (sv.get("apps") or [None])[0] if _fresh(sv, part) else None
    return app.split(" (")[0] if app else None

def live_names(sv):
    """'YouTube TV, Hulu, Fubo, Sling' for the card's Stream note: short names, four at most."""
    out = []
    for x in sv.get("live_tv", []):
        n = x.split(" (")[0].split(" + ")[0].strip()
        if n.startswith("Sling"): n = "Sling"
        if n not in out: out.append(n)
    return ", ".join(out[:4])

def vtime(k):
    """A start time app.js rewrites in the visitor's own zone ('7 PM ET')."""
    return f'<span data-vtime="{iso(k)}">{clock(k.astimezone(VIEW))} {cfg["default_viewer_tz_label"]}</span>'

def watch_card(g, open_tvs=False, href=None, done=False, badge_html="", htag="h2", game_page=False, strip=""):
    """The answer card (On Air look).
    Head: sport + tag chip, the countdown slot (app.js fills it: T-02:14:09, ON AIR), the matchup, the date line.
    Answer: ON TV | STREAM side by side; one wide cell for app-only, 'FOX or FS1', TBA, not settled and final.
    Foot: start time and the signal meter. Then a short plain strip for anything worth a sentence.
    The whole card is one tap target: the link is stretched over the card (styles.css), so the matchup stays
    a real heading outside the link. Home: the game page. Game page: jumps down to TV & stream."""
    s = SPORTS[g["sport"]]; o = g["outlet"]; val = o.get("value") or ""; os_ = st(o); k = kickoff(g); d = game_date(g)
    outs = SERVICES.get("outlets", {})
    def K(label, cls="", hook=True):
        return f'<span class="wc-k{" " + cls if cls else ""}"{" data-label" if hook else ""}>{e(label)}</span>'
    cells, strips = [], []
    changed = is_changed(o) and not done
    was = f'<span class="wc-was">Was <s>{e(o["changed_from"])}</s></span>' if changed else ""
    if done and is_final(g):
        r = g["result"]
        if scored(g):
            wl = "w" if r["iowa"] > r["opp"] else "l"
            big = (f'<span class="wc-score"{fit(wl.upper() + " " + score_text(g))}><span class="wl {wl}">{wl.upper()}</span> '
                   f'{e(score_text(g))}</span>')
        else: big = f'<span class="wc-score txt">{e(score_text(g))}</span>'
        aired = f'<span class="wc-note lg">Aired on <b>{e(main_outlet(val))}</b></span>' if val else ""
        cells.append(f'<span class="wc-cell">{K("Final", "dim")}{big}{aired}</span>')
    elif done and val:
        main = main_outlet(val)
        cells.append(f'<span class="wc-cell">{K("Scheduled on", "dim")}<span class="wc-ch past {ch_size(main)}"{fit(main)}>{e(main)}</span></span>')
    elif os_ == "conflict":
        def alt_box(value, srcs, chk):
            label = SOURCES.get((srcs or [None])[0], {}).get("label", ""); c = d_(chk)
            return (f'<span class="wc-alt"><b{fit(value)}>{e(value)}</b>'
                    + (f'<span class="s">{e(label)}</span>' if label else "")
                    + (f'<span class="c">checked {c.strftime("%b %-d")}</span>' if c else "") + '</span>')
        alts = [a for a in o.get("alternatives", []) if a.get("value")]
        boxes = alt_box(val, o.get("sources"), o.get("checked")) + "".join(alt_box(a["value"], a.get("sources"), a.get("checked")) for a in alts[:1])
        cells.append(f'<span class="wc-cell">{K("Not settled yet", "warn")}<span class="wc-alts">{boxes}</span></span>')
        strips.append(f'Check both channels near {BEFORE.get(g["sport"], "the start")}, or tell us what you see with <b>{"Report a fix</b> below" if game_page else "Report a fix</b> on the game page"}.')
    elif os_ == "tba" or not val:
        cells.append(f'<span class="wc-cell">{K("Channel", "dim")}<span class="wc-ch tba xl"{fit("TBA")}>TBA</span>'
                     f'<span class="wc-note lg">We never guess a channel. It shows here once Iowa or the network names it.</span></span>')
    elif " or " in val:
        # Not decided yet ("FOX or FS1"): both names side by side, never Confirmed.
        x, y = [v.strip() for v in val.split(" or ", 1)]
        cells.append(f'<span class="wc-cell">{K("On TV")}<span class="wc-or" style="--em:{em_w(x + y)}"><b>{e(x)}</b><i>or</i><b>{e(y)}</b></span>'
                     f'<span class="wc-note lg">One of these two. It locks in once it&#39;s announced.</span></span>')
        strips.append(f'Listed as &ldquo;{e(val)}&rdquo;, so it stays Listed until one is picked.')
    else:
        # Highlight the MAIN way only (the first listed). Other ways live in The details as "Also on".
        main = main_outlet(val); extra = also_on(val)
        def stream(text, note=""):
            return (f'<span class="wc-cell">{K("Stream", hook=False)}<span class="wc-s"><span class="wc-app"{fit(text.upper())}>{e(text)}</span>'
                    + (f'<span class="wc-note">{e(note)}</span>' if note else "") + '</span></span>')
        if outs.get(main, {}).get("kind") == "streaming":
            note = "App only, no TV channel." + (f" Also on {' · '.join(extra)}." if extra else "")
            cells.append(f'<span class="wc-cell">{K("Stream on")}<span class="wc-ch {ch_size(main)}"{fit(main)}>{e(main)}</span>{was}'
                         f'<span class="wc-note lg">{e(note)}</span></span>')
        else:
            cells.append(f'<span class="wc-cell">{K("On TV")}<span class="wc-ch {ch_size(main)}"{fit(main)}>{e(main)}</span>{was}</span>')
            sv = outs.get(main, {})
            app = first_app(main)
            live = bool(sv.get("live_tv")) and _fresh(sv, main)
            if app:
                cells.append(stream(app, f"or {live_names(sv)}" if live else (f"or your local {main} station" if sv.get("antenna") else "")))
            elif live: cells.append(stream("Live-TV apps", live_names(sv)))
            else:
                # Main way has no app (e.g. ABC): stream the simulcast ('ABC and ESPN' -> ESPN app)
                for x in extra:
                    xa = first_app(x) if outs.get(x, {}).get("kind") == "tv" else None
                    if xa:
                        xl = bool(outs.get(x, {}).get("live_tv")) and _fresh(outs.get(x, {}), x)
                        cells.append(stream(xa, f"Same broadcast on {x}" + (", or a live-TV app" if xl else "")))
                        break
    # ---- foot: start time + signal meter
    # While the game is on, the pre-game "Needs a fresh check" chip steps aside (styles.css, from the
    # .is-live / .is-ended classes app.js sets). The ON AIR light up top is the one live signal.
    sig = f'<span class="wc-sig{" wide" if "chip" in badge_html else ""}">{badge_html}</span>' if badge_html else ""
    if done: foot = f'<span class="wc-foot">{sig}</span>' if sig else ""
    else:
        if k:
            when = (f'<span class="big" data-big-time="{iso(k)}">{clock(k.astimezone(VIEW))} {cfg["default_viewer_tz_label"]}</span>'
                    f'<span class="iowa" data-iowa-time="{iso(k)}">{clock(k)} {cfg["home_tz_label"]}</span>')
        else:
            disp = g["time"].get("display"); a_, b_ = d, game_end(g)
            sub = "We never guess a time" if not disp else "" if (not a_ or a_ == b_) else f'{a_:%a} {"and" if (b_ - a_).days == 1 else "to"} {b_:%a}'
            when = f'<span class="big">{e(disp or "TBA")}</span>' + (f'<span class="iowa">{e(sub)}</span>' if sub else "")
        foot = (f'<span class="wc-foot"><span class="wc-when"><span class="wc-k dim" data-time-label>{TIME_LABEL.get(g["sport"], "Starts")}</span>'
                f'<span class="wc-t">{when}</span></span>{sig}</span>')
    # ---- strips: one plain sentence each
    if not done:
        if k: strips.insert(0, ("live-note", "No live scores here. &ldquo;On air&rdquo; comes from the start time, not a feed."))
        if changed:
            on = d_(o.get("changed_on")); why = o.get("_why")
            strips.append(f'This moved from {e(o["changed_from"])}{" on " + on.strftime("%b %-d") if on else ""}.'
                          + (f' {e(why[:1].upper() + why[1:])}.' if why else ""))
        if o.get("_stale"):
            # Every line speaks for the moment it's read: a pre-game version, and a live version that app.js
            # swaps in once the start time passes (styles.css shows one; without JS the pre-game one shows).
            chk = d_(o.get("checked")); main = main_outlet(outlet(g)) or "the listed channel"
            last = f'Our last good check was {chk.strftime("%b %-d")}.' if chk else "We haven&#39;t checked this one yet."
            strips.append(("stale-pre", last + f' Give your app a quick look before {BEFORE.get(g["sport"], "it starts")}.'))
            strips.append(("stale-live", f'Live now on {e(main)}. '
                           + (f'Our last check was {chk.strftime("%b %-d")}, so if it isn&#39;t there, check {e(main)}&#39;s own listings.'
                              if chk else f'We haven&#39;t checked this one, so if it isn&#39;t there, check {e(main)}&#39;s own listings.')))
    if strip: strips.append(strip)
    strips_html = "".join(f'<span class="wc-strip {x[0]}">{x[1]}</span>' if isinstance(x, tuple) else f'<span class="wc-strip">{x}</span>' for x in strips)
    # ---- head (outside the link): sport + tag, countdown slot, matchup, date line
    tag = f'<span class="wc-tag">{e(g["tag"])}</span>' if g.get("tag") else ""
    if done: right = f'<span class="wc-top-r">{"Final" if is_final(g) else "Results coming" if g.get("event") else "Score coming"}</span>'
    elif d and game_end(g) != d: right = f'<span class="wc-top-r">{(game_end(g) - d).days + 1} days</span>'
    elif k: right = f'<span class="wc-count" data-count="{iso(k)}" role="timer"></span>'
    else: right = ""
    title = e(title_matchup(g)) + (f'<span class="vh">: {"result and TV channel" if done else "where to watch"}</span>' if game_page else "")
    date_line = card_date(g, long=game_page, done=done)
    if game_page and done: date_line += " · " + time_html(g)   # a finished game's page keeps its start time and place
    if g.get("venue"): date_line += " · " + e(g["venue"])
    head = (f'<div class="wc-head"><div class="wc-top{" tagged" if tag else ""}"><span class="wc-sport">{e(s["name"])}</span>{tag}{right}</div>'
            f'<{htag} class="hc-match">{title}</{htag}><p class="wc-date">{date_line}</p></div>')
    inner = f'<span class="wc-grid{" one" if len(cells) == 1 else ""}">{"".join(cells)}</span>{foot}{strips_html}'
    cls = "wcard" + (" warn" if os_ == "conflict" and not done else "") + (" chg" if changed else "")
    back = "" if (done or os_ in ("conflict", "tba") or not val) else card_back(g, href, open_tvs)
    if open_tvs:
        hit = (f'<a class="wc-hit" href="#tv-stream" data-open-tvs aria-controls="tv-stream" data-track="card_tap" '
               f'aria-label="Show channel numbers and apps">{inner}</a>')
    elif href: hit = f'<a class="wc-hit" href="{href}" data-track="card_tap">{inner}</a>'
    else: hit = f'<div class="wc-hit">{inner}</div>'; cls += " static"
    el = f'<div class="{cls}">{head}{hit}</div>'
    if back:
        # Flip card: app.js turns the tap into a 3D flip to the back (ways to watch) and adds tilt + shine.
        # Without JS the back stays hidden and the front keeps its link.
        el = f'<div class="wflip" data-flip><div class="wflip-tilt"><div class="wflip-in">{el}{back}</div></div></div>'
    return el

def card_back(g, href=None, open_tvs=False):
    """Back of the flip card, in the fan's own words: ON TV (the channel, with its DirecTV/DISH numbers or
    'free with an antenna'), STREAM IT (the network's own app, then live-TV apps that carry it), LISTEN FREE.
    Same freshness rules as TV & stream on the game page. '' if there's nothing to show."""
    outs = SERVICES.get("outlets", {})
    urls = SERVICES.get("web", {}).get("urls", {})
    def app_parts(name):   # 'FOX One (TV provider login or subscription)' -> (name, note, key, url)
        base = name.split(" (")[0].strip(); note = name[len(base):].strip().strip("()")
        key = base if base in urls else ("Sling" if base.startswith("Sling") else None)
        return base, note[:1].upper() + note[1:], key, (urls[key] if key else "")
    val = g["outlet"].get("value") or ""
    parts = [p for p in outlet_parts(val) if p in outs]
    if not parts: return ""
    cn = SERVICES.get("channel_numbers", {})
    nums_ok = _fresh_block(cn, "national")
    def how_tv(p):
        sv = outs[p]
        if p in cfg["local_tv_outlets"]:
            return f"Your local {e(p)} station" + (" · free with an antenna" if sv.get("antenna") else "")
        nums = cn.get("outlets", {}).get(p, {}) if nums_ok else {}
        if not nums: return ""
        bits = [f"{e(k)} <b>{e(str(v).split(' (')[0])}</b>" + (f" ({e(str(v).split(' (',1)[1])}" if " (" in str(v) else "") for k, v in nums.items()]
        if any(c not in nums for c in cn.get("cable", [])): bits.append("Cable: varies")
        return " · ".join(bits)
    def app_row(x, sub_default=""):
        base, note, key, url = app_parts(x)
        sub = note or sub_default
        inner = f'<span class="wb-an">{e(base)}</span>' + (f'<span class="wb-as">{e(sub)}</span>' if sub else "")
        if not url: return f'<div class="wb-app"><span>{inner}</span></div>'
        return (f'<a class="wb-app" href="{e(url)}" target="_blank" rel="noopener" data-track="service_link" data-app="{e(key)}">'
                f'<span>{inner}</span><span class="wb-go" aria-hidden="true">&rsaquo;</span></a>')
    def chip(x):
        base, _, key, url = app_parts(x)
        if not url: return f'<span class="wb-chip">{e(base)}</span>'
        return (f'<a class="wb-chip" href="{e(url)}" target="_blank" rel="noopener" '
                f'data-track="service_link" data-app="{e(key)}">{e(base)}</a>')
    main = parts[0]; msv = outs[main]
    tv_main = msv.get("kind") == "tv"
    # Head: what you'd look for on the TV, or the app for a streaming-only game.
    any_tv = any(outs[p].get("kind") == "tv" for p in parts)
    head_k = "On TV" if tv_main else ("Stream on" if any_tv else "Stream only")
    head_sub = how_tv(main) if tv_main else ("" if any_tv else "No TV channel")
    also_tv = [f'<p class="wb-also">Also on <b>{e(p)}</b>{" · " + how_tv(p) if how_tv(p) else ""}</p>'
               for p in parts[1:] if outs[p].get("kind") == "tv"]
    head = (f'<div class="wb-head"><p class="wb-h">{head_k}</p><p class="wb-ch">{e(main)}</p>'
            + (f'<p class="wb-sub">{head_sub}</p>' if head_sub else "") + "".join(also_tv) + '</div>')
    # Stream it: each way's own app first, then the live-TV apps that carry its channel.
    apps, live = [], []
    for p in parts:
        sv = outs[p]
        if not _fresh(sv, p): continue
        apps += [app_row(x, "Subscription" if sv.get("kind") == "streaming" else "") for x in sv.get("apps", [])]
        lt = [x for x in sv.get("live_tv", []) if x not in live]
        live += lt
    rows = []
    if apps or live:
        ch = " or ".join(p for p in parts if outs[p].get("kind") == "tv" and outs[p].get("live_tv"))
        lt_html = (f'<p class="wb-or">Or a live-TV app with {e(ch)} · search &ldquo;{e(ch.split(" or ")[0])}&rdquo;</p><div class="wb-chips">{"".join(chip(x) for x in live)}</div>'
                   if live else "")
        rows.append(f'<div class="wb-row"><p class="wb-k">Stream it</p>{"".join(apps)}{lt_html}</div>')
    radio = cfg.get("radio", {})
    if radio.get("url"):
        r_url = radio["url"] + radio.get("anchors", {}).get(g["sport"], "")
        rows.append(f'<div class="wb-row"><p class="wb-k">Listen free</p>'
                    f'<a class="wb-app" href="{e(r_url)}" target="_blank" rel="noopener" data-track="radio_click" data-game="{e(g["id"])}">'
                    f'<span><span class="wb-an">{e(radio["name"])}</span><span class="wb-as">Free · Varsity app, TuneIn or a local station</span></span>'
                    f'<span class="wb-go" aria-hidden="true">&rsaquo;</span></a></div>')
    if href: more = f'<a class="wb-more" href="{href}" data-track="card_back_more">All the details <span aria-hidden="true">&rsaquo;</span></a>'
    elif open_tvs: more = '<a class="wb-more" href="#tv-stream" data-open-tvs data-track="card_back_more">All the details <span aria-hidden="true">&darr;</span></a>'
    else: more = ""
    return (f'<div class="wback" aria-label="Ways to watch">{head}'
            f'<div class="wb-body">{"".join(rows)}</div>'
            f'<div class="wb-foot"><button type="button" class="wb-flip" data-flip-back>'
            f'<svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 8a5 5 0 1 0 1.5-3.5M3 2v3h3"/></svg>Flip back</button>{more}</div></div>')

def share_icon_btn(g, url=None):
    return (f'<button class="share share-ic" type="button"{f" data-share-url={chr(34)}{url}{chr(34)}" if url else ""} data-track="share" '
            f'data-game="{e(g["id"])}" aria-label="Share this game" title="Share">{SHARE_ICON}</button>')

def hero_card(g, root, first=False, hidden=False, done=False, strip="", attrs=""):
    """One home card. app.js shows one at a time (on now, then next up) and keeps the header's Checked pill
    in step with it (data-checked-day, data-stale)."""
    o = g["outlet"]; cd = check_day(g)
    verb = STATUS_VERB.get(g["sport"], "Starts")
    card = watch_card(g, href=link(root, game_path(g)), done=done, htag="h1" if first else "h2", strip=strip,
                      badge_html="" if done else badge(o, short=True))
    return (f'<article class="hc{" final" if done else ""}"{"" if done else " data-hc"}{window_attrs(g)} data-status-verb="{verb}"'
            f' data-game-day="{g.get("date") or ""}" data-checked-day="{cd.isoformat() if cd else ""}"{at_attr(g, "data-checked-at")}{" data-stale" if o.get("_stale") else ""}'
            f'{attrs}{" hidden" if hidden else ""}>{card}</article>')

def ended_note(d, n):
    """Home: 'Today's game is over. Score coming soon.' app.js shows it once every card marked data-of-note
    (that day's games) has ended and a later game holds the screen."""
    if n > 1:
        return (f'<p class="lead-note" data-ended-note hidden>{dw(d, "notes", f"The {plain_date(d)} games")} are over. '
                f'Scores coming soon.</p>')
    return f'<p class="lead-note" data-ended-note hidden>{dw(d, "note", f"The {plain_date(d)} game")} is over. Score coming soon.</p>'

def home_row(g, root, left=None, day=True):
    """A row under the fold on home: time | sport and opponent | channel (score for a result)."""
    s = SPORTS[g["sport"]]; k = kickoff(g); o = g["outlet"]; os_ = st(o); d = game_date(g)
    done = is_final(g) or is_past(g)
    if left is None:
        left = "Final" if done else (f'<span data-vtime="{iso(k)}">{clock(k.astimezone(VIEW))} {cfg["default_viewer_tz_label"]}</span>' if k
                                     else e(g["time"].get("display") or "Time TBA"))
    when = dayline = ""   # the day sits above the time; a multi-day event's range stays beside the sport
    if d and (day or done or game_end(g) != d):
        if game_end(g) == d: dayline = f'<span class="hr-d">{dw(d, "cap") if done else day_range(g)}</span>'
        else: when = " · " + day_range(g)
    tag = f' <span class="hr-tag">{e(g["tag"])}</span>' if g.get("tag") else ""
    if is_final(g):
        if scored(g):
            wl = "w" if g["result"]["iowa"] > g["result"]["opp"] else "l"
            right = f'<span class="hr-c score {wl}">{wl.upper()} {e(score_text(g))}</span>'
        else: right = f'<span class="hr-c txt">{e(score_text(g))}</span>'
    elif is_past(g): right = f'<span class="hr-c txt">{"Results coming" if g.get("event") else "Score coming"}</span>'
    elif os_ == "conflict": right = f'<span class="hr-c txt warn">{badge(o, bars_only=True)} Not settled</span>'
    elif os_ == "tba": right = '<span class="hr-c tba">TBA</span>'
    else:
        ao = '<span class="ao">App only</span>' if outlet_kind(o.get("value")) == "streaming" else ""
        right = (f'<span class="hr-c{" long" if len(outlet(g)) >= 10 else ""}"><span class="hr-ch">{badge(o, bars_only=True)}'
                 f'{e(outlet(g))}</span>{ao}</span>')
    return (f'<a class="hrow"{window_attrs(g)} href="{link(root, game_path(g))}"><span class="hr-t">{dayline}<span class="hr-tt">{left}</span></span>'
            f'<span class="hr-m"><span class="hr-s">{e(s["name"])}{when}</span><span class="hr-o">{e(matchup(g))}{tag}</span></span>{right}</a>')

def next_up(g):
    """One plain line for the result card: 'Next up: Thu, Dec 10 · Iowa vs. Iowa State (Cy-Hawk) · FS1 · 7 PM ET'."""
    k = kickoff(g); os_ = st(g["outlet"])
    ch = "channel not settled" if os_ == "conflict" else "channel TBA" if os_ == "tba" else e(outlet(g))
    t = vtime(k) if k else e(g["time"].get("display") or "time TBA")
    name = e(title_matchup(g)) + (f' ({e(g["tag"])})' if g.get("tag") else "")
    return f'<b>Next up:</b> {day_range(g)} · {name} · {ch} · {t}'

def home_desc(g):
    """Plain one-sentence answer for search snippets, e.g. 'Iowa vs. Indiana (men's basketball) is on FS1 Mon, Dec 7 at 7 PM ET.'"""
    base = "Every Iowa Hawkeyes game with the TV channel, stream and start time, with a source for each."
    if not g: return "What channel is the Iowa game on today? " + base
    k = kickoff(g); d = game_date(g)
    when = d.strftime("%a, %b %-d")  # a date, not "today": Google can keep a snippet for days
    if k: when += f" at {clock(k.astimezone(VIEW))} {cfg['default_viewer_tz_label']}"
    ch = main_outlet(g["outlet"].get("value"))
    on = f"is on {ch}" if ch and st(g["outlet"]) != "conflict" else "has its TV channel still to be announced"
    return f"Iowa {matchup(g)} ({SPORTS[g['sport']]['name'].lower()}) {on} {when}. " + base

GUIDE_ORDER = ["fb", "mbb", "wbb", "wr"]   # the week guide's rows, top to bottom (the Desktop board)

def guide_cell(g, root, days):
    """One game in the desktop week guide: the channel with its small signal bars, the opponent, then the
    start time (the score once it's in). A multi-day event runs across its days."""
    o = g["outlet"]; os_ = st(o); k = kickoff(g); done = is_final(g) or is_past(g)
    a, b = max(game_date(g), days[0]), min(game_end(g), days[-1])
    if os_ == "conflict" and not done: ch = '<span class="g-ch txt warn">Not settled</span>'
    elif os_ == "tba": ch = '<span class="g-ch tba">TBA</span>'
    else: ch = f'<span class="g-ch{" app" if outlet_kind(o.get("value")) == "streaming" else ""}"{fit(outlet(g).upper())}>{e(outlet(g))}</span>'
    if scored(g):
        wl = "w" if g["result"]["iowa"] > g["result"]["opp"] else "l"
        t = f'<span class="g-t {wl}">{wl.upper()} {e(score_text(g))}</span>'
    elif is_final(g): t = f'<span class="g-t">{e(score_text(g))}</span>'
    elif is_past(g): t = f'<span class="g-t">{"Results coming" if g.get("event") else "Score coming"}</span>'
    else: t = f'<span class="g-t">{vtime(k) if k else e(g["time"].get("display") or "Time TBA")}</span>'
    who = matchup(g).removeprefix("vs. ")   # a home game is just the opponent; away keeps its "at"
    span = f' style="grid-column:span {(b - a).days + 1}"' if b > a else ""
    return (f'<a class="g-c{" done" if done else ""}"{window_attrs(g)} data-gday="{a.isoformat()}" data-gto="{b.isoformat()}"{span}'
            f' href="{link(root, game_path(g))}"><span class="g-top">{ch}{"" if done else badge(o, bars_only=True)}</span>'
            f'<span class="g-b"><b>{e(who)}</b>{t}</span></a>')

def week_guide(root):
    """Home on desktop (1200px and up): this week as a grid, sports down and seven days across, starting
    yesterday. A sport with no game this week shows its next one. The dates are plain; app.js marks today's
    column from the visitor's clock, so nothing here goes stale overnight."""
    days = [TODAY + timedelta(days=i) for i in range(-1, 6)]
    a, b = days[0], days[-1]
    rng = f'{a.strftime("%b %-d")}–{b.day}' if a.month == b.month else f'{a.strftime("%b %-d")} – {b.strftime("%b %-d")}'
    head = "".join(f'<div class="g-day" data-gday="{d.isoformat()}"><span>{d.strftime("%a")}</span><b>{d.day}</b></div>' for d in days)
    order = [x for x in GUIDE_ORDER if x in SPORTS] + [x for x in SPORTS if x not in GUIDE_ORDER]
    rows = ""
    for sid in order:
        s = SPORTS[sid]
        rows += f'<a class="g-s" href="{link(root, s["slug"] + "/")}">{e(s["name"])}</a>'
        wk = sorted([g for g in GAMES if g["sport"] == sid and g.get("date") and game_date(g) <= b and game_end(g) >= a],
                    key=lambda g: (g["date"], g["time"].get("value") or "99"))
        if not wk:
            nxt = next((g for g in upcoming + undated if g["sport"] == sid), None)
            if nxt:
                k = kickoff(nxt); os_ = st(nxt["outlet"])
                name = (e(nxt["tag"]) + " " if nxt.get("tag") else "") + e(matchup(nxt))
                when = day_range(nxt) + " · " + (vtime(k) if k else e(nxt["time"].get("display") or "time TBA"))
                ch = "Not settled" if os_ == "conflict" else "TBA" if os_ == "tba" else e(outlet(nxt))
                rows += (f'<a class="g-next" href="{link(root, game_path(nxt))}"><span><b>Next:</b> {name} · {when}</span>'
                         f'<span class="g-nch{"" if os_ in ("confirmed", "listed") else " tba"}">{ch} ›</span></a>')
            else:
                rows += (f'<a class="g-next" href="{link(root, s["slug"] + "/")}"><span>No more games listed right now.</span>'
                         f'<span class="g-nch tba">Schedule ›</span></a>')
            continue
        d = a
        while d <= b:
            here = [g for g in wk if max(game_date(g), a) == d]
            if not here: rows += '<div class="g-e"></div>'; d += timedelta(days=1); continue
            if len(here) == 1:
                g = here[0]; rows += guide_cell(g, root, days); d = min(game_end(g), b) + timedelta(days=1)
            else:   # two games of one sport on one day share the cell
                rows += f'<div class="g-two">{"".join(guide_cell(g, root, [d]) for g in here)}</div>'; d += timedelta(days=1)
    return (f'<section class="guide" aria-label="This week"><div><p class="g-eye">The guide</p><h2 class="g-h">This week · {rng}</h2></div>'
            f'<div class="g-grid"><div></div>{head}{rows}</div></section>')

SIGNAL_KEY = [("confirmed", "Iowa or the network lists this game"), ("listed", "Sourced, not confirmed yet"),
              ("tba", "Not announced. We never guess"), ("conflict", "Two listings differ. Both shown")]

def last_game_card(g, root):
    """Home on desktop: the last result as a card (the Desktop board)."""
    if scored(g):
        wl = "w" if g["result"]["iowa"] > g["result"]["opp"] else "l"
        big = f'<span class="lg-s"><span class="{wl}">{wl.upper()}</span> {e(score_text(g))}</span>'
    else: big = f'<span class="lg-s txt">{e(score_text(g)) if is_final(g) else "Results coming" if g.get("event") else "Score coming"}</span>'
    d = game_date(g); day = dw(d, "cap") if game_end(g) == d else day_range(g)
    return (f'<a class="lastg" href="{link(root, game_path(g))}"><span class="lg-k">Last game</span>'
            f'<span class="lg-r">{big}<span class="lg-ch">{e(outlet(g)) if g["outlet"].get("value") else ""}</span></span>'
            f'<span class="lg-m">{e(SPORTS[g["sport"]]["name"])} · {e(matchup(g))} · {day}</span></a>')

def signal_key():
    """Home on desktop: what the bars and chips mean, in a line each. About has the long version."""
    rows = "".join(f'<li>{badge({"status": k}, short=True)}<span>{t}</span></li>' for k, t in SIGNAL_KEY)
    rows += ('<li><span class="chip chg">Changed from FS1</span><span>The channel or time moved</span></li>'
             '<li><span class="chip stale">Needs a fresh check</span><span>Our last check is over 2 days old</span></li>')
    return f'<section class="skey" aria-labelledby="skey-h"><h2 class="quiet" id="skey-h">Signal key</h2><ul>{rows}</ul></section>'

def build_home():
    root = ""
    today = sorted([g for g in GAMES if on_day(g, TODAY)], key=lambda g: (g["time"].get("value") or "99"))
    left = [g for g in today if not is_final(g) and not g.get("event")] or [g for g in today if not is_final(g)]
    after = [g for g in upcoming if not on_day(g, TODAY)]
    nxt = after[0] if after else None
    # The next game day's cards. A build can be a day old when that day arrives (the nightly starts late),
    # so every game on it gets a card, plus the first game after it: app.js then moves from one to the
    # next as each ends, the same as on a page built that morning.
    nd = game_date(nxt) if nxt else None
    nxt_day = ([nxt] + [g for g in after[1:] if nd and game_date(g) == nd and not g.get("event")]) if nxt else []
    nxt_cards = nxt_day + [g for g in after if g not in nxt_day][:1]
    done_today = [g for g in today if is_final(g)]
    shown = None   # the game whose card the page opens on (app.js may move to another one)
    if left:
        # One card on screen. There is a card per game still to come today (app.js shows the one on now,
        # else the next up), plus the next game's card for after today's last one ends.
        hero = "".join(hero_card(g, root, first=(i == 0), hidden=(i > 0), attrs=" data-of-note") for i, g in enumerate(left))
        hero += "".join(hero_card(g, root, hidden=True) for g in nxt_cards)
        hero += ended_note(TODAY, len(left))
        hint = "This week"; shown = left[0]
    elif done_today:
        # Today's last game has a score: the result card, with the next game in its strip. Once the next
        # game's day arrives (the build can be a day old by then), app.js swaps in that game's card.
        fin = done_today[-1]
        hero = hero_card(fin, root, first=True, done=True, strip=next_up(nxt) if nxt else "",
                         attrs=f' data-final-before="{game_date(nxt).isoformat()}"' if nxt else "")
        hero += "".join(hero_card(g, root, hidden=True) for g in nxt_cards)
        hint = "Up next"; shown = fin
    else:
        # No game today: the next game's card with its countdown (and the cards that follow it, hidden).
        hero = ("".join(hero_card(g, root, first=(i == 0), hidden=(i > 0), attrs=" data-of-note" if g in nxt_day else "")
                        for i, g in enumerate(nxt_cards)) + (ended_note(nd, len(nxt_day)) if nd and len(nxt_cards) > 1 else "")
                if nxt else '<h1 class="lead-big">No Iowa games on the schedule right now.</h1>')
        hint = "Coming up"; shown = nxt
    later = [g for g in after[1:] if (game_date(g) - TODAY).days <= 7] or after[1:5]
    if nxt and (left or done_today): later = [nxt] + later   # another card holds the screen, so the next game leads the rows
    # Phones and iPads get rows; desktop (1200px and up) gets the week guide, the last game and the signal key
    # instead (styles.css shows one set or the other).
    today_rows = (f'<section class="rows wk"><h2>{dw(TODAY, "cap")} · {len(left)} games</h2>'
                  f'{"".join(home_row(g, root, day=False) for g in left)}</section>') if len(left) > 1 else ""
    last = [f for f in finals if not on_day(f, TODAY)][:1]
    week = 'Coming up' if not left else 'This week'
    body = f"""<section class="hero-full" aria-label="Where to watch"><div class="hero-mid">{hero}</div>
<div class="hero-foot"><a class="scroll-cue" href="#more"><span data-hint>{hint}</span><svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6l4 4 4-4"></path></svg></a></div></section>
<div id="more" class="sheet">
<section class="sport-nav" aria-label="Every sport"><!--NAV--></section>
{today_rows}
{week_guide(root)}
<section class="rows wk"><h2>{week}</h2>{''.join(home_row(g, root) for g in later) or '<p class="dim">Nothing else scheduled this week.</p>'}</section>
{''.join(f'<section class="rows"><h2>Postseason</h2>{home_row(g, root)}<p class="note">{e(g.get("note",""))}</p></section>' for g in undated)}
{f'<section class="rows wk"><h2 class="quiet">Last game</h2>{"".join(home_row(g, root) for g in last)}</section>' if last else ''}
<div class="g-foot">{last_game_card(last[0], root) if last else '<div></div>'}{signal_key()}</div>
</div>"""
    page("", f"{SITE}: where to watch the Iowa game today", home_desc(left[0] if left else nxt), body,
         {"@context": "https://schema.org", "@type": "WebSite", "name": SITE, "url": f"{BASE_URL}/",
          "description": cfg["tagline"]}, body_class="home", top_nav=False, pill_games=[shown] if shown else None)

# ---------- sport pages ----------
FOLD = 10   # a long list of upcoming games opens on its first 10; app.js adds "Show all N upcoming games"

def build_sport(sid):
    """Sport page (the Schedule board): the sport's name big, the record, a Badge key button, then Coming up
    by month and Results. The H1 still reads 'Iowa men's basketball TV schedule 2026–27' for Google and
    screen readers; only the sport's name shows."""
    s = SPORTS[sid]; path = s["slug"] + "/"; root = root_for(path)
    up = [g for g in upcoming if g["sport"] == sid]
    fin = [g for g in finals if g["sport"] == sid]
    und = [g for g in undated if g["sport"] == sid]
    w, l = record(fin)
    rec = f"{w}–{l}" if w or l else ""
    words = s["name"].lower().split()
    # the big name shrinks on a small phone so its longest word and the record still share one line
    sizes = f' style="--em:{max(em_w(x.upper()) for x in words)};--rec:{round(em_w(rec) * 44) if rec else 0}px"'
    head = (f'<section class="sp-head"{sizes}><div><p class="sp-eye">{e(s["season"])} · Where to watch</p>'
            f'<h1 class="sp-h"><span class="vh">Iowa </span>{" ".join(f"<span>{e(x)}</span>" for x in words)}'
            f'<span class="vh"> TV schedule {e(s["season"])}</span></h1></div>'
            + (f'<p class="sp-rec"><b>{rec}</b> <span>Record</span></p>' if rec else "") + '</section>')
    n = len(up) + len(und); fold = n > FOLD + 2
    more = lambda i: fold and i >= FOLD
    rows, month = [], None
    for i, g in enumerate(up):
        d = game_date(g)
        if (d.year, d.month) != month:
            month = (d.year, d.month)
            rows.append(f'<h3 class="mo"{" data-more" if more(i) else ""}>{d.strftime("%B")}</h3>')
        rows.append(row(g, root, more(i)))
    for j, g in enumerate(und):   # no date yet: last, under its own label, with the game's note
        m = " data-more" if more(len(up) + j) else ""
        if j == 0: rows.append(f'<h3 class="mo"{m}>Date TBA</h3>')
        rows.append(row(g, root, bool(m)))
        if g.get("note"): rows.append(f'<p class="note"{m}>{e(g["note"])}</p>')
    chw = max([len(outlet(g)) for g in fin if g["outlet"].get("value")] or [3])   # the results' channel column, in letters
    show_all = f'<button class="sr-all" type="button" data-show-all hidden>Show all {n} upcoming games</button>' if fold else ""
    body = f"""{head}
<a class="sp-key" href="{link(root, 'about/')}#badges"><span class="sig ok mini" aria-hidden="true"><span class="sig-bars"><i></i><i></i><i></i><i></i></span></span>Badge key</a>
<section class="sched"><h2>Coming up</h2>{''.join(rows) or '<p class="dim">No upcoming games listed yet.</p>'}{show_all}</section>
{f'<section class="sched res" style="--chw:{chw}"><h2 class="quiet">Results</h2>{"".join(row(g, root) for g in fin)}</section>' if fin else ''}"""
    # short enough that Google shows the whole title (~60 characters)
    page(path, f"Iowa {caps(s['name'])} TV Schedule {s['season']} | {SITE}",
         f"Where to watch Iowa Hawkeyes {s['name'].lower()}: the TV channel, stream and start time for every {s['season']} game, with sources.", body,
         crumbs(path, s, ""), body_class="sport", pill_games=up + fin + und)

# ---------- game pages ----------
def build_game(g):
    """Game page (On Air look): breadcrumb + share, the answer card, then 'Every way to watch' (TV, Stream
    and Radio panels), the game note, the signal log (every source with its check date, the meter and the
    plain reason) and the two buttons. A finished game keeps the card, the note and the signal log."""
    s = SPORTS[g["sport"]]; path = game_path(g); root = root_for(path)
    d = game_date(g); k = kickoff(g)
    o = outlet(g)
    done = is_final(g) or is_past(g)
    h1 = f"{title_matchup(g)}: " + ("result and TV channel" if done else "where to watch")
    os_ = st(g["outlet"])
    # A checked link straight to this game: the big row in the Stream panel, only while Confirmed.
    direct = (g["watch_url"], g["id"]) if g.get("watch_url") and os_ == "confirmed" and not done else None
    panels, foot, has_local = channel_card(g["outlet"].get("value"), root, direct) if not done and os_ in ("confirmed", "listed") else ("", "", False)
    card = watch_card(g, open_tvs=bool(panels), done=done, badge_html=badge(g["outlet"], short=True, past=done), htag="h1", game_page=True)
    crumb = (f'<nav class="crumb" aria-label="Breadcrumb"><a href="{link(root, s["slug"] + "/")}">{e(s["name"])}</a>'
             f'<span aria-hidden="true">›</span><span>{e(g["tag"]) if g.get("tag") else (d.strftime("%b %-d") if d else "Date TBA")}</span></nav>')
    ways = ""
    if not done:
        hook = ' id="tv-stream" data-chnum' + (" data-has-local" if has_local else "") if panels else ""
        if not panels:
            # Nothing to list yet: one slim panel says why, in plain words.
            val = g["outlet"].get("value") or ""
            if os_ == "conflict": msg = "Not settled yet. Both listings and where they came from are in the signal log below."
            elif os_ == "tba" or not val: msg = "Not announced yet. We never guess a channel. It shows here once Iowa or the network names it."
            elif " or " in val: msg = f"{e(val)}: one of these two. Channel numbers and apps show here once it&#39;s announced."
            else: msg = f"{e(val)}. No channel numbers or apps to list for it right now."
            if o in cfg["local_tv_outlets"]: msg += f" {e(o)} is over the air: the local {e(o)} station carries it in your area."
            panels = panel("tv", "TV & stream", f'<p class="pn-p">{msg}</p>')
        radio = cfg["radio"]
        r_url = radio.get("url", "") + radio.get("anchors", {}).get(g["sport"], "")
        r_note = radio.get("note", "")
        r_in = (f'<span class="pb-t"><span class="pr-n">{e(radio["name"])}</span>'
                + (f'<span class="pb-s">{e(r_note[:1].upper() + r_note[1:])}</span>' if r_note else "") + '</span>')
        r_row = (f'<a class="pn-radio" href="{e(r_url)}" target="_blank" rel="noopener" data-track="radio_click" data-game="{e(g["id"])}">'
                 f'{r_in}<span class="pb-go">Listen <span aria-hidden="true">&rsaquo;</span></span></a>' if radio.get("url") else f'<div class="pn-radio">{r_in}</div>')
        ways = f'<section class="ways"{hook}><h2>Every way to watch</h2>{panels}{panel("radio", "Radio", r_row)}{foot}</section>'
    note = f'<aside class="gnote" aria-label="Game note"><span class="gn-m" aria-hidden="true">i</span><p>{e(g["note"])}</p></aside>' if g.get("note") else ""
    cal = (f'<a class="btn ghost" href="{root}cal/{g["id"]}.ics" data-track="calendar_add" data-game="{e(g["id"])}">Add to calendar</a>'
           if k and not done else "")
    fix = (f'<a class="btn ghost" href="{link(root, "report/")}?game={quote(s["name"] + " " + matchup(g) + ", " + (d.strftime("%b %-d") if d else "date TBA"))}">'
           f'Report a fix</a>')
    body = f"""<section class="answer"{window_attrs(g)} data-status-verb="{STATUS_VERB.get(g['sport'], 'Starts')}">
<div class="gp-bar">{crumb}{share_icon_btn(g)}</div>
{card}
</section>
<div class="sheet">
{ways}{note}
{signal_log(g, done)}
<div class="gp-btns{'' if cal else ' one'}">{cal}{fix}</div>
<p class="back"><a href="{link(root, s['slug'] + '/')}">‹ Full {e(s['name'].lower())} schedule</a></p>
</div>"""
    fixed_when = (d.strftime("%a, %b %-d, %Y") if game_end(g) == d else f"{d.strftime('%b %-d')}–{game_end(g).strftime('%b %-d, %Y')}") if d else "date TBA"
    desc = (f"What channel is {title_matchup(g)} on? {s['name']}, {fixed_when}: "
            f"{'TV/stream ' + o if o != 'TBA' else 'channel TBA'}"
            f"{', ' + clock(k) + ' Iowa time' if k else ''}. Checked and sourced.")
    jsonld = None
    if d:
        jsonld = {"@context": "https://schema.org", "@type": "SportsEvent",
                  "name": f"{title_matchup(g)} ({s['name']})", "sport": s["name"],
                  "startDate": k.isoformat() if k else g["date"],
                  **({"endDate": g["end_date"]} if g.get("end_date") else {}),
                  "location": {"@type": "Place", "name": g["venue"]},
                  "competitor": [{"@type": "SportsTeam", "name": "Iowa Hawkeyes"},
                                 {"@type": "SportsTeam", "name": g["opponent"]}],
                  **({"homeTeam": {"@type": "SportsTeam", "name": "Iowa Hawkeyes"}, "awayTeam": {"@type": "SportsTeam", "name": g["opponent"]}} if g["site"] == "home"
                     else {"homeTeam": {"@type": "SportsTeam", "name": g["opponent"]}, "awayTeam": {"@type": "SportsTeam", "name": "Iowa Hawkeyes"}} if g["site"] == "away" else {}),
                  "image": f"{BASE_URL}/og.png",
                  "description": desc,
                  "eventStatus": "https://schema.org/EventScheduled",  # schema has no "completed" status
                  "url": f"{BASE_URL}/{path}"}
    page(path, game_title(g, s, d, done), desc, body, [b for b in (jsonld, crumbs(path, s, h1)) if b], body_class="game", top_nav=False, pill_games=[g])
    if k and not is_final(g) and not is_past(g): write_ics(g, k, o)

def source_rows(ids, chk=None, at=None):
    """Signal-log lines: each source's own label as the link, with the date we last checked it."""
    rows = []
    for sid in ids:
        src = SOURCES.get(sid)
        if not src: errors.append(f"unknown source id {sid}"); continue
        tm = f' · <span data-short-time="{iso(at)}">{clock(at.astimezone(HOME))}</span>' if at else ""
        when = f'<span class="sl-d">Checked {chk.strftime("%b %-d")}{tm}</span>' if chk else ""
        rows.append(f'<li>{when}<a href="{e(src["url"])}" rel="nofollow noopener" target="_blank">{e(src["label"])}</a></li>')
    return "".join(rows)

def why_line(f, past=False):
    """The plain reason a fact has its status, in one sentence (the wording follows the rulebook)."""
    status = st(f); why = f.get("_why")
    if status == "tba" and past: return "We never had a listing for this one."
    if status == "confirmed": return f"Confirmed: {why}, checked within {CONFIRM_WINDOW} days of the game."
    if status == "conflict": return "Sources disagree: two current listings don't match. Both show until one changes."
    if status == "tba": return "Not announced yet. We never guess."
    return "Listed: " + (f"{why}." if why else "it has a source, but not enough yet to call it Confirmed.")

def log_group(label, value, f, past=False, meter=True):
    """One fact in the signal log: its sources, any other listing, then the meter and the reason."""
    c = f.get("checked") or ""
    at = datetime.fromisoformat(c).replace(tzinfo=HOME) if "T" in c else None
    rows = source_rows(f.get("sources", []), d_(c), at)
    for a in f.get("alternatives", []) if f.get("_status") == "conflict" else []:
        chk = d_(a.get("checked"))
        rows += (f'<li class="alt"><span class="sl-d">Also listed: {e(a["value"])}{" · checked " + chk.strftime("%b %-d") if chk else ""}</span>'
                 f'{source_links(a.get("sources", []))}</li>')
    out = f'<div class="sl-g"><h3 class="sl-k">{label}{f"<span>{value}</span>" if value else ""}</h3>'
    if rows: out += f'<ul class="sl-l">{rows}</ul>'
    if meter: out += f'<div class="sl-v"><div class="sl-m">{badge(f, past=past)}</div><p>{e(why_line(f, past))}</p></div>'
    if f.get("note"): out += f'<p class="sl-note">{e(f["note"])}</p>'
    return out + '</div>'

def signal_log(g, done=False):
    """Where every fact on the page came from. A finished game leads with the score and its source."""
    groups = ""
    if is_final(g):
        r = g["result"]
        if scored(g):
            wl = "Win" if r["iowa"] > r["opp"] else "Loss"
            final = f'Iowa {r["iowa"]}, {e(g["opponent"])} {r["opp"]} ({wl}{", " + e(r["ot"]) if r.get("ot") else ""})'
        else: final = e(score_text(g))
        rows = source_rows(r.get("sources", []))
        groups += (f'<div class="sl-g"><h3 class="sl-k">Final<span>{final}</span></h3>'
                   + (f'<ul class="sl-l">{rows}</ul>' if rows else '<p class="sl-note">Score source: none yet</p>') + '</div>')
    elif is_past(g):
        groups += '<div class="sl-g"><h3 class="sl-k">Final</h3><p class="sl-note">Final score coming. We add it after we check it.</p></div>'
    o, t = g["outlet"], g["time"]
    same = lambda key: o.get(key) == t.get(key)
    if (o.get("sources") and set(o["sources"]) == set(t.get("sources", [])) and same("checked") and same("_status") and same("_why")
            and same("_stale") and not (o.get("alternatives") or t.get("alternatives") or is_changed(o) or is_changed(t) or t.get("display"))):
        # Same sources, same check, same answer: one list covers the channel and the start time.
        both = dict(o, note=" ".join(x for x in (o.get("note"), t.get("note")) if x))
        groups += log_group("Channel and start time", f'{e(o.get("value") or "TBA")} · {time_html(g)}', both, past=done)
    else:
        groups += log_group("Channel", e(o.get("value") or "TBA"), o, past=done)
        # A whole-day event shows its own words ("Sessions all day") and no meter.
        groups += log_group("Start time", time_html(g), t, past=done, meter=not t.get("display"))
    # Folded away under one line (Brent, Dec 11): the meter and how many sources, tap to see them all.
    # A conflict or a game that needs a fresh check opens on its own, since that is news.
    n = len(set(o.get("sources", [])) | set(t.get("sources", [])) | set(g.get("result", {}).get("sources", [])))
    opn = " open" if (st(o) == "conflict" or o.get("_stale")) else ""
    return (f'<details class="slog" id="signal-log"{opn}><summary><h2 class="quiet">Signal log</h2>'
            f'<span class="sl-sub">{badge(o, short=True, past=done)}<span class="sl-n">{n} source{"" if n == 1 else "s"}</span></span>'
            f'<svg class="sl-chev" aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6l4 4 4-4"/></svg></summary>'
            f'<div class="sl-body">{groups}</div></details>')

def game_title(g, s, d, done):
    """Under ~60 characters so Google shows all of it. Google adds the site name itself."""
    if not d: return f"Iowa {s['name'].lower()} {g['opponent'].lower()}: TV Channel"
    what = "Score & TV" if done else "TV Channel"
    return f"{title_matchup(g)} {caps(s['name'])}: {what}, {d.strftime('%b %-d')}"

def crumbs(path, s, name):
    """BreadcrumbList: Home › sport schedule › this page."""
    items = [("Iowa Game Today", f"{BASE_URL}/"), (f"Iowa {s['name'].lower()} TV schedule", f"{BASE_URL}/{s['slug']}/")]
    if path != s["slug"] + "/": items.append((name, f"{BASE_URL}/{path}"))
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(items)]}

def write_ics(g, k, o):
    s = SPORTS[g["sport"]]
    start = k.astimezone(timezone.utc); end = start + timedelta(hours={"fb": 3, "wr": 2.5}.get(g["sport"], 2))
    f = lambda dt: dt.strftime("%Y%m%dT%H%M%SZ")
    ics = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{SITE}//EN", "METHOD:PUBLISH", "BEGIN:VEVENT",
        f"UID:{g['id']}@{cfg['domain']}",  # stable UID: a changed time updates the event, no duplicate
        f"DTSTAMP:{f(NOW)}", f"DTSTART:{f(start)}", f"DTEND:{f(end)}",
        f"SUMMARY:{title_matchup(g)} ({s['short']}) · {o}",
        f"LOCATION:{g['venue'].replace(',', chr(92) + ',')}",
        f"DESCRIPTION:Watch on {o}. Channels can change\\, so check {BASE_URL}/{game_path(g)} for the latest.",
        f"URL:{BASE_URL}/{game_path(g)}", "END:VEVENT", "END:VCALENDAR", ""])
    p = DIST / "cal" / f"{g['id']}.ics"; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(ics)

# ---------- about + report ----------
def build_about():
    # Credit the data APIs once any fact on the site comes from them (their recommended line).
    used = {s for g in GAMES for k in ("time", "outlet", "result") for s in (g.get(k) or {}).get("sources", [])}
    api_credit = " ".join(f'Some scores, start times and channels: data provided by <a href="{e(SOURCES[s]["url"])}" rel="nofollow noopener">{e(SOURCES[s]["label"])}</a>.'
                          for s in ("cfbd", "cbbd") if s in used and s in SOURCES)
    body = f"""<section class="glass prose"><h1 class="h">About {e(SITE)}</h1>
<p>Figuring out where the Iowa game is on shouldn't take five Google searches. BTN, FS1, FOX, Peacock, B1G+, ESPN+... it changes every game.</p>
<p>This site answers one question fast: <b>where can I watch the Iowa game?</b> Every game shows the channel or stream, the start time in your time zone, and <b>how sure we are</b>, with a link to the source.</p>
<h2>How it works</h2><ul>
<li>Football, men's and women's basketball and wrestling: every Iowa game that's on TV or a main streaming service. Each one is entered by hand from Iowa's schedules and TV releases, the networks' own listings and news reports, with a link to every source. Automatic checks are on the way.{(" " + api_credit) if api_credit else ""}</li>
<li>"Today" and "Tomorrow" come from your own device's clock, so they're right even before the nightly rebuild lands.</li>
<li>Season schedules are a starting point. Closer to game time we look for the broadcaster's listing or Iowa's game-day notes before we call it Confirmed.</li>
<li>If two current listings disagree, we show both instead of guessing.</li></ul>
<h2 id="badges">What the badges mean</h2><ul class="skey long">
<li>{badge({'status':'confirmed'})}<span>The network airing it, or Iowa's game-week notes, list this exact game, and we checked within two weeks of it.</span></li>
<li>{badge({'status':'listed'}, short=True)}<span>It's on a season schedule or TV release. We confirm it closer to game time.</span></li>
<li>{badge({'status':'tba'})}<span>Not announced yet. We still show what we know, and we never guess.</span></li>
<li>{badge({'status':'conflict'})}<span>Two current listings disagree. We show both.</span></li>
<li><span class="chip chg">Changed from FS1</span><span>The channel or start time changed in the last two days. A moved channel shows the old one crossed out on the card.</span></li>
<li><span class="chip stale">Needs a fresh check</span><span>The game is today or tomorrow and our last check is more than two days old. We'll recheck before it starts.</span></li></ul>
<p>On schedules and the week guide the bars show on their own: four gold bars for Confirmed, two for Listed.</p>
<h2 id="tv-or-app">TV channel or streaming only?</h2>
<p><b>TV channel</b> (FS1, BTN, FOX, ESPN…) means it's on cable and satellite, on live-TV services like YouTube TV, and usually in the network's own app. <b>Streaming only</b> (Peacock, B1G+, ESPN+, FloWrestling) means there is no TV channel: you need that app. Schedules mark those games <b>App only</b>. The lists of services come from published channel lineups and are rechecked at least every 45 days. Carriage can change, so check your service's own lineup.</p>
<h2 id="channel-numbers">Every way to watch</h2>
<p>Each upcoming game page has an <b>Every way to watch</b> section with a TV panel, a Stream panel and Radio. DirecTV and DISH use the same number for channels like BTN and FS1 everywhere, so those come straight from their lineups. Live-TV apps like YouTube TV and Fubo don't use channel numbers. Cable numbers change from town to town, so check your guide.</p>
<p>For FOX, CBS, NBC and ABC games, the TV panel shows your local station. To find it, when a game page with a local-TV game is open, we ask our host for your <b>approximate area</b> based on your internet connection. It can be off, especially on phone data, so the panel shows which area it used and you can type your ZIP code instead. We don't store your area, and a ZIP you type is saved only in your own browser. Local stations are listed for Iowa and nearby markets so far.</p>
<h2>Who made this</h2><p>Built by {e(cfg['author']['name'])} ({e(cfg['author']['handle'])}), a Hawkeye living out of state who got tired of hunting for the channel. Something wrong? <a href="{link('../', 'report/')}">Tell us</a>.</p>
<p class="dim">Not affiliated with the University of Iowa, the Big Ten Conference or any network. Team names are used only to identify games.</p></section>"""
    page("about/", f"About | {SITE}", f"How {SITE} checks where every Iowa game is on.", body)

def build_report():
    body = """<section class="glass prose"><h1 class="h">Report a correction</h1>
<p>See a wrong channel or time? Tell us and we'll check it against the broadcaster.</p>
<form name="correction" method="POST" action="/report/thanks/" data-netlify="true" netlify-honeypot="company" class="form">
<input type="hidden" name="form-name" value="correction"><p class="hp" aria-hidden="true"><label>Leave empty <input name="company" tabindex="-1" autocomplete="off"></label></p>
<label>Which game?<input name="game" id="game" placeholder="e.g. Women's basketball at Drake, Dec 1" required></label>
<label>What's wrong?<textarea name="issue" rows="3" placeholder="e.g. It's on BTN, not FS1" required></textarea></label>
<label>Where did you see it? (optional)<input name="source" placeholder="Link or channel guide"></label>
<label>Email (optional, only if you want a reply)<input type="email" name="email" autocomplete="email"></label>
<button class="btn" type="submit">Send</button></form></section>"""
    page("report/", f"Report a correction | {SITE}", "See a wrong channel or start time for an Iowa game? Tell us and we'll check it against the broadcaster.", body)
    # Our own thank-you page after the form sends (action="/report/thanks/"), in place of Netlify's
    # generic "Thank you! Your form submission has been received" page (Brent, Dec 10, 2026).
    thanks = """<section class="glass prose"><h1 class="h">🏈 Got it, thank you!</h1>
<p>Your fix is in. We check every report against the broadcaster before anything on the site changes, so it can take a day or two.</p>
<p><a class="btn" href="/">Back to today</a></p></section>"""
    page("report/thanks/", f"Thanks | {SITE}", "Your correction was sent.", thanks, noindex=True)

def build_me():
    body = """<section class="glass prose me"><h1 class="h">Is this me?</h1>
<p id="mep">Checking this device...</p><button class="btn" id="meb" type="button">...</button>
<p class="dim">Turn this off on every phone and laptop you use, so your own visits stay out of the stats.</p>
<p><a href="https://dash.cloudflare.com/" target="_blank" rel="noopener">Visits on Cloudflare</a></p></section>
<script>(()=>{const K="umami.disabled",p=document.getElementById("mep"),b=document.getElementById("meb");
const get=()=>{try{return !!localStorage.getItem(K)}catch(e){return false}};
const draw=()=>{const off=get();p.textContent=off?"Not counted. Visits from this device are left out of the stats.":"Counted. Visits from this device show up in the stats.";b.textContent=off?"Count this device again":"Don't count this device"};
b.onclick=()=>{try{get()?localStorage.removeItem(K):localStorage.setItem(K,"1")}catch(e){p.textContent="This browser blocks storage (private mode?), so it can't be excluded."}draw()};draw()})();</script>"""
    page("me/", f"Is this me? | {SITE}", "Analytics opt-out for this device.", body, noindex=True)

def build_404():
    """404 (the Lost signal board): gold color bars with scan lines, 'Lost the signal', the next game as one
    row and a gold 'Back to today' button, then the sport links. Every link is root-relative, because a
    404 can be served at any depth."""
    nxt = upcoming[0] if upcoming else None
    nxt_html = ""
    if nxt:
        k = kickoff(nxt); o = nxt["outlet"]; os_ = st(o)
        t = vtime(k) if k else e(nxt["time"].get("display") or "Time TBA")
        if os_ == "conflict": ch = '<span class="ln-ch txt warn">Not settled</span>'
        elif os_ == "tba": ch = '<span class="ln-ch tba">TBA</span>'
        else: ch = f'<span class="ln-ch{" app" if outlet_kind(o.get("value")) == "streaming" else ""}{" long" if len(outlet(nxt)) >= 8 else ""}">{e(outlet(nxt))}</span>'
        nxt_html = (f'<a class="row lost-next"{window_attrs(nxt)} href="{link("/", game_path(nxt))}"><span class="ln-l">'
                    f'<span class="ln-k">{day_range(nxt)} · {t} · {e(SPORTS[nxt["sport"]]["name"])}</span>'
                    f'<span class="ln-o">{e(title_matchup(nxt))}</span></span>{ch}</a>')
    arrow = ('<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
             'stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14"/><path d="M13 6l6 6-6 6"/></svg>')
    body = f"""<div class="bars" aria-hidden="true"><div>{"<i></i>" * 7}</div><div>{"<i></i>" * 7}</div></div>
<section class="lost"><p class="lost-k">Error 404</p><h1 class="lost-h">Lost the <br>signal</h1>
<p class="lost-p">This page went off the air.{" The next Iowa game is still on, though." if nxt else ""}</p>
{nxt_html}<a class="lost-b" href="{link("/", "")}">Back to today{arrow}</a>
<!--NAV--></section>"""
    page("404.html", f"Page not found | {SITE}", "This page isn't here. Find the next Iowa game and every schedule.", body,
         noindex=True, body_class="lost", top_nav=False)

def build_extras():
    urls = [""] + [s["slug"] + "/" for s in cfg["sports"]] + [game_path(g) for g in GAMES] + ["about/"]
    sm = "".join(f"<url><loc>{BASE_URL}/{u}</loc></url>" for u in urls)
    (DIST / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>')
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n")
    for f in ("styles.css", "app.js", "anton.woff", "anton-OFL.txt", "inter-tight.woff2", "inter-tight-OFL.txt",
              "jetbrains-mono.woff2", "jetbrains-mono-OFL.txt", "contour-phone.svg", "contour-wide.svg", "icon.svg", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "og.png", "favicon.ico"): shutil.copy(SRC / f, DIST / f)
    (DIST / "site.webmanifest").write_text(json.dumps({"name": SITE, "short_name": SITE, "start_url": "/", "display": "standalone",
        "background_color": "#07070A", "theme_color": "#07070A",
        "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"}, {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}]}))

# ---------- checks + run log ----------
def apply_rules():
    """Work out every fact's status from its evidence (see the rulebook above)."""
    seen, keys = set(), set()
    for g in GAMES:
        if g["id"] in seen: errors.append(f"duplicate game id {g['id']}")
        seen.add(g["id"])
        key = (g["sport"], g.get("date"), g["opponent"])
        if g.get("date") and key in keys: errors.append(f"duplicate game {key}")
        keys.add(key)
        for name in ("time", "outlet"):
            f = g[name]
            f["_status"], f["_why"] = derive(g, name)
            if f.get("status") == "confirmed" and f["_status"] != "confirmed":
                warnings.append(f"RULE {g['id']} {name}: data says confirmed, evidence doesn't back it, shown as {f['_status']}")
            for sid in f.get("sources", []) + [s for a in f.get("alternatives", []) for s in a.get("sources", [])]:
                if sid not in SOURCES: errors.append(f"unknown source id {sid}")
        if g.get("end_date") and g.get("date") and g["end_date"] < g["date"]:
            errors.append(f"{g['id']}: end_date before date")
        if is_final(g) and g.get("date") and game_date(g) > TODAY and not args.now:  # --now replays use today's data
            errors.append(f"{g['id']}: has a result but hasn't been played yet")

def checks():
    for g in GAMES:
        if is_final(g):
            if not g["result"].get("sources"): warnings.append(f"{g['id']}: score has no source")
            for sid in g["result"].get("sources", []):
                if sid not in SOURCES: errors.append(f"unknown source id {sid}")
        if g["sport"] not in SPORTS: errors.append(f"{g['id']}: unknown sport")
        k = kickoff(g)
        if is_final(g) or not g.get("date"): continue
        d = game_date(g); hrs = (k - NOW).total_seconds() / 3600 if k else None
        o = g["outlet"]; os_ = st(o)
        if on_day(g, TODAY) and os_ != "confirmed":
            warnings.append(f"TODAY {g['id']}: outlet is '{os_}' ({outlet(g)}), needs a broadcaster or game-notes check")
        elif d and 0 <= (d - TODAY).days <= 2 and os_ == "tba":
            warnings.append(f"{g['id']}: outlet still TBA with under 48h to go")
        if d and 0 <= (d - TODAY).days <= 1 and os_ != "tba":
            chk = d_(o.get("checked"))
            if chk is None or (TODAY - chk).days > STALE_DAYS:
                o["_stale"] = True   # today/tomorrow and not checked in 2+ days: say so on the page
                warnings.append(f"STALE {g['id']}: outlet last checked {chk or 'never'}, recheck before the game")
        if on_day(g, TODAY) and os_ != "tba" and not o.get("_stale") and (check_day(g) is None or check_day(g) < TODAY):
            warnings.append(f"GAMEDAY {g['id']}: game is today but was last checked {check_day(g) or 'never'}; recheck it today and write checked with the time")
        if os_ == "conflict":
            warnings.append(f"CONFLICT {g['id']}: needs a human look")
        end = (k + GAME_LEN.get(g["sport"], timedelta(hours=3))) if k else None
        if g.get("end_date"): end = datetime.combine(game_end(g), datetime.max.time(), HOME)
        if end and end < NOW - timedelta(hours=2) and not g.get("event"):
            warnings.append(f"{g['id']}: game should be over, no result entered")

def build_trigger():
    """Who started this build: 'Nightly rebuild · schedule', 'Nightly rebuild · workflow_dispatch', 'netlify' or 'local'."""
    if os.environ.get("GITHUB_ACTIONS"):
        return f'{os.environ.get("GITHUB_WORKFLOW", "github")} · {os.environ.get("GITHUB_EVENT_NAME", "?")}'
    return "netlify" if os.environ.get("NETLIFY") else "local"

def run_log(pages):
    snap_path = DATA / "last_build.json"
    prev = json.loads(snap_path.read_text()) if snap_path.exists() else {}
    snap = {g["id"]: {"time": g["time"].get("value"), "outlet": g["outlet"].get("value"),
                      "status": st(g["outlet"]),
                      "result": score_text(g) if is_final(g) else None} for g in GAMES}
    changes = []
    for gid, v in snap.items():
        p = prev.get(gid)
        if p is None: changes.append(f"new {gid}") if prev else None; continue
        for f_ in ("time", "outlet", "status", "result"):
            if p.get(f_) != v[f_]: changes.append(f"{gid} {f_}: {p[f_]} → {v[f_]}")
    snap_path.write_text(json.dumps(snap, indent=1))
    sts = [st(g["outlet"]) for g in GAMES if not is_final(g)]
    soon = [g for g in upcoming if (game_date(g) - TODAY).days <= 14]
    entry = {"run_at": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "trigger": build_trigger(),
             "result": "failed" if errors else ("partial" if warnings else "ok"),
             "pages": pages, "games": len(GAMES),
             "by_sport": {sid: sum(1 for g in GAMES if g["sport"] == sid) for sid in SPORTS},
             "finals": sum(1 for g in GAMES if is_final(g)),
             "outlets": {k: sts.count(k) for k in ("confirmed", "listed", "tba", "conflict")},
             "next_14_days": {"games": len(soon), "confirmed": sum(st(g["outlet"]) == "confirmed" for g in soon),
                              "tba": sum(st(g["outlet"]) == "tba" for g in soon)},
             "rule_flags": sum(w.startswith("RULE") for w in warnings),
             "stale": sum(w.startswith("STALE") for w in warnings),
             "changes": changes, "warnings": warnings, "errors": errors,
             "needs_brent": [w for w in warnings if w.startswith(("CONFLICT", "TODAY", "STALE"))]}
    with open(DATA / "run-log.jsonl", "a") as fh: fh.write(json.dumps(entry) + "\n")
    return entry

# ---------- go ----------
if DIST.exists(): shutil.rmtree(DIST)
DIST.mkdir()
apply_rules()
checks()
build_home()
for sid in SPORTS: build_sport(sid)
for g in GAMES: build_game(g)
build_about(); build_report(); build_me(); build_404(); build_extras()
pages = len(list(DIST.rglob("*.html")))
entry = run_log(pages)
print(json.dumps(entry, indent=2))
sys.exit(1 if errors else 0)
