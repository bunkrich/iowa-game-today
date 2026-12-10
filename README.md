# Iowa Game Today

Where to watch every Iowa Hawkeyes game: TV channel, stream and start time, checked and sourced.
Live at https://iowagametoday.com (soft launch Dec 2026).

**How it works:** a code-only static site. `data/games.json` holds every game, with a status and
sources for each fact (time, outlet). `python3 build.py` writes the site to `dist/` and appends an
honest line to `data/run-log.jsonl` (ok / partial / failed, what changed, what needs a human).

- Confirmed = Iowa's game notes or the network airing it list this exact game (or two independent listings agree), checked within 14 days of the game. The build works this out from each fact's sources and check date
- Listed = on a season schedule or TV release, not confirmed yet
- TBA = not announced, shown plainly
- Sources disagree = both shown, and the card does not flip
- Past games show the channel they were listed on before the game ("Aired on"), with a source for the final score

**The look:** "On Air" (Dec 2026): a near-black page, the channel big in gold, a four-bar signal meter for how
sure we are. One answer card on the first screen; on desktop a week guide sits under it. `RESKIN.md` maps every
page and card state to its design board.

**Data today:** hand-entered from public listings (facts and links only, no copied text): the 2026 football
season with results, the full 2026–27 men's and women's basketball schedules with channels and results so far,
and the 2026–27 wrestling season (TV duals, B1G+ streams, Big Ten and NCAA Championships).
Channel changes, women's basketball and wrestling are still added by hand.

**Schedule fetcher (built Dec 2026, off until switched on):** `tools/fetch_schedules.py` reads football from
[CollegeFootballData.com](https://collegefootballdata.com) and men's basketball from
[CollegeBasketballData.com](https://collegebasketballdata.com). Their terms allow scheduled, automated use with a
free key ("server-side caching and scheduled polling are encouraged"). ESPN was ruled out: the Disney terms ban
automated extraction. Women's basketball and wrestling have no source we may automate yet.
It lines each game up with `games.json` (sport + Iowa date + opponent) and fills a fact only when ours is empty: a TBA
channel or time, or a missing final score. It never overwrites a value we already have (the APIs count as
aggregators, the weakest source, so they can never make anything Confirmed), never bumps a `checked` date just because
a source agrees, and sends disagreements, date mismatches, unknown channel names and games missing on either side to
`needs_brent`. Every logged run appends an honest line to `data/fetch-log.jsonl`: ok / partial / failed, missed days,
per-source counts, filled / would fill, agreed / disagree, errors. In write mode it runs `build.py` afterwards and puts
`games.json` back if the build fails. `.github/workflows/schedule-fetch.yml` runs it each morning plus game-day checks,
once the secret `CFBD_API_KEY` is set and the repo variable `FETCH_MODE` is `dry-run` or `write`. The About page
credits the APIs once any fact comes from them. Tests: `python3 -m unittest discover -s tests`.

**Nightly rebuild:** `.github/workflows/nightly.yml` runs `build.py` every night just after midnight Iowa time,
commits the new line in `data/run-log.jsonl` to `main`, and that push makes Netlify rebuild the site, so the
"Today" board always shows the right day. The run log in the repo is the honest record of every nightly run.
Use "Run workflow" on the Actions tab for a rebuild on demand.

Independent fan guide. Not affiliated with the University of Iowa, the Big Ten or any network.
Built by Brent (@bunkrich).

## Form submissions → Discord

Every verified Netlify Forms submission triggers `netlify/functions/submission-created.js`, which posts the fields to the private **Brent HQ Alerts** Discord server, `#forms` channel. The webhook URL lives only in the Netlify environment variable `DISCORD_FORMS_WEBHOOK` (secret, never in the repo). If it is missing or Discord fails, the function logs it and returns 200, so a submission is never affected. The function only runs on production deploys.

## Run logs → Discord

Every routine run posts one card to `#run-logs` on the private **Brent HQ Alerts** Discord server (the nightly rebuild and the schedule fetch). A run that failed or lists something under "needs Brent" also posts to `#alerts`. Healthchecks.io stays the alarm for a run that never happens and posts to `#health` itself. The cards come from `.github/scripts/discord_notify.py` (the same file in every project repo, so every message looks the same). The webhook URLs live only in the GitHub Actions secrets `DISCORD_RUNLOGS_WEBHOOK` and `DISCORD_ALERTS_WEBHOOK`; a missing secret skips that channel and never fails a workflow.
