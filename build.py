#!/usr/bin/env python3
"""Iowa Game Today: static site builder (code-only, no AI in the loop).

Reads data/config.json + data/games.json, writes the site to dist/,
and appends an honest run-log line to data/run-log.jsonl.

  python3 build.py              # production build (clean URLs like /football/)
  python3 build.py --preview    # links end in index.html, for file previews
  python3 build.py --now 2026-12-01T13:00:00Z   # pretend it's this time (tests)
"""
import argparse, json, shutil, sys, hashlib
from urllib.parse import quote
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent
DATA, SRC, DIST = ROOT / "data", ROOT / "src", ROOT / "dist"

ap = argparse.ArgumentParser()
ap.add_argument("--preview", action="store_true")
ap.add_argument("--now")
args = ap.parse_args()

cfg = json.loads((DATA / "config.json").read_text())
db = json.loads((DATA / "games.json").read_text())
SOURCES, GAMES = db["sources"], db["games"]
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

def clock(dt):
    """6 PM / 6:30 PM — never 'p.m.'"""
    h = dt.hour % 12 or 12
    m = f":{dt.minute:02d}" if dt.minute else ""
    return f"{h}{m} {'AM' if dt.hour < 12 else 'PM'}"

def day_label(d, long=False):
    if d is None: return "Date TBA"
    if d == TODAY: return "Today"
    if d == TODAY + timedelta(days=1): return "Tomorrow"
    return d.strftime("%a, %b %-d" + (", %Y" if long else ""))

def time_html(g):
    k = kickoff(g)
    if not k: return '<span class="time tba">Time TBA</span>'
    v = k.astimezone(VIEW)
    iso = k.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f'<span class="time" data-start="{iso}">{clock(v)} {cfg["default_viewer_tz_label"]}'
            f' <span class="dim">· {clock(k)} {cfg["home_tz_label"]}</span></span>')

def matchup(g):
    if g["site"] == "away": return f"at {g['opponent']}"
    if g["site"] == "tba": return g["opponent"]
    return f"vs. {g['opponent']}"

def caps(t):
    """Title-case each word without str.title()'s "Men'S" problem."""
    return " ".join(w[:1].upper() + w[1:] for w in t.split())

def title_matchup(g):
    if g["site"] == "away": return f"Iowa at {g['opponent']}"
    if g["site"] == "tba": return f"Iowa {g['opponent'].lower()}"
    return f"Iowa vs. {g['opponent']}"

BADGE = {"confirmed": ("Confirmed", "ok"), "listed": ("Listed · not yet confirmed", "listed"),
         "tba": ("TBA", "tba"), "conflict": ("Sources disagree", "warn")}

def badge(fact, short=False, past=False):
    label, cls = BADGE.get(fact.get("status", "tba"), BADGE["tba"])
    if short and cls == "listed": label = "Listed"
    if past and cls == "listed": label = "As listed before the game"
    out = f'<span class="badge {cls}">{e(label)}</span>'
    if fact.get("changed_from"):
        out += f' <span class="badge chg">Changed from {e(fact["changed_from"])}</span>'
    return out

def outlet(g): return g["outlet"].get("value") or "TBA"

def svc_dot(name):
    col = cfg.get("services", {}).get(name)
    return f'<i class="svc" style="background:{col}" aria-hidden="true"></i>' if col else ""


def game_path(g):
    return f"{SPORTS[g['sport']]['slug']}/{g['id'].split('-', 1)[1]}/"

def is_final(g): return "result" in g

def is_past(g):
    """Dated before today and no score entered yet."""
    return bool(g.get("date")) and not is_final(g) and game_date(g) < TODAY

def score_text(g):
    r = g["result"]; ot = f' ({r["ot"]})' if r.get("ot") else ""
    return f'{r["iowa"]}–{r["opp"]}{ot}'

def record(games):
    w = sum(1 for g in games if is_final(g) and g["result"]["iowa"] > g["result"]["opp"])
    l = sum(1 for g in games if is_final(g) and g["result"]["iowa"] < g["result"]["opp"])
    return w, l

# Rough game length, used only to flip the "On now" look in the browser.
# We don't have live data, so this is a scheduled window, never a score.
GAME_LEN = {"mbb": timedelta(hours=2, minutes=15), "wbb": timedelta(hours=2, minutes=15),
            "fb": timedelta(hours=3, minutes=45)}

