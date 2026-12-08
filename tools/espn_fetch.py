#!/usr/bin/env python3
"""ESPN fetcher for Iowa Game Today (code only, no AI in the loop).

Reads ESPN's public team-schedule JSON for Iowa (football, men's and women's
basketball), lines each ESPN game up with a game in data/games.json, and then:

  * fills a fact ONLY when ours is empty (TBA time, TBA channel, missing final score)
  * never overwrites a value we already have, whoever it came from. ESPN's schedule
    is an aggregator, the weakest source kind, so anything already sourced outranks it
  * never touches a fact's `checked` date or sources when it only agrees with us
    (an aggregator agreeing must not make an old check look fresh)
  * flags disagreements, unmatched games and unknown channel names for Brent
  * appends one honest line to data/fetch-log.jsonl on every logged run

Modes:  --mode dry-run (default) reports what it would change and writes nothing
        but the log line; --mode write also updates games.json, then runs build.py
        and puts games.json back if the build rejects the change.

  python3 tools/espn_fetch.py                      # dry run against ESPN
  python3 tools/espn_fetch.py --mode write
  python3 tools/espn_fetch.py --fixtures tests/fixtures/espn --now 2026-12-08T15:00:00Z
  python3 tools/espn_fetch.py --trigger gameday    # quits quietly when no game needs a check
"""
import argparse, json, re, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
GAMES_PATH = DATA / "games.json"
LOG_PATH = DATA / "fetch-log.jsonl"
HOME = ZoneInfo("America/Chicago")
TEAM_ID = "2294"                       # ESPN's id for Iowa (same in every sport)
API = "https://site.api.espn.com/apis/site/v2/sports/{path}/teams/" + TEAM_ID + "/schedule"
USER_AGENT = "IowaGameTodayFetcher/1.0 (+https://iowagametoday.com/about/)"

# sport -> list of (feed name, ESPN path, seasontype or None). seasontype 3 = postseason.
FEEDS = {
    "mbb": [("mbb", "basketball/mens-college-basketball", None),
            ("mbb_post", "basketball/mens-college-basketball", 3)],
    "wbb": [("wbb", "basketball/womens-college-basketball", None),
            ("wbb_post", "basketball/womens-college-basketball", 3)],
    "fb":  [("fb2", "football/college-football", 2),
            ("fb3", "football/college-football", 3)],
}
# Our source id for each sport's ESPN schedule (kind "aggregator": it can never make a fact Confirmed).
ESPN_SOURCE = {
    "mbb": ("espn_mbb_sched", "ESPN team schedule", "https://www.espn.com/mens-college-basketball/team/schedule/_/id/2294"),
    "wbb": ("espn_wbb_sched", "ESPN team schedule", "https://www.espn.com/womens-college-basketball/team/schedule/_/id/2294"),
    "fb":  ("espn_fb_sched", "ESPN team schedule", "https://www.espn.com/college-football/team/schedule/_/id/2294"),
}

# Authority ladder (higher wins). The fetcher only writes where the current value's
# authority is below ESPN's, which in practice means only empty facts.
RANK = {"official_notes": 5, "broadcaster": 4, "official_release": 3, "official_schedule": 3,
        "news": 2, "aggregator": 1}
ESPN_RANK = RANK["aggregator"]

# ESPN media names -> the names this site uses. Anything not here is reported, never written.
NETWORKS = {
    "BTN": "BTN", "Big Ten Network": "BTN", "B1G+": "B1G+", "B1G Plus": "B1G+",
    "FS1": "FS1", "FS2": "FS2", "Fox": "FOX", "FOX": "FOX",
    "CBS": "CBS", "CBSSN": "CBS Sports Network", "CBS Sports Network": "CBS Sports Network",
    "NBC": "NBC", "NBCSN": "NBCSN", "Peacock": "Peacock",
    "ESPN": "ESPN", "ESPN2": "ESPN2", "ESPNU": "ESPNU", "ESPN+": "ESPN+", "ABC": "ABC",
    "TNT": "TNT", "truTV": "truTV", "TBS": "TBS", "ACCNX": "ACCNX",
}


# ---------- reading ESPN ----------
def fetch_feed(path, seasontype, retries=1):
    url = API.format(path=path) + (f"?seasontype={seasontype}" if seasontype else "")
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as ex:  # network, HTTP or JSON error: retried once, then reported
            last = ex
            if attempt < retries: time.sleep(3)
    raise RuntimeError(f"{type(last).__name__}: {last}")

def load_fixture(fixtures, name):
    p = Path(fixtures) / f"{name}.json"
    if not p.exists(): return {"events": []}       # a feed with no fixture = empty season
    return json.loads(p.read_text())

