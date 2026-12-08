"""Tests for tools/fetch_schedules.py.

Fixtures hold real Iowa schedule facts from early Dec 2026, arranged in the documented
CollegeFootballData / CollegeBasketballData response formats.

  python3 -m unittest discover -s tests -v
"""
import copy, io, json, os, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import fetch_schedules as F  # noqa: E402

FIX = str(ROOT / "tests" / "fixtures")
NOW = "2026-12-08T15:00:00Z"
REAL = json.loads((ROOT / "data" / "games.json").read_text())


class FetchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.games = self.tmp / "games.json"
        self.log = self.tmp / "fetch-log.jsonl"
        self.db = copy.deepcopy(REAL)
        # The fixtures are from before the Indiana score was hand-entered (Dec 8): take it out so the
        # score-filling tests keep testing a missing score. test_entered_score_agrees covers the real one.
        self.game("mbb-2026-12-07-indiana").pop("result", None)
        self.p = mock.patch.object(F, "GAMES_PATH", self.games)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def game(self, gid, db=None):
        return next(g for g in (db or self.db)["games"] if g["id"] == gid)

    def fixtures_copy(self):
        fx = self.tmp / "fx"; fx.mkdir(exist_ok=True)
        for p in Path(FIX).glob("*.json"): (fx / p.name).write_text(p.read_text())
        return fx

    def run_fetch(self, *extra, fixtures=FIX):
        self.games.write_text(json.dumps(self.db, indent=1, ensure_ascii=False) + "\n")
        args = ["--now", NOW, "--log", str(self.log), "--no-build", *extra]
        if fixtures: args += ["--fixtures", str(fixtures)]
        with redirect_stdout(io.StringIO()):
            code = F.main(args)
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return code, (json.loads(lines[-1]) if lines else None), json.loads(self.games.read_text())

    # --- the honest dry run on today's real schedule facts ---
    def test_dry_run_changes_nothing_and_logs_one_line(self):
        code, rep, after = self.run_fetch()
        self.assertEqual(code, 0)
        self.assertEqual(after, self.db)                         # games.json untouched
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        self.assertEqual(rep["mode"], "dry-run")
        self.assertEqual(rep["feeds"]["fb"]["games"], 13)
        self.assertEqual(rep["feeds"]["mbb"]["games"], 32)
        self.assertEqual(rep["matched"], 45)                     # UCLA's TBD placeholder date lines up too
        self.assertEqual(rep["would_fill"]["result"], 1)         # Indiana final, Dec 7
        self.assertIn("mbb-2026-12-07-indiana result", rep["changes"][0])
        self.assertEqual(rep["disagree"], {"outlet": 0, "time": 0, "result": 0})
        self.assertIn("wbb", rep["not_automated"])
        self.assertEqual(rep["result"], "ok")

    def test_entered_score_agrees(self):
        self.db = copy.deepcopy(REAL)                             # with the hand-entered 71–91
        code, rep, after = self.run_fetch()
        self.assertEqual(rep["would_fill"]["result"], 0)
        self.assertEqual(rep["disagree"], {"outlet": 0, "time": 0, "result": 0})

    # --- filling only what's empty ---
    def test_write_fills_tba_channel_time_and_missing_score(self):
        g = self.game("mbb-2026-12-13-western-illinois")
        g["outlet"] = {"value": None, "status": "tba"}
        g["time"] = {"value": None, "status": "tba"}
        code, rep, after = self.run_fetch("--mode", "write")
        w = self.game("mbb-2026-12-13-western-illinois", after)
        self.assertEqual(w["outlet"]["value"], "BTN")
        self.assertEqual(w["outlet"]["sources"], ["cbbd"])
        self.assertEqual(w["outlet"]["checked"], "2026-12-08")
        self.assertEqual(w["time"]["value"], "17:00")            # 23:00Z = 5 PM in Iowa
        ind = self.game("mbb-2026-12-07-indiana", after)["result"]
        self.assertEqual((ind["iowa"], ind["opp"]), (71, 91))
        self.assertEqual(after["sources"]["cbbd"]["kind"], "aggregator")
        self.assertEqual(after["sources"]["cfbd"]["kind"], "aggregator")
        self.assertEqual(rep["filled"], {"outlet": 1, "time": 1, "result": 1})

    def test_football_postseason_channel_combines_outlets(self):
        self.game("fb-2026-postseason")["outlet"] = {"value": None, "status": "tba"}
        code, rep, after = self.run_fetch("--mode", "write")
        self.assertEqual(self.game("fb-2026-postseason", after)["outlet"]["value"], "ABC and ESPN")

    def test_never_overwrites_and_flags_disagreement(self):
        self.game("mbb-2026-12-10-iowa-state")["outlet"]["value"] = "BTN"   # source says FS1
        self.game("mbb-2026-12-13-western-illinois")["time"]["value"] = "18:30"   # source says 17:00
        code, rep, after = self.run_fetch("--mode", "write")
        self.assertEqual(self.game("mbb-2026-12-10-iowa-state", after)["outlet"]["value"], "BTN")
        self.assertEqual(self.game("mbb-2026-12-13-western-illinois", after)["time"]["value"], "18:30")
        self.assertEqual(rep["disagree"]["outlet"], 1)
        self.assertEqual(rep["disagree"]["time"], 1)
        self.assertTrue(any(n.startswith("DISAGREE mbb-2026-12-10-iowa-state outlet") for n in rep["needs_brent"]))
        self.assertEqual(rep["result"], "partial")

    def test_agreement_never_touches_checked_or_sources(self):
        code, rep, after = self.run_fetch("--mode", "write")
        for gid in ("mbb-2026-12-10-iowa-state", "mbb-2026-12-13-western-illinois", "fb-2026-postseason"):
            self.assertEqual(self.game(gid, after)["outlet"], self.game(gid)["outlet"])
            self.assertEqual(self.game(gid, after)["time"], self.game(gid)["time"])

    def test_score_disagreement_kept(self):
        self.game("fb-2026-09-05-northern-illinois")["result"]["iowa"] = 41
        code, rep, after = self.run_fetch("--mode", "write")
        self.assertEqual(self.game("fb-2026-09-05-northern-illinois", after)["result"]["iowa"], 41)
        self.assertTrue(any("score" in n for n in rep["needs_brent"]))

    # --- odd cases ---
    def test_unknown_channel_is_reported_not_written(self):
        fx = self.fixtures_copy()
        doc = json.loads((fx / "cbbd_media.json").read_text())
        row = next(r for r in doc["rows"] if r["gameId"] == 401920729)          # Western Illinois
        row["broadcasts"] = [{"broadcastName": "SuperNet", "broadcastType": "TV"}]
        (fx / "cbbd_media.json").write_text(json.dumps(doc))
        self.game("mbb-2026-12-13-western-illinois")["outlet"] = {"value": None, "status": "tba"}
        code, rep, after = self.run_fetch("--mode", "write", fixtures=fx)
        self.assertIsNone(self.game("mbb-2026-12-13-western-illinois", after)["outlet"]["value"])
        self.assertTrue(any("SuperNet" in n for n in rep["needs_brent"]))

    def test_radio_is_ignored(self):
        rows = json.loads((Path(FIX) / "cfbd_media.json").read_text())["rows"]
        neb = [r for r in rows if r["id"] == 401858536]
        known, unknown = F.network_names([m for r in neb for m in F.media_of(r)])
        self.assertEqual((known, unknown), (["CBS"], []))

    def test_snake_case_fields_work_too(self):
        row = {"id": 1, "start_date": "2027-01-02T17:00:00Z", "start_time_tbd": False, "home_team": "Iowa",
               "away_team": "Ohio State", "home_points": None, "away_points": None, "status": "scheduled"}
        e = F.normalize("mbb", row, [{"game_id": 1, "broadcasts": [{"broadcast_name": "Peacock", "broadcast_type": "Streaming"}]}])
        self.assertEqual((e["date"], e["time"], e["outlets"], e["home_away"]), ("2027-01-02", "11:00", ["Peacock"], "home"))

    def test_tbd_time_uses_eastern_date_and_no_time(self):
        row = next(r for r in json.loads((Path(FIX) / "cbbd_games.json").read_text())["rows"] if r["id"] == 401921959)
        e = F.normalize("mbb", row, [])
        self.assertEqual(e["date"], "2027-02-06")
        self.assertIsNone(e["time"])

    def test_seasons(self):
        from datetime import date
        self.assertEqual(F.season_for("mbb", date(2026, 12, 8)), 2027)
        self.assertEqual(F.season_for("mbb", date(2027, 3, 20)), 2027)
        self.assertEqual(F.season_for("fb", date(2026, 12, 8)), 2026)
        self.assertEqual(F.season_for("fb", date(2027, 1, 1)), 2026)

    def test_one_source_down_is_partial_no_key_is_failed(self):
        fx = self.fixtures_copy()
        real = F.load_fixture
        def flaky(fixtures, name):
            if name.startswith("cfbd"): raise RuntimeError("HTTPError: 503")
            return real(fixtures, name)
        with mock.patch.object(F, "load_fixture", flaky):
            code, rep, _ = self.run_fetch(fixtures=fx)
        self.assertEqual(rep["result"], "partial")
        self.assertFalse(rep["feeds"]["fb"]["ok"])
        with mock.patch.dict(os.environ, {"CFBD_API_KEY": "", "CBBD_API_KEY": ""}):
            code, rep, _ = self.run_fetch(fixtures=None)
        self.assertEqual(rep["result"], "failed")
        self.assertIn("no API key", rep["feeds"]["fb"]["error"])
        self.assertEqual(code, 1)

    def test_bad_key_is_not_retried(self):
        err = F.urllib.error.HTTPError("u", 401, "Unauthorized", {}, None)
        with mock.patch.object(F.urllib.request, "urlopen", side_effect=err) as m, \
             mock.patch.dict(os.environ, {"CFBD_API_KEY": "x"}):
            code, rep, _ = self.run_fetch(fixtures=None)
        self.assertEqual(m.call_count, 2)                         # one call per source, no retry
        self.assertEqual(rep["result"], "failed")

    def test_build_rejection_rolls_back(self):
        self.game("mbb-2026-12-13-western-illinois")["outlet"] = {"value": None, "status": "tba"}
        self.games.write_text(json.dumps(self.db, indent=1, ensure_ascii=False) + "\n")
        before = self.games.read_text()
        fake = mock.Mock(returncode=1, stdout="errors: unknown source id", stderr="")
        with mock.patch.object(F.subprocess, "run", return_value=fake), redirect_stdout(io.StringIO()):
            F.main(["--now", NOW, "--log", str(self.log), "--fixtures", FIX, "--mode", "write"])
        rep = json.loads(self.log.read_text().splitlines()[-1])
        self.assertEqual(self.games.read_text(), before)
        self.assertEqual(rep["result"], "failed")
        self.assertTrue(all(c.endswith("[rolled back]") for c in rep["changes"]))

    def test_gameday_run_skips_quietly_without_a_game(self):
        code, rep, _ = self.run_fetch("--trigger", "gameday", "--now", "2026-12-15T18:00:00Z")
        self.assertIsNone(rep)                                    # nothing logged on a no-game day
        self.assertEqual(code, 0)

    def test_gameday_run_fetches_only_the_sport_playing(self):
        code, rep, _ = self.run_fetch("--trigger", "gameday", "--now", "2026-12-10T18:00:00Z")   # MBB vs Iowa State
        self.assertEqual(list(rep["feeds"]), ["mbb"])

    def test_missed_morning_run_is_logged(self):
        self.log.write_text(json.dumps({"run_at": "2026-12-05T12:15:00Z"}) + "\n")
        code, rep, _ = self.run_fetch("--trigger", "morning")
        self.assertEqual(rep["missed"], 3)
        self.assertTrue(rep["warnings"][0].startswith("MISSED"))


if __name__ == "__main__":
    unittest.main()
