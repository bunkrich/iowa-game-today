#!/usr/bin/env python3
"""Schedule fetcher for Iowa Game Today (code only, no AI in the loop).

Sources, both run by the same people and both allowing scheduled, automated use
with a free API key (https://collegefootballdata.com/terms, Dec 2026: "Server-side
caching and scheduled polling are encouraged"; commercial use permitted):
  * football            CollegeFootballData.com    (CFBD)  /games + /games/media
  * men's basketball    CollegeBasketballData.com  (CBBD)  /games + /games/media
Women's basketball and wrestling have no source we're allowed to automate yet, so
they stay hand-entered (each run says so in the log).

For every game it lines up with data/games.json (sport + Iowa date + opponent) it:
  * fills a fact ONLY when ours is empty (TBA time, TBA channel, missing final score)
  * never overwrites a value we already have, whoever it came from. These APIs are
    aggregators, the weakest source kind, so anything already sourced outranks them
  * never touches a fact's `checked` date or sources when it only agrees with us
    (an aggregator agreeing must not make an old check look fresh)
  * flags disagreements, unmatched games and unknown channel names for Brent
  * appends one honest line to data/fetch-log.jsonl on every logged run

Modes:  --mode dry-run (default) reports what it would change and writes only the log;
        --mode write also updates games.json, then runs build.py and puts games.json
        back if the build rejects the change.
Keys:   CFBD_API_KEY (and CBBD_API_KEY if collegebasketballdata.com issues its own;
        otherwise the CFBD key is used for both). Keys stay server-side (GitHub secrets).

  python3 tools/fetch_schedules.py                       # dry run, live APIs
  python3 tools/fetch_schedules.py --mode write
  python3 tools/fetch_schedules.py --fixtures tests/fixtures --now 2026-12-08T15:00:00Z
  python3 tools/fetch_schedules.py --trigger gameday     # quits quietly when no game needs a check
"""
import argparse, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
GAMES_PATH = DATA / "games.json"
LOG_PATH = DATA / "fetch-log.jsonl"
HOME = ZoneInfo("America/Chicago")
EASTERN = ZoneInfo("America/New_York")
TEAM = "Iowa"
USER_AGENT = "IowaGameTodayFetcher/2.0 (+https://iowagametoday.com/about/)"

# sport -> (feed name, base URL, key env vars, season rule, our source id, label, url)
SOURCES_BY_SPORT = {
    "fb":  {"feed": "cfbd", "base": "https://api.collegefootballdata.com", "keys": ["CFBD_API_KEY"],
            "season_param": "year", "extra": {"seasonType": "both"},
            "sid": "cfbd", "label": "CollegeFootballData.com", "url": "https://collegefootballdata.com"},
    "mbb": {"feed": "cbbd", "base": "https://api.collegebasketballdata.com", "keys": ["CBBD_API_KEY", "CFBD_API_KEY"],
            "season_param": "season", "extra": {},
            "sid": "cbbd", "label": "CollegeBasketballData.com", "url": "https://collegebasketballdata.com"},
}
NOT_AUTOMATED = {"wbb": "no source that allows automated use yet", "wr": "no source that allows automated use yet"}

# Authority ladder (higher wins). The fetcher only writes where the current value's
# authority is below the API's, which in practice means only empty facts.
RANK = {"official_notes": 5, "broadcaster": 4, "official_release": 3, "official_schedule": 3,
        "news": 2, "aggregator": 1}
API_RANK = RANK["aggregator"]

# Broadcast names as the APIs spell them -> the names this site uses. Anything not here
# is reported, never written.
NETWORKS = {
    "BTN": "BTN", "Big Ten Network": "BTN", "B1G+": "B1G+", "B1G Plus": "B1G+", "Big Ten Plus": "B1G+",
    "FS1": "FS1", "FS2": "FS2", "Fox": "FOX", "FOX": "FOX",
    "CBS": "CBS", "CBSSN": "CBS Sports Network", "CBS Sports Network": "CBS Sports Network",
    "NBC": "NBC", "NBCSN": "NBCSN", "Peacock": "Peacock",
    "ESPN": "ESPN", "ESPN2": "ESPN2", "ESPNU": "ESPNU", "ESPN+": "ESPN+", "ABC": "ABC",
    "TNT": "TNT", "truTV": "truTV", "TBS": "TBS", "ACCNX": "ACCNX",
}
IGNORED_MEDIA = {"radio"}