def network_names(broadcasts):
    """National TV/streaming outlets in our names, plus unknown and regional-only names."""
    known, unknown, regional = [], [], []
    for b in broadcasts or []:
        name = ((b.get("media") or {}).get("shortName") or b.get("names", [None])[0] or "").strip()
        if not name: continue
        market = ((b.get("market") or {}).get("type") or "National")
        if market != "National": regional.append(name); continue
        if name in NETWORKS:
            if NETWORKS[name] not in known: known.append(NETWORKS[name])
        else: unknown.append(name)
    return known, unknown, regional

def parse_event(ev, sport):
    """One ESPN event -> a flat dict, or None when Iowa isn't in it."""
    c = (ev.get("competitions") or [{}])[0]
    comps = c.get("competitors") or []
    me = next((x for x in comps if str(x.get("id") or (x.get("team") or {}).get("id")) == TEAM_ID), None)
    op = next((x for x in comps if x is not me), None)
    if not me or not op: return None
    start = datetime.fromisoformat((c.get("date") or ev["date"]).replace("Z", "+00:00"))
    time_valid = bool(c.get("timeValid", ev.get("timeValid", True)))
    # A TBD game carries a placeholder time (often midnight Eastern, e.g. 05:00Z), so its
    # Iowa-time date would land a day early. Take the date as ESPN means it: Eastern.
    local = start.astimezone(HOME if time_valid else ZoneInfo("America/New_York"))
    st = ((c.get("status") or {}).get("type") or {})
    def score(x):
        s = x.get("score")
        if isinstance(s, dict): s = s.get("displayValue", s.get("value"))
        try: return int(float(s))
        except (TypeError, ValueError): return None
    known, unknown, regional = network_names(c.get("broadcasts"))
    team = op.get("team") or {}
    return {"espn_id": str(ev.get("id")), "sport": sport, "date": local.date().isoformat(),
            "time": local.strftime("%H:%M") if time_valid else None,
            "neutral": bool(c.get("neutralSite")), "home_away": me.get("homeAway"),
            "opponent": team.get("location") or team.get("shortDisplayName") or team.get("displayName") or "?",
            "completed": bool(st.get("completed")), "state": st.get("state"), "status": st.get("name"),
            "iowa": score(me), "opp": score(op),
            "outlets": known, "unknown_networks": unknown, "regional_only": regional}


# ---------- matching ----------
def norm(name):
    n = name.lower().replace("&", " and ").replace("st.", "state")
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    return " ".join(n.split())

def same_team(a, b):
    a, b = norm(a), norm(b)
    return a == b or (len(a) > 3 and len(b) > 3 and (a in b or b in a))

def match(espn_games, ours):
    """Pair ESPN games with ours by sport + Iowa-time date + opponent name."""
    pairs, left_espn = [], []
    used = set()
    for e in espn_games:
        cands = [g for g in ours if g["sport"] == e["sport"] and g.get("date") == e["date"]
                 and g["id"] not in used and same_team(g["opponent"], e["opponent"])]
        if len(cands) == 1:
            pairs.append((e, cands[0])); used.add(cands[0]["id"])
        else:
            left_espn.append(e)
    left_ours = [g for g in ours if g["id"] not in used]
    return pairs, left_espn, left_ours


# ---------- comparing + filling ----------
def parts(v):
    if not v or " or " in v: return set()
    return {x.strip() for x in re.split(r"/| and ", v) if x.strip()}

def authority(fact, sources):
    return max((RANK.get(sources.get(s, {}).get("kind"), 0) for s in fact.get("sources", [])), default=0)

def compare_outlet(ours, espn):
    a, b = parts(ours), set(espn)
    if not a or not b: return "n/a"
    if a == b: return "agree"
    if a < b or b < a: return "overlap"          # one lists more ways to watch; not a contradiction
    return "disagree"