def window_attrs(g):
    """data-live-start / data-live-end so app.js can mark a game as on now."""
    k = kickoff(g)
    if not k or is_final(g): return ""
    z = lambda dt: dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    verb = "Kicked off" if g["sport"] == "fb" else "Tipped off"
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
CSS_V = hashlib.md5((SRC / "styles.css").read_bytes()).hexdigest()[:8]

def page(path, title, desc, body, jsonld=None, noindex=False):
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
                  f'{' aria-current="page"' if path.startswith(s["slug"] + "/") else ""}>{e(s["short"])}</a>' for s in cfg["sports"])
    robots = '<meta name="robots" content="noindex,nofollow">' if noindex else ""
    html = f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">{robots}<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{e(title)}</title><meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(canon)}"><meta name="theme-color" content="#0b0b0b">
<meta name="google-site-verification" content="cJL3qqfIbMGr_6oLvdKYVmOojydIpRhFA3YKxfK2aZ4">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(canon)}"><meta property="og:type" content="website">
<meta property="og:image" content="{BASE_URL}/og.png"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(SITE)}: where to watch every Iowa game"><meta property="og:site_name" content="{e(SITE)}"><meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{root}icon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="{root}apple-touch-icon.png"><link rel="manifest" href="{root}site.webmanifest"><meta name="apple-mobile-web-app-title" content="{e(SITE)}">
<link rel="stylesheet" href="{root}styles.css?v={CSS_V}">{ld}{analytics}
</head><body>
<a class="skip" href="#main">Skip to the games</a>
<header class="top"><a class="brand" href="{link(root, '')}"><span class="mark" aria-hidden="true"></span>{e(SITE)}</a>
<span class="indie">Independent fan guide</span></header>
<nav class="sports" aria-label="Sports">{nav}</nav>
<main id="main">{body}</main>
<footer><p>Page updated <span data-checked="{NOW.strftime('%Y-%m-%dT%H:%M:%SZ')}">{NOW.astimezone(VIEW).strftime('%b %-d')} at {clock(NOW.astimezone(VIEW))} {cfg['default_viewer_tz_label']}</span>.
Channels can change, so every game shows how sure we are and where it came from.</p>
<p><a href="{link(root, 'report/')}">Report a correction</a> · <a href="{link(root, 'about/')}">About</a></p>
<p class="dim">Not affiliated with the University of Iowa, the Big Ten or any network. We link to where to watch and never host streams.</p></footer>
<script src="{root}app.js?v={CSS_V}" defer></script>
</body></html>"""
    out = DIST / path / "index.html" if path.endswith("/") or path == "" else DIST / path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    return root

def root_for(path): return "../" * path.count("/")

# ---------- building blocks ----------
def row(g, root, big=False):
    s = SPORTS[g["sport"]]
    if is_final(g):
        r = g["result"]; wl = "W" if r["iowa"] > r["opp"] else "L"
        right = f'<span class="score {wl.lower()}">{wl} {score_text(g)}</span>'
        aired = f' · scheduled on {e(outlet(g))}' if g["outlet"].get("value") else ""
        meta = f'{day_label(game_date(g))}{aired}'
    elif is_past(g):
        right = '<span class="score pending">Final · score coming</span>'
        aired = f' · scheduled on {e(outlet(g))}' if g["outlet"].get("value") else ""
        meta = f'{day_label(game_date(g))}{aired}'
    else:
        tba_cls = " tba" if not g["outlet"].get("value") else ""
        right = f'<span class="outlet{tba_cls}">{svc_dot(outlet(g))}{e(outlet(g))}</span>'
        meta = f'{"" if big else day_label(game_date(g)) + " · "}{time_html(g)}'
    tag = f' <span class="tag">{e(g["tag"])}</span>' if g.get("tag") else ""
    badges = "" if is_final(g) or is_past(g) or g["outlet"].get("status") == "tba" else f'<div class="badges">{badge(g["outlet"], short=True)}</div>'
    return f"""<a class="row{' big' if big else ''}"{window_attrs(g)} href="{link(root, game_path(g))}">