def pick(row, *names, default=None):
    """APIs move between camelCase and snake_case; take the first name present."""
    for n in names:
        if n in row and row[n] is not None: return row[n]
    return default

def season_for(sport, today):
    if sport == "fb": return today.year if today.month >= 3 else today.year - 1          # Jan bowls = last season
    return today.year + 1 if today.month >= 8 else today.year                             # 2026-27 season = 2027


# ---------- reading the APIs ----------
def http_get(base, path, params, key, retries=1):
    url = f"{base}{path}?{urllib.parse.urlencode(params)}"
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                                                       "Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as ex:
            last = ex
            if ex.code in (401, 403): break                  # bad key: retrying won't help
        except Exception as ex:
            last = ex
        if attempt < retries: time.sleep(3)
    raise RuntimeError(f"{type(last).__name__}: {last}")

def load_fixture(fixtures, name):
    p = Path(fixtures) / f"{name}.json"
    if not p.exists(): return []
    doc = json.loads(p.read_text())
    return doc["rows"] if isinstance(doc, dict) else doc

def network_names(media_rows):
    known, unknown = [], []
    for m in media_rows:
        name = (m.get("name") or "").strip()
        if not name or (m.get("type") or "").lower() in IGNORED_MEDIA: continue
        if name in NETWORKS:
            if NETWORKS[name] not in known: known.append(NETWORKS[name])
        elif name not in unknown: unknown.append(name)
    return known, unknown

def media_of(row):
    """One API media row -> list of {'name', 'type'} (CFBD: one row per outlet; CBBD: a broadcasts list)."""
    if "broadcasts" in row or "Broadcasts" in row:
        return [{"name": pick(b, "broadcastName", "broadcast_name", "name"),
                 "type": pick(b, "broadcastType", "broadcast_type", "type")} for b in (pick(row, "broadcasts") or [])]
    name = pick(row, "outlet", "Outlet")
    return [{"name": name, "type": pick(row, "mediaType", "media_type")}] if name else []

def normalize(sport, game_row, media_rows):
    """One API game (+ its media rows) -> a flat dict, or None when Iowa isn't in it."""
    home, away = pick(game_row, "homeTeam", "home_team"), pick(game_row, "awayTeam", "away_team")
    if TEAM not in (home, away): return None
    iowa_home = home == TEAM
    start_raw = pick(game_row, "startDate", "start_date", "startTime", "start_time")
    start = datetime.fromisoformat(str(start_raw).replace("Z", "+00:00"))
    if start.tzinfo is None: start = start.replace(tzinfo=timezone.utc)
    tbd = bool(pick(game_row, "startTimeTBD", "startTimeTbd", "start_time_tbd", "isStartTimeTBD", "is_start_time_tbd", default=False))
    # A TBD game carries a placeholder time (often midnight Eastern), so its Iowa date
    # would land a day early. Take the date as the source means it: Eastern.
    local = start.astimezone(EASTERN if tbd else HOME)
    hp, ap = pick(game_row, "homePoints", "home_points"), pick(game_row, "awayPoints", "away_points")
    status = str(pick(game_row, "status", default="")).lower()
    completed = bool(pick(game_row, "completed", default=False)) or status == "final"
    media = [m for r in media_rows for m in media_of(r)]
    known, unknown = network_names(media)
    return {"api_id": str(pick(game_row, "id", "gameId", "game_id")), "sport": sport,
            "date": local.date().isoformat(), "time": None if tbd else local.strftime("%H:%M"),
            "neutral": bool(pick(game_row, "neutralSite", "neutral_site", default=False)),
            "home_away": "home" if iowa_home else "away", "opponent": away if iowa_home else home,
            "completed": completed and hp is not None and ap is not None,
            "iowa": hp if iowa_home else ap, "opp": ap if iowa_home else hp,
            "outlets": known, "unknown_networks": unknown}