def process(pairs, db, mode, today, report):
    """Fill empty facts; record agreement and disagreement. Returns True if games.json changed."""
    sources = db["sources"]; changed = False
    def fill(g, name, value, sid, kind):
        nonlocal changed
        fact = g[name]
        if fact.get("value") is not None and authority(fact, sources) >= ESPN_RANK:
            report["kept_existing"] += 1
            return
        report[f"{'filled' if mode == 'write' else 'would_fill'}"][kind] += 1
        report["changes"].append(f"{g['id']} {name}: {fact.get('value') or 'TBA'} → {value} (ESPN)")
        if mode == "write":
            g[name] = {"value": value, "status": "listed", "sources": [sid], "checked": today,
                       "filled_by": "espn_fetch"}
            changed = True

    for e, g in pairs:
        if g.get("event"): continue
        sid = ESPN_SOURCE[g["sport"]][0]
        # channel
        if e["unknown_networks"]:
            report["needs_brent"].append(f"{g['id']}: ESPN lists a channel this site doesn't know ({', '.join(e['unknown_networks'])}); add it to NETWORKS in tools/espn_fetch.py")
        if not e["completed"]:
            o = g["outlet"].get("value")
            if o is None:
                if e["outlets"] and not e["unknown_networks"]:
                    fill(g, "outlet", " and ".join(e["outlets"]), sid, "outlet")
            else:
                verdict = compare_outlet(o, e["outlets"])
                if verdict in ("agree", "overlap"):
                    report["agreed"]["outlet"] += 1
                    if verdict == "overlap": report["notes"].append(f"{g['id']} outlet: ours '{o}', ESPN '{' + '.join(e['outlets'])}' (one lists more ways to watch)")
                elif verdict == "disagree":
                    report["disagree"]["outlet"] += 1
                    report["needs_brent"].append(f"DISAGREE {g['id']} outlet: ours '{o}' ({', '.join(g['outlet'].get('sources', []))}), ESPN '{' and '.join(e['outlets'])}'. Kept ours; check the network's own listing")
            # start time
            t = g["time"].get("value")
            if e["time"]:
                if t is None and not g["time"].get("display"):
                    fill(g, "time", e["time"], sid, "time")
                elif t is not None and t == e["time"]:
                    report["agreed"]["time"] += 1
                elif t is not None:
                    report["disagree"]["time"] += 1
                    report["needs_brent"].append(f"DISAGREE {g['id']} time: ours {t} Iowa ({', '.join(g['time'].get('sources', []))}), ESPN {e['time']} Iowa. Kept ours")
        # final score
        if e["completed"] and e["iowa"] is not None and e["opp"] is not None:
            r = g.get("result")
            if r is None:
                report[f"{'filled' if mode == 'write' else 'would_fill'}"]["result"] += 1
                report["changes"].append(f"{g['id']} result: none → Iowa {e['iowa']}, {g['opponent']} {e['opp']} (ESPN)")
                if mode == "write":
                    g["result"] = {"iowa": e["iowa"], "opp": e["opp"], "sources": [sid], "filled_by": "espn_fetch"}
                    changed = True
            elif "iowa" in r and (r["iowa"], r["opp"]) == (e["iowa"], e["opp"]):
                report["agreed"]["result"] += 1
            elif "iowa" in r:
                report["disagree"]["result"] += 1
                report["needs_brent"].append(f"DISAGREE {g['id']} score: ours {r['iowa']}-{r['opp']}, ESPN {e['iowa']}-{e['opp']}. Kept ours")
    if changed:
        for sport, (sid, label, url) in ESPN_SOURCE.items():
            sources.setdefault(sid, {"label": label, "url": url, "kind": "aggregator"})
    return changed


# ---------- the run ----------
def needs_gameday_check(games, now):
    """Game-day runs only matter if a fetchable game is today, or one from yesterday still has no score."""
    today = now.astimezone(HOME).date()
    for g in games:
        if g["sport"] not in FEEDS or not g.get("date") or g.get("event"): continue
        d = datetime.fromisoformat(g["date"]).date()
        if d == today or (d == today - timedelta(days=1) and "result" not in g): return True
    return False