<div class="l"><div class="sport">{e(s['name'])}{tag}</div><div class="opp">{e(matchup(g))}</div>
<div class="meta">{meta}</div>{badges}</div><div class="r">{right}<span class="go" aria-hidden="true">›</span></div></a>"""

upcoming = sorted([g for g in GAMES if g.get("date") and not is_final(g) and game_date(g) >= TODAY],
                  key=lambda g: (g["date"], g["time"].get("value") or "99"))
finals = sorted([g for g in GAMES if is_final(g) or is_past(g)], key=lambda g: (g["date"], g["time"].get("value") or ""), reverse=True)
undated = [g for g in GAMES if not g.get("date")]

# ---------- home ----------
def build_home():
    root = ""
    today = sorted([g for g in GAMES if g.get("date") and game_date(g) == TODAY],
                   key=lambda g: (is_final(g), g["time"].get("value") or "99"))
    later = [g for g in upcoming if game_date(g) > TODAY][:8]
    if today:
        n = len(today)
        left = [g for g in today if not is_final(g)]
        sub = (f'{n} Iowa game{"s" if n > 1 else ""} today. Tap one for the watch link, radio and sources.' if left
               else f'Today\'s Iowa game{"s are" if n > 1 else " is"} final.')
        hero = (f'<h1 class="h" data-hero-h>Today <span class="dim">· {TODAY.strftime("%a, %b %-d")}</span></h1>'
                f'<p class="sub" data-hero-sub>{sub}</p>'
                + "".join(row(g, root, big=True) for g in today))
        if not left and upcoming:
            nxt = next((g for g in upcoming if game_date(g) > TODAY), None)
            if nxt:
                hero += f'<p class="sub next">Next up: {day_label(game_date(nxt), long=True)}</p>' + row(nxt, root, big=True)
                later = [g for g in upcoming if game_date(g) > TODAY][1:9]
    else:
        nxt = upcoming[0] if upcoming else None
        hero = ('<h1 class="h">No Iowa games today</h1>' +
                (f'<p class="sub">Next up: {day_label(game_date(nxt), long=True)}</p>' + row(nxt, root, big=True) if nxt else ""))
        later = upcoming[1:9]
    body = f"""<section class="glass hero">{hero}</section>
<section><h2>Coming up</h2>{''.join(row(g, root) for g in later) or '<p class="dim">Nothing scheduled yet.</p>'}</section>
{''.join(f'<section><h2>Postseason</h2>{row(g, root)}<p class="note">{e(g.get("note",""))}</p></section>' for g in undated)}
<section><h2>Recent results</h2>{''.join(row(g, root) for g in [f for f in finals if game_date(f) != TODAY][:5])}</section>
<section class="glass key"><h2>How sure are we?</h2><ul>
<li>{badge({'status':'confirmed'})} The broadcaster, or Iowa's own game-day notes, list this exact game.</li>
<li>{badge({'status':'listed'})} It's on a season schedule, but nobody has confirmed it closer to game time.</li>
<li>{badge({'status':'tba'})} Not announced yet. We still show what we know.</li>
<li>{badge({'status':'conflict'})} Two current listings disagree. We show both.</li></ul></section>"""
    page("", f"{SITE}: where to watch the Iowa game today",
         "What channel is the Iowa game on today? Every Iowa Hawkeyes game with the TV channel, stream and start time, with a source for each.", body,
         {"@context": "https://schema.org", "@type": "WebSite", "name": SITE, "url": f"{BASE_URL}/",
          "description": cfg["tagline"]})

# ---------- sport pages ----------
def build_sport(sid):
    s = SPORTS[sid]; path = s["slug"] + "/"; root = root_for(path)
    up = [g for g in upcoming if g["sport"] == sid]
    fin = [g for g in finals if g["sport"] == sid]
    und = [g for g in undated if g["sport"] == sid]
    w, l = record(fin)
    rec = f'<p class="sub rec">Record so far: <b>{w}–{l}</b></p>' if w or l else ""
    body = f"""<section class="glass hero"><h1 class="h">Iowa {e(s['name'].lower())} TV schedule <span class="dim">{e(s['season'])}</span></h1>
