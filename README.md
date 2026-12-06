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
There is no automatic fetcher yet, so new scores and channel changes are added by hand until one is built.

**Nightly rebuild:** `.github/workflows/nightly.yml` runs `build.py` every night just after midnight Iowa time,
commits the new line in `data/run-log.jsonl` to `main`, and that push makes Netlify rebuild the site, so the
"Today" board always shows the right day. The run log in the repo is the honest record of every nightly run.
Use "Run workflow" on the Actions tab for a rebuild on demand.

Independent fan guide. Not affiliated with the University of Iowa, the Big Ten or any network.
Built by Brent (@bunkrich).