def fetch_sport(sport, cfg, season, fixtures, keys):
    """-> list of normalized games for one sport. Raises on a source failure."""
    if fixtures:
        games = load_fixture(fixtures, f"{cfg['feed']}_games")
        media = load_fixture(fixtures, f"{cfg['feed']}_media")
    else:
        key = next((keys[k] for k in cfg["keys"] if keys.get(k)), None)
        if not key: raise RuntimeError(f"no API key set ({' or '.join(cfg['keys'])})")
        params = {cfg["season_param"]: season, "team": TEAM, **cfg["extra"]}
        games = http_get(cfg["base"], "/games", params, key)
        media = http_get(cfg["base"], "/games/media", params, key)
    by_id = {}
    for m in media:
        by_id.setdefault(str(pick(m, "id", "gameId", "game_id")), []).append(m)
    out = [normalize(sport, g, by_id.get(str(pick(g, "id", "gameId", "game_id")), [])) for g in games]
    return [x for x in out if x]


# ---------- matching ----------
def norm(name):
    n = name.lower().replace("&", " and ").replace("st.", "state")
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    return " ".join(n.split())

def same_team(a, b):
    a, b = norm(a), norm(b)
    return a == b or (len(a) > 3 and len(b) > 3 and (a in b or b in a))

def match(api_games, ours):
    """Pair API games with ours by sport + Iowa-time date + opponent name."""
    pairs, left_api, used = [], [], set()
    for e in api_games:
        cands = [g for g in ours if g["sport"] == e["sport"] and g.get("date") == e["date"]
                 and g["id"] not in used and same_team(g["opponent"], e["opponent"])]
        if len(cands) == 1:
            pairs.append((e, cands[0])); used.add(cands[0]["id"])
        else:
            left_api.append(e)
    return pairs, left_api, [g for g in ours if g["id"] not in used]


# ---------- comparing + filling ----------
def parts(v):
    if not v or " or " in v: return set()
    return {x.strip() for x in re.split(r"/| and ", v) if x.strip()}

def authority(fact, sources):
    return max((RANK.get(sources.get(s, {}).get("kind"), 0) for s in fact.get("sources", [])), default=0)

def compare_outlet(ours, api):
    a, b = parts(ours), set(api)
    if not a or not b: return "n/a"
    if a == b: return "agree"
    if a < b or b < a: return "overlap"          # one lists more ways to watch; not a contradiction
    return "disagree"

def process(pairs, db, mode, today, report):
    """Fill empty facts; record agreement and disagreement. Returns True if games.json changed."""
    sources = db["sources"]; changed = False
    bucket = "filled" if mode == "write" else "would_fill"
    def fill(g, name, value, sid):
        nonlocal changed
        fact = g[name]
        if fact.get("value") is not None and authority(fact, sources) >= API_RANK:
            report["kept_existing"] += 1
            return
        report[bucket][name] += 1
        report["changes"].append(f"{g['id']} {name}: {fact.get('value') or 'TBA'} → {value} ({sid.upper()})")
        if mode == "write":
            g[name] = {"value": value, "status": "listed", "sources": [sid], "checked": today, "filled_by": "fetch_schedules"}
            changed = True

    for e, g in pairs:
        if g.get("event"): continue
        sid = SOURCES_BY_SPORT[g["sport"]]["sid"]
        if e["unknown_networks"]:
            report["needs_brent"].append(f"{g['id']}: {sid.upper()} lists a channel this site doesn't know ({', '.join(e['unknown_networks'])}); add it to NETWORKS in tools/fetch_schedules.py")
        if not e["completed"]:
            o = g["outlet"].get("value")
            if o is None:
                if e["outlets"] and not e["unknown_networks"]:
                    fill(g, "outlet", " and ".join(e["outlets"]), sid)
            else:
                verdict = compare_outlet(o, e["outlets"])
                if verdict in ("agree", "overlap"):
                    report["agreed"]["outlet"] += 1
                    if verdict == "overlap":
                        report["notes"].append(f"{g['id']} outlet: ours '{o}', {sid.upper()} '{' + '.join(e['outlets'])}' (one lists more ways to watch)")
                elif verdict == "disagree":
                    report["disagree"]["outlet"] += 1
                    report["needs_brent"].append(f"DISAGREE {g['id']} outlet: ours '{o}' ({', '.join(g['outlet'].get('sources', []))}), {sid.upper()} '{' and '.join(e['outlets'])}'. Kept ours; check the network's own listing")
            t = g["time"].get("value")
            if e["time"]:
                if t is None and not g["time"].get("display"):
                    fill(g, "time", e["time"], sid)
                elif t == e["time"]:
                    report["agreed"]["time"] += 1
                elif t is not None:
                    report["disagree"]["time"] += 1
                    report["needs_brent"].append(f"DISAGREE {g['id']} time: ours {t} Iowa ({', '.join(g['time'].get('sources', []))}), {sid.upper()} {e['time']} Iowa. Kept ours")
        if e["completed"]:
            r = g.get("result")
            if r is None:
                report[bucket]["result"] += 1
                report["changes"].append(f"{g['id']} result: none → Iowa {e['iowa']}, {g['opponent']} {e['opp']} ({sid.upper()})")
                if mode == "write":
                    g["result"] = {"iowa": e["iowa"], "opp": e["opp"], "sources": [sid], "filled_by": "fetch_schedules"}
                    changed = True
            elif "iowa" in r and (r["iowa"], r["opp"]) == (e["iowa"], e["opp"]):
                report["agreed"]["result"] += 1
            elif "iowa" in r:
                report["disagree"]["result"] += 1
                report["needs_brent"].append(f"DISAGREE {g['id']} score: ours {r['iowa']}-{r['opp']}, {sid.upper()} {e['iowa']}-{e['opp']}. Kept ours")
    if changed:
        for cfg in SOURCES_BY_SPORT.values():
            sources.setdefault(cfg["sid"], {"label": cfg["label"], "url": cfg["url"], "kind": "aggregator"})
    return changed