<p class="sub">Every game with the channel, stream and start time in your time zone. Tap a game for sources and the watch link.</p>{rec}</section>
{''.join(f'<section>{row(g, root, big=True)}<p class="note">{e(g.get("note",""))}</p></section>' for g in und)}
<section><h2>Upcoming</h2>{''.join(row(g, root) for g in up) or '<p class="dim">No upcoming games listed yet.</p>'}</section>
{f'<section><h2>Results</h2>{"".join(row(g, root) for g in fin)}</section>' if fin else ''}"""
    # short enough that Google shows the whole title (~60 characters)
    page(path, f"Iowa {caps(s['name'])} TV Schedule {s['season']} | {SITE}",
         f"Where to watch Iowa Hawkeyes {s['name'].lower()}: the TV channel, stream and start time for every {s['season']} game, with sources.", body,
         crumbs(path, s, ""))

# ---------- game pages ----------
def build_game(g):
    s = SPORTS[g["sport"]]; path = game_path(g); root = root_for(path)
    d = game_date(g); k = kickoff(g)
    o = outlet(g)
    watch = (f'<a class="btn" href="{e(g["watch_url"])}" rel="nofollow noopener" target="_blank" data-track="watch_click" data-game="{e(g['id'])}">Watch on {e(o)}</a>'
             if g.get("watch_url") and g["outlet"]["status"] == "confirmed" and not (is_final(g) or is_past(g)) else "")
    cal = f'<a class="btn ghost" href="{root}cal/{g["id"]}.ics" data-track="calendar_add" data-game="{g['id']}">Add to calendar</a>' if k and not is_final(g) and not is_past(g) else ""
    local = ""
    if o in cfg["local_tv_outlets"] and not (is_final(g) or is_past(g)):
        local = f'<div class="fact"><div class="k">Local TV</div><div class="v">{e(o)} is over the air. The local {e(o)} station carries it in your area. A city-by-city list is coming.</div></div>'
    radio = cfg["radio"]
    radio_v = (f'<a href="{e(radio["url"])}" target="_blank" rel="noopener">{e(radio["name"])}</a>' if radio.get("url") else e(radio["name"]))
    result = ""
    if is_final(g):
        r = g["result"]; wl = "Win" if r["iowa"] > r["opp"] else "Loss"
        ot = f', {e(r["ot"])}' if r.get("ot") else ""
        result = (f'<div class="final">Final: Iowa {r["iowa"]}, {e(g["opponent"])} {r["opp"]} ({wl}{ot})</div>'
                  f'<div class="src">Score source: {source_links(r.get("sources", []))}</div>')
    elif is_past(g):
        result = '<div class="final pending">Final score coming. We add it after we check it.</div>'
    when = f"{day_label(d, long=True)}" if d else "Date TBA"
    done = is_final(g) or is_past(g)
    h1 = f"{title_matchup(g)}: " + ("result and TV channel" if done else "where to watch")
    answer_label = "Scheduled on" if done else "Watch on"
    body = f"""<section class="glass answer"{window_attrs(g)}>