def last_logged_run():
    if not LOG_PATH.exists(): return None
    lines = [l for l in LOG_PATH.read_text().splitlines() if l.strip()]
    return json.loads(lines[-1]) if lines else None

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["dry-run", "write"], default="dry-run")
    ap.add_argument("--trigger", choices=["manual", "morning", "gameday"], default="manual")
    ap.add_argument("--fixtures", help="read ESPN JSON from this folder instead of the network (tests)")
    ap.add_argument("--now", help="pretend it's this time, e.g. 2026-12-08T15:00:00Z")
    ap.add_argument("--no-build", action="store_true", help="skip the build.py check after a write (tests)")
    ap.add_argument("--log", default=str(LOG_PATH))
    args = ap.parse_args(argv)
    now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(timezone.utc)
    today = now.astimezone(HOME).date().isoformat()

    original = GAMES_PATH.read_text()
    db = json.loads(original)
    games = db["games"]

    if args.trigger == "gameday" and not needs_gameday_check(games, now):
        print(json.dumps({"result": "skipped", "why": "no Iowa football or basketball game today, and yesterday's are scored"}))
        return 0

    prev = last_logged_run()
    report = {"run_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "trigger": args.trigger, "mode": args.mode,
              "source": "fixtures" if args.fixtures else "espn", "result": None,
              "previous_run_at": prev and prev.get("run_at"), "missed": 0,
              "feeds": {}, "espn_games": 0, "matched": 0,
              "filled": {"outlet": 0, "time": 0, "result": 0}, "would_fill": {"outlet": 0, "time": 0, "result": 0},
              "agreed": {"outlet": 0, "time": 0, "result": 0}, "disagree": {"outlet": 0, "time": 0, "result": 0},
              "kept_existing": 0, "unmatched_espn": 0, "unmatched_ours_next_14_days": 0,
              "changes": [], "notes": [], "warnings": [], "errors": [], "needs_brent": []}

    # Missed runs: the morning run should land every day. A gap over 30 hours means at least one was skipped.
    if prev and prev.get("run_at") and args.trigger == "morning":
        gap = (now - datetime.fromisoformat(prev["run_at"].replace("Z", "+00:00"))).total_seconds() / 3600
        if gap > 30:
            report["missed"] = int(gap // 24)
            report["warnings"].append(f"MISSED about {report['missed']} daily run(s): last logged run was {prev['run_at']}")

    espn = []
    for sport, feeds in FEEDS.items():
        for name, path, stype in feeds:
            t0 = time.time()
            try:
                doc = load_fixture(args.fixtures, name) if args.fixtures else fetch_feed(path, stype)
                evs = [x for x in (parse_event(ev, sport) for ev in doc.get("events", [])) if x]
                espn += evs
                report["feeds"][name] = {"ok": True, "games": len(evs), "ms": int((time.time() - t0) * 1000)}
            except Exception as ex:
                report["feeds"][name] = {"ok": False, "games": 0, "error": str(ex)[:200]}
                report["errors"].append(f"feed {name}: {str(ex)[:200]}")
    report["espn_games"] = len(espn)

    ours = [g for g in games if g["sport"] in FEEDS and not g.get("event")]
    pairs, left_espn, left_ours = match(espn, ours)
    report["matched"] = len(pairs)
    for e in left_espn:
        near = [g for g in left_ours if g["sport"] == e["sport"] and same_team(g["opponent"], e["opponent"])
                and abs((datetime.fromisoformat(g["date"]) - datetime.fromisoformat(e["date"])).days) <= 7]
        if near:
            report["needs_brent"].append(f"DATE? {near[0]['id']}: ESPN has this game on {e['date']}, we have {near[0]['date']}. Not changed")
        else:
            report["needs_brent"].append(f"NEW? ESPN lists {e['sport']} {'vs' if e['home_away'] == 'home' else 'at'} {e['opponent']} on {e['date']} that isn't in games.json. Not added")
    report["unmatched_espn"] = len(left_espn)
    sports_ok = {s for s, feeds in FEEDS.items() if any(report["feeds"].get(n, {}).get("ok") for n, _, _ in feeds)}
    soon = [g for g in left_ours if g["sport"] in sports_ok and g.get("date")
            and 0 <= (datetime.fromisoformat(g["date"]).date() - now.astimezone(HOME).date()).days <= 14]
    report["unmatched_ours_next_14_days"] = len(soon)
    for g in soon:
        report["warnings"].append(f"{g['id']}: not found on ESPN's schedule (check the date and opponent)")

    changed = process(pairs, db, args.mode, today, report)

    if changed:
        GAMES_PATH.write_text(json.dumps(db, indent=1, ensure_ascii=False) + "\n")
        if not args.no_build:
            b = subprocess.run([sys.executable, str(ROOT / "build.py")], cwd=ROOT, capture_output=True, text=True)
            if b.returncode != 0:
                GAMES_PATH.write_text(original)       # the build said no: put the old data back
                report["errors"].append("build.py rejected the change, games.json put back: " + (b.stdout[-300:] or b.stderr[-300:]).replace("\n", " "))
                report["changes"] = [c + " [rolled back]" for c in report["changes"]]

    feeds_ok = [f["ok"] for f in report["feeds"].values()]
    if not any(feeds_ok) or any(e.startswith("build.py rejected") for e in report["errors"]):
        report["result"] = "failed"
    elif report["errors"] or report["needs_brent"] or report["warnings"]:
        report["result"] = "partial"
    else:
        report["result"] = "ok"

    with open(args.log, "a") as fh: fh.write(json.dumps(report, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if report["result"] == "failed" else 0

if __name__ == "__main__":
    sys.exit(main())
