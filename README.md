# Iowa Game Today

Where to watch every Iowa Hawkeyes game: TV channel, stream and start time, checked and sourced.
Live at https://iowagametoday.com (soft launch Dec 2026).

**How it works:** a code-only static site. `data/games.json` holds every game, with a status and
sources for each fact (time, outlet). `python3 build.py` writes the site to `dist/` and appends an
honest line to `data/run-log.jsonl` (ok / partial / failed, what changed, what needs a human).

- Confirmed = Iowa's game notes or the network airing it list this exact game (or two independent listings agree), checked within 14 days of the game. The build works this out from each fact's sources and check date
- Listed = on a season schedule or TV release, not confirmed yet
- TBA = not announced, shown plainly
- Sources disagree = both shown, no big Watch button
- Past games say "scheduled on" (where it was listed before the game), with a source for the final score

**Data today:** hand-entered from public listings (facts and links only, no copied text): the 2026 football
season with results, the full 2026–27 men's and women's basketball schedules with channels and results so far,
and the 2026–27 wrestling season (TV duals, B1G+ streams, Big Ten and NCAA Championships).
Channel changes and anything ESPN doesn't list are still added by hand.

**ESPN fetcher (built Dec 2026, off until switched on):** `tools/espn_fetch.py` reads ESPN's public team
schedule for football and both basketball teams, lines each game up with `games.json` (sport + Iowa date +
opponent), and fills a fact only when ours is empty: a TBA channel or time, or a missing final score. It never
overwrites a value we already have (ESPN's schedule is an aggregator, the weakest source, so it can never make
anything Confirmed), never bumps a `checked` date just because ESPN agrees, and sends disagreements, date
mismatches, unknown channel names and games missing on either side to `needs_brent`. Every logged run appends an
honest line to `data/fetch-log.jsonl`: ok / partial / failed, missed days, per-feed counts, filled / would fill,
agreed / disagree, errors. In write mode it runs `build.py` afterwards and puts `games.json` back if the build fails.
`.github/workflows/espn-fetch.yml` runs it each morning plus game-day checks, but only when the repo variable
`ESPN_FETCH` is `dry-run` or `write`. Tests use real ESPN data captured by hand: `python3 -m unittest discover -s tests`.

**Nightly rebuild:** `.github/workflows/nightly.yml` runs `build.py` every night just after midnight Iowa time,
commits the new line in `data/run-log.jsonl` to `main`, and that push makes Netlify rebuild the site, so the
"Today" board always shows the right day. The run log in the repo is the honest record of every nightly run.
Use "Run workflow" on the Actions tab for a rebuild on demand.

Independent fan guide. Not affiliated with the University of Iowa, the Big Ten or any network.
Built by Brent (@bunkrich).