<div class="sport">{e(s['name'])}{(' · ' + e(g['tag'])) if g.get('tag') else ''}</div>
<h1 class="h">{e(h1)}</h1>
<div class="when">{e(when)} · {time_html(g)}</div>
<div class="big-outlet"><span class="k">{answer_label}</span><span class="v">{svc_dot(o)}{e(o)}</span></div>
<div class="badges">{badge(g['outlet'], past=done)}</div>{result}
<div class="actions">{watch}{cal}<button class="btn ghost share" type="button" data-track="share" data-game="{e(g['id'])}">Share</button></div>
</section>
<section class="glass facts"><h2>The details</h2>
<div class="fact"><div class="k">TV / stream</div><div class="v">{e(o)} {badge(g['outlet'], past=done)}
<div class="src">Source: {source_links(g['outlet'].get('sources', []))}</div>{f'<div class="note">{e(g["outlet"]["note"])}</div>' if g['outlet'].get('note') else ''}</div></div>
<div class="fact"><div class="k">Start time</div><div class="v">{time_html(g)} {badge(g['time'], past=done)}
<div class="src">Source: {source_links(g['time'].get('sources', []))}</div>{f'<div class="note">{e(g["time"]["note"])}</div>' if g['time'].get('note') else ''}</div></div>
<div class="fact"><div class="k">Where</div><div class="v">{e(g['venue'])}</div></div>
<div class="fact"><div class="k">Radio</div><div class="v">{radio_v}</div></div>{local}
{f'<p class="note">{e(g["note"])}</p>' if g.get('note') else ''}
<p class="dim">Something wrong? <a href="{link(root, 'report/')}?game={quote(s['name'] + ' ' + matchup(g) + ', ' + (d.strftime('%b %-d') if d else 'date TBA'))}">Report a correction</a> and we'll check it.</p>
</section>
<p class="back"><a href="{link(root, s['slug'] + '/')}">‹ Full {e(s['name'].lower())} schedule</a></p>"""
    desc = (f"What channel is {title_matchup(g)} on? {s['name']}, {when}: "
            f"{'TV/stream ' + o if o != 'TBA' else 'channel TBA'}"
            f"{', ' + clock(k) + ' Iowa time' if k else ''}. Checked and sourced.")
    jsonld = None
    if d:
        jsonld = {"@context": "https://schema.org", "@type": "SportsEvent",
                  "name": f"{title_matchup(g)} ({s['name']})", "sport": s["name"],
                  "startDate": k.isoformat() if k else g["date"],
                  "location": {"@type": "Place", "name": g["venue"]},
                  "competitor": [{"@type": "SportsTeam", "name": "Iowa Hawkeyes"},
                                 {"@type": "SportsTeam", "name": g["opponent"]}],
                  **({"homeTeam": {"@type": "SportsTeam", "name": "Iowa Hawkeyes"}, "awayTeam": {"@type": "SportsTeam", "name": g["opponent"]}} if g["site"] == "home"
                     else {"homeTeam": {"@type": "SportsTeam", "name": g["opponent"]}, "awayTeam": {"@type": "SportsTeam", "name": "Iowa Hawkeyes"}} if g["site"] == "away" else {}),
                  "image": f"{BASE_URL}/og.png",
                  "description": desc,
                  "eventStatus": "https://schema.org/EventScheduled",  # schema has no "completed" status
                  "url": f"{BASE_URL}/{path}"}
    page(path, game_title(g, s, d, done), desc, body, [b for b in (jsonld, crumbs(path, s, h1)) if b])
    if k and not is_final(g) and not is_past(g): write_ics(g, k, o)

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
    start = k.astimezone(timezone.utc); end = start + timedelta(hours=3 if g["sport"] == "fb" else 2)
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
    body = f"""<section class="glass prose"><h1 class="h">About {e(SITE)}</h1>
<p>Figuring out where the Iowa game is on shouldn't take five Google searches. BTN, FS1, FOX, Peacock, B1G+, ESPN+... it changes every game.</p>
<p>This site answers one question fast: <b>where can I watch the Iowa game?</b> Every game shows the channel or stream, the start time in your time zone, and <b>how sure we are</b>, with a link to the source.</p>
<h2>How it works</h2><ul>
<li>Right now each game is entered by hand from Iowa's schedules and TV announcements, the broadcasters' own listings and news reports, with a link to every source. Automatic checks are on the way.</li>
<li>The site rebuilds every night, so "Today" always means today.</li>
<li>Season schedules are a starting point. Closer to game time we look for the broadcaster's listing or Iowa's game-day notes before we call it Confirmed.</li>
<li>If two current listings disagree, we show both instead of guessing.</li></ul>
<h2>Who made this</h2><p>Built by {e(cfg['author']['name'])} ({e(cfg['author']['handle'])}), a Hawkeye living out of state who got tired of hunting for the channel. Something wrong? <a href="{link('../', 'report/')}">Tell us</a>.</p>
<p class="dim">Not affiliated with the University of Iowa, the Big Ten Conference or any network. Team names are used only to identify games.</p></section>"""
    page("about/", f"About | {SITE}", f"How {SITE} checks where every Iowa game is on.", body)

def build_report():
    body = """<section class="glass prose"><h1 class="h">Report a correction</h1>
<p>See a wrong channel or time? Tell us and we'll check it against the broadcaster.</p>
<form name="correction" method="POST" data-netlify="true" netlify-honeypot="company" class="form">
<input type="hidden" name="form-name" value="correction"><p class="hp" aria-hidden="true"><label>Leave empty <input name="company" tabindex="-1" autocomplete="off"></label></p>
<label>Which game?<input name="game" id="game" placeholder="e.g. Women's basketball at Drake, Dec 1" required></label>
<label>What's wrong?<textarea name="issue" rows="3" placeholder="e.g. It's on BTN, not FS1" required></textarea></label>
<label>Where did you see it? (optional)<input name="source" placeholder="Link or channel guide"></label>
<label>Email (optional, only if you want a reply)<input type="email" name="email" autocomplete="email"></label>
<button class="btn" type="submit">Send</button></form></section>"""
    page("report/", f"Report a correction | {SITE}", "See a wrong channel or start time for an Iowa game? Tell us and we'll check it against the broadcaster.", body)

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
    nxt = upcoming[0] if upcoming else None
    body = f"""<section class="glass hero"><h1 class="h">That page isn't here</h1>
