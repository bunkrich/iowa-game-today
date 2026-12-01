# Iowa Game Today

Where to watch every Iowa Hawkeyes game: TV channel, stream and start time, checked and sourced.
Live at https://iowagametoday.com (soft launch Dec 2026).

**How it works:** a code-only static site. `data/games.json` holds every game, with a status and
sources for each fact (time, outlet). `python3 build.py` writes the site to `dist/` and appends an
honest line to `data/run-log.jsonl` (ok / partial / failed, what changed, what needs a human).

- Confirmed = the broadcaster or Iowa's game-day notes list this exact game
- Listed = on a season schedule only
- TBA = not announced, shown plainly
- Sources disagree = both shown, no big Watch button

Independent fan guide. Not affiliated with the University of Iowa, the Big Ten or any network.
Built by Brent (@bunkrich).
