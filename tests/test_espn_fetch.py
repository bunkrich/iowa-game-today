"""Tests for tools/espn_fetch.py, run against real ESPN data captured Dec 7-8, 2026.

  python3 -m unittest discover -s tests -v
"""
import copy, io, json, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import espn_fetch as F  # noqa: E402

FIX = str(ROOT / "tests" / "fixtures" / "espn")
NOW = "2026-12-08T15:00:00Z"
REAL = json.loads((ROOT / "data" / "games.json").read_text())


class FetchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.games = self.tmp / "games.json"
        self.log = self.tmp / "fetch-log.jsonl"
        self.db = copy.deepcopy(REAL)
        self.p1 = mock.patch.object(F, "GAMES_PATH", self.games)
        self.p2 = mock.patch.object(F, "LOG_PATH", self.log)
        self.p1.start(); self.p2.start()

    def tearDown(self):
        self.p1.stop(); self.p2.stop()

    def game(self, gid, db=None):
        return next(g for g in (db or self.db)["games"] if g["id"] == gid)

    def run_fetch(self, *extra, fixtures=FIX):
        self.games.write_text(json.dumps(self.db, indent=1, ensure_ascii=False) + "\n")
        args = ["--now", NOW, "--log", str(self.log), "--no-build", *extra]
        if fixtures: args += ["--fixtures", fixtures]
        with redirect_stdout(io.StringIO()):
            code = F.main(args)
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return code, (json.loads(lines[-1]) if lines else None), json.loads(self.games.read_text())

    # --- the honest dry run on today's real data ---
    def test_dry_run_changes_nothing_and_logs_one_line(self):
        before = self.games.read_text() if self.games.exists() else None
        code, rep, after = self.run_fetch()
        self.assertEqual(code, 0)
        self.assertEqual(after, self.db)                       # games.json untouched
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        self.assertEqual(rep["mode"], "dry-run")
        self.assertEqual(rep["espn_games"], 75)
        self.assertEqual(rep["matched"], 75)                   # UCLA's TBD placeholder date lines up too
        self.assertEqual(rep["would_fill"]["result"], 1)       # Indiana final, Dec 7
        self.assertIn("mbb-2026-12-07-indiana result", rep["changes"][0])
        self.assertEqual(rep["disagree"], {"outlet": 0, "time": 0, "result": 0})
        self.assertEqual(rep["result"], "ok")

    # --- filling only what's empty ---
    def test_write_fills_tba_channel_time_and_missing_score(self):
        g = self.game("wbb-2026-12-13-southern")
        g["outlet"] = {"value": None, "status": "tba"}
        g["time"] = {"value": None, "status": "tba"}
        code, rep, after = self.run_fetch("--mode", "write")
        s = self.game("wbb-2026-12-13-southern", after)
        self.assertEqual(s["outlet"]["value"], "B1G+")
        self.assertEqual(s["outlet"]["sources"], ["espn_wbb_sched"])
        self.assertEqual(s["outlet"]["checked"], "2026-12-08")
        self.assertEqual(s["time"]["value"], "12:00")          # 18:00Z = noon in Iowa
        self.assertEqual(self.game("mbb-2026-12-07-indiana", after)["result"]["iowa"], 71)
        self.assertEqual(self.game("mbb-2026-12-07-indiana", after)["result"]["opp"], 91)
        self.assertEqual(after["sources"]["espn_fb_sched"]["kind"], "aggregator")
        self.assertEqual(rep["filled"], {"outlet": 1, "time": 1, "result": 1})

    def test_never_overwrites_and_flags_disagreement(self):
        self.game("mbb-2026-12-10-iowa-state")["outlet"]["value"] = "BTN"   # ESPN says FS1
        self.game("wbb-2026-12-09-iowa-state")["time"]["value"] = "18:30"   # ESPN says 19:00
        code, rep, after = self.run_fetch("--mode", "write")
        self.assertEqual(self.game("mbb-2026-12-10-iowa-state", after)["outlet"]["value"], "BTN")
        self.assertEqual(self.game("wbb-2026-12-09-iowa-state", after)["time"]["value"], "18:30")
        self.assertEqual(rep["disagree"]["outlet"], 1)
        self.assertEqual(rep["disagree"]["time"], 1)
        self.assertTrue(any(n.startswith("DISAGREE mbb-2026-12-10-iowa-state outlet") for n in rep["needs_brent"]))
        self.assertEqual(rep["result"], "partial")

    def test_agreement_never_touches_checked_or_sources(self):
        code, rep, after = self.run_fetch("--mode", "write")
        for gid in ("mbb-2026-12-10-iowa-state", "mbb-2026-12-13-western-illinois"):
            self.assertEqual(self.game(gid, after)["outlet"], self.game(gid)["outlet"])
            self.assertEqual(self.game(gid, after)["time"], self.game(gid)["time"])

    def test_score_disagreement_kept(self):
        self.game("fb-2026-09-05-northern-illinois")["result"]["iowa"] = 41
        code, rep, after = self.run_fetch("--mode", "write")
        self.assertEqual(self.game("fb-2026-09-05-northern-illinois", after)["result"]["iowa"], 41)
        self.assertTrue(any("score" in n for n in rep["needs_brent"]))

    # --- odd cases ---
    def test_unknown_channel_is_reported_not_written(self):
        fx = self.tmp / "fx"; fx.mkdir()
        for p in Path(FIX).glob("*.json"): (fx / p.name).write_text(p.read_text())
        doc = json.loads((fx / "wbb.json").read_text())
        ev = next(e for e in doc["events"] if e["id"] == "401921429")      # Southern
        ev["competitions"][0]["broadcasts"] = [{"type": {"shortName": "TV"}, "market": {"type": "National"},
                                                "media": {"shortName": "SuperNet"}}]
        (fx / "wbb.json").write_text(json.dumps(doc))
        self.game("wbb-2026-12-13-southern")["outlet"] = {"value": None, "status": "tba"}
        code, rep, after = self.run_fetch("--mode", "write", fixtures=str(fx))
        self.assertIsNone(self.game("wbb-2026-12-13-southern", after)["outlet"]["value"])
        self.assertTrue(any("SuperNet" in n for n in rep["needs_brent"]))

    def test_regional_streams_are_ignored(self):
        e = F.parse_event(json.loads((Path(FIX) / "wbb.json").read_text())["events"][6], "wbb")   # Utah
        self.assertEqual(e["outlets"], [])
        self.assertEqual(e["regional_only"], ["BDG Sports Live"])

    def test_tbd_time_uses_eastern_date_and_no_time(self):
        ev = next(e for e in json.loads((Path(FIX) / "mbb.json").read_text())["events"] if e["id"] == "401921959")
        e = F.parse_event(ev, "mbb")
        self.assertEqual(e["date"], "2027-02-06")
        self.assertIsNone(e["time"])

    def test_one_feed_down_is_partial_all_down_is_failed(self):
        real = F.load_fixture
        def flaky(fixtures, name):
            if name == "fb2": raise RuntimeError("HTTPError: 503")
            return real(fixtures, name)
        with mock.patch.object(F, "load_fixture", flaky):
            code, rep, _ = self.run_fetch()
        self.assertEqual(rep["result"], "partial")
        self.assertFalse(rep["feeds"]["fb2"]["ok"])
        with mock.patch.object(F, "fetch_feed", side_effect=RuntimeError("URLError: blocked")):
            code, rep, _ = self.run_fetch(fixtures=None)
        self.assertEqual(rep["result"], "failed")
        self.assertEqual(code, 1)

    def test_build_rejection_rolls_back(self):
        self.game("wbb-2026-12-13-southern")["outlet"] = {"value": None, "status": "tba"}
        self.games.write_text(json.dumps(self.db, indent=1, ensure_ascii=False) + "\n")
        before = self.games.read_text()
        fake = mock.Mock(returncode=1, stdout="errors: unknown source id", stderr="")
        with mock.patch.object(F.subprocess, "run", return_value=fake), redirect_stdout(io.StringIO()):
            code = F.main(["--now", NOW, "--log", str(self.log), "--fixtures", FIX, "--mode", "write"])
        rep = json.loads(self.log.read_text().splitlines()[-1])
        self.assertEqual(self.games.read_text(), before)
        self.assertEqual(rep["result"], "failed")
        self.assertTrue(all(c.endswith("[rolled back]") for c in rep["changes"]))

    def test_gameday_run_skips_quietly_without_a_game(self):
        code, rep, _ = self.run_fetch("--trigger", "gameday", "--now", "2026-12-15T18:00:00Z")
        self.assertIsNone(rep)                                  # nothing logged on a no-game day
        self.assertEqual(code, 0)

    def test_missed_morning_run_is_logged(self):
        self.log.write_text(json.dumps({"run_at": "2026-12-05T12:15:00Z"}) + "\n")
        code, rep, _ = self.run_fetch("--trigger", "morning")
        self.assertEqual(rep["missed"], 3)
        self.assertTrue(rep["warnings"][0].startswith("MISSED"))


if __name__ == "__main__":
    unittest.main()