# ---------- the run ----------
def sports_needing_gameday_check(games, now):
    """Game-day runs only matter for a sport with a game today, or yesterday's still unscored."""
    today = now.astimezone(HOME).date(); out = set()
    for g in games:
        if g["sport"] not in SOURCES_BY_SPORT or not g.get("date") or g.get("event"): continue
        d = datetime.fromisoformat(g["date"]).date()
        if d == today or (d == today - timedelta(days=1) and "result" not in g): out.add(g["sport"])
    return out

def last_logged_run(path):
    if not path.exists(): return None
    lines = [l for l in path.read_text().splitlines() if l.strip()]
    return json.loads(lines[-1]) if lines else None

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["dry-run", "write"], default="dry-run")
    ap.add_argument("--trigger", choices=["manual", "morning", "gameday"], default="manual")
    ap.add_argument("--fixtures", help="read API JSON from this folder instead of the network (tests)")
    ap.add_argument("--now", help="pretend it's this time, e.g. 2026-12-08T15:00:00Z")
    ap.add_argument("--no-build", action="store_true", help="skip the build.py check after a write (tests)")
    ap.add_argument("--log", default=str(LOG_PATH))
    args = ap.parse_args(argv)
    log_path = Path(args.log)
    now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(timezone.utc)
    today = now.astimezone(HOME).date()

    original = GAMES_PATH.read_text()
    db = json.loads(original)
    games = db["games"]

    sports = list(SOURCES_BY_SPORT)
    if args.trigger == "gameday":
        sports = [s for s in sports if s in sports_needing_gameday_check(games, now)]
        if not sports:
            print(json.dumps({"result": "skipped", "why": "no Iowa football or men's basketball game today, and yesterday's are scored"}))
            return 0

    prev = last_logged_run(log_path)
    report = {"run_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "trigger": args.trigger, "mode": args.mode,
              "source": "fixtures" if args.fixtures else "api", "result": None,
              "previous_run_at": prev and prev.get("run_at"), "missed": 0,
              "feeds": {}, "not_automated": NOT_AUTOMATED, "api_games": 0, "matched": 0,
              "filled": {"outlet": 0, "time": 0, "result": 0}, "would_fill": {"outlet": 0, "time": 0, "result": 0},
              "agreed": {"outlet": 0, "time": 0, "result": 0}, "disagree": {"outlet": 0, "time": 0, "result": 0},
              "kept_existing": 0, "unmatched_api": 0, "unmatched_ours_next_14_days": 0,
              "changes": [], "notes": [], "warnings": [], "errors": [], "needs_brent": []}

    # Missed runs: the morning run should land every day. A gap over 30 hours means at least one was skipped.
    if prev and prev.get("run_at") and args.trigger == "morning":
        gap = (now - datetime.fromisoformat(prev["run_at"].replace("Z", "+00:00"))).total_seconds() / 3600
        if gap > 30:
            report["missed"] = int(gap // 24)
            report["warnings"].append(f"MISSED about {report['missed']} daily run(s): last logged run was {prev['run_at']}")

    keys = {k: os.environ.get(k, "").strip() for cfg in SOURCES_BY_SPORT.values() for k in cfg["keys"]}
    api = []
    for sport in sports:
        cfg = SOURCES_BY_SPORT[sport]; season = season_for(sport, today); t0 = time.time()
        try:
            evs = fetch_sport(sport, cfg, season, args.fixtures, keys)
            api += evs
            report["feeds"][sport] = {"ok": True, "source": cfg["feed"], "season": season, "games": len(evs),
                                      "ms": int((time.time() - t0) * 1000)}
            if not evs: report["warnings"].append(f"{cfg['feed']} returned no Iowa {sport} games for season {season}")
        except Exception as ex:
            report["feeds"][sport] = {"ok": False, "source": cfg["feed"], "season": season, "games": 0, "error": str(ex)[:200]}
            report["errors"].append(f"{cfg['feed']} ({sport}): {str(ex)[:200]}")
    report["api_games"] = len(api)

    ours = [g for g in games if g["sport"] in sports and not g.get("event")]
    pairs, left_api, left_ours = match(api, ours)
    report["matched"] = len(pairs)
    for e in left_api:
        near = [g for g in left_ours if g["sport"] == e["sport"] and same_team(g["opponent"], e["opponent"])
                and abs((datetime.fromisoformat(g["date"]) - datetime.fromisoformat(e["date"])).days) <= 7]
        src = SOURCES_BY_SPORT[e["sport"]]["feed"].upper()
        if near:
            report["needs_brent"].append(f"DATE? {near[0]['id']}: {src} has this game on {e['date']}, we have {near[0]['date']}. Not changed")
        else:
            report["needs_brent"].append(f"NEW? {src} lists {e['sport']} {'vs' if e['home_away'] == 'home' else 'at'} {e['opponent']} on {e['date']} that isn't in games.json. Not added")
    report["unmatched_api"] = len(left_api)
    sports_ok = {s for s, f in report["feeds"].items() if f["ok"] and f["games"]}
    soon = [g for g in left_ours if g["sport"] in sports_ok and g.get("date")
            and 0 <= (datetime.fromisoformat(g["date"]).date() - today).days <= 14]
    report["unmatched_ours_next_14_days"] = len(soon)
    for g in soon:
        report["warnings"].append(f"{g['id']}: not found in {SOURCES_BY_SPORT[g['sport']]['feed'].upper()} (check the date and opponent)")

    changed = process(pairs, db, args.mode, today.isoformat(), report)

    if changed:
        GAMES_PATH.write_text(json.dumps(db, indent=1, ensure_ascii=False) + "\n")
        if not args.no_build:
            b = subprocess.run([sys.executable, str(ROOT / "build.py")], cwd=ROOT, capture_output=True, text=True)
            if b.returncode != 0:
                GAMES_PATH.write_text(original)       # the build said no: put the old data back
                report["errors"].append("build.py rejected the change, games.json put back: " + (b.stdout[-300:] or b.stderr[-300:]).replace("\n", " "))
                report["changes"] = [c + " [rolled back]" for c in report["changes"]]

    if not any(f["ok"] for f in report["feeds"].values()) or any(e.startswith("build.py rejected") for e in report["errors"]):
        report["result"] = "failed"
    elif report["errors"] or report["needs_brent"] or report["warnings"]:
        report["result"] = "partial"
    else:
        report["result"] = "ok"

    with open(log_path, "a") as fh: fh.write(json.dumps(report, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if report["result"] == "failed" else 0

if __name__ == "__main__":
    sys.exit(main())