<p class="sub">The link may be old, or the game moved. Here's what's next.</p>{row(nxt, "/", big=True) if nxt else ""}</section>
<section><h2>Schedules</h2>{"".join(f'<a class="row" href="/{s["slug"]}/"><div class="l"><div class="opp">Iowa {e(s["name"].lower())}</div></div><div class="r"><span class="go" aria-hidden="true">›</span></div></a>' for s in cfg["sports"])}</section>"""
    page("404.html", f"Page not found | {SITE}", "This page isn't here. Find the next Iowa game and every schedule.", body, noindex=True)

def build_extras():
    urls = [""] + [s["slug"] + "/" for s in cfg["sports"]] + [game_path(g) for g in GAMES] + ["about/"]
    sm = "".join(f"<url><loc>{BASE_URL}/{u}</loc></url>" for u in urls)
    (DIST / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>')
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n")
    for f in ("styles.css", "app.js", "icon.svg", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "og.png"): shutil.copy(SRC / f, DIST / f)
    (DIST / "site.webmanifest").write_text(json.dumps({"name": SITE, "short_name": SITE, "start_url": "/", "display": "standalone",
        "background_color": "#070707", "theme_color": "#070707",
        "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"}, {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}]}))

# ---------- checks + run log ----------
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
        if d == TODAY and g["outlet"]["status"] != "confirmed":
            warnings.append(f"TODAY {g['id']}: outlet is '{g['outlet']['status']}' ({outlet(g)}), needs a broadcaster or game-notes check")
        elif d and (d - TODAY).days <= 2 and g["outlet"]["status"] == "tba":
            warnings.append(f"{g['id']}: outlet still TBA with under 48h to go")
        if g["outlet"].get("status") == "conflict":
            warnings.append(f"CONFLICT {g['id']}: needs a human look")
        if k and hrs is not None and hrs < -4 and not is_final(g):
            warnings.append(f"{g['id']}: game should be over, no result entered")

def run_log(pages):
    snap_path = DATA / "last_build.json"
    prev = json.loads(snap_path.read_text()) if snap_path.exists() else {}
    snap = {g["id"]: {"time": g["time"].get("value"), "outlet": g["outlet"].get("value"),
                      "status": g["outlet"].get("status"),
                      "result": score_text(g) if is_final(g) else None} for g in GAMES}
    changes = []
    for gid, v in snap.items():
        p = prev.get(gid)
        if p is None: changes.append(f"new {gid}") if prev else None; continue
        for f_ in ("time", "outlet", "status", "result"):
            if p.get(f_) != v[f_]: changes.append(f"{gid} {f_}: {p[f_]} → {v[f_]}")
    snap_path.write_text(json.dumps(snap, indent=1))
    st = [g["outlet"]["status"] for g in GAMES if not is_final(g)]
    entry = {"run_at": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
             "result": "failed" if errors else ("partial" if warnings else "ok"),
             "pages": pages, "games": len(GAMES),
             "by_sport": {sid: sum(1 for g in GAMES if g["sport"] == sid) for sid in SPORTS},
             "finals": sum(1 for g in GAMES if is_final(g)),
             "outlets": {k: st.count(k) for k in ("confirmed", "listed", "tba", "conflict")},
             "changes": changes, "warnings": warnings, "errors": errors,
             "needs_brent": [w for w in warnings if w.startswith(("CONFLICT", "TODAY"))]}
    with open(DATA / "run-log.jsonl", "a") as fh: fh.write(json.dumps(entry) + "\n")
    return entry

# ---------- go ----------
if DIST.exists(): shutil.rmtree(DIST)
DIST.mkdir()
checks()
build_home()
for sid in SPORTS: build_sport(sid)
for g in GAMES: build_game(g)
build_about(); build_report(); build_me(); build_404(); build_extras()
pages = len(list(DIST.rglob("*.html")))
entry = run_log(pages)
print(json.dumps(entry, indent=2))
sys.exit(1 if errors else 0)
