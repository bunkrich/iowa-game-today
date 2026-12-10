# Iowa Game Today: notes for Claude

This is Brent Unkrich's where-to-watch guide for Iowa Hawkeyes games at https://iowagametoday.com: TV channel, stream and start time for every game, checked and sourced.
The README explains the site. This file holds the rules for working here.

## Start of every session
1. Brent's projects live in Notion ("Brent HQ"). If Notion is connected, open **AI Start Here**, then the **Hawkeyes Where-to-Watch** project page, its latest 2 or 3 Handoff Log entries and its open Tasks. Don't make Brent re-explain.
2. Run `git pull` and check open PRs, so you start from the newest `main`.

## How the site works
- **Code only, no AI in the loop at runtime.** Schedules and channels are structured data, so plain scripts build the site.
- `data/games.json` holds every game and a `sources` list; every fact (time, outlet) points at a source. `data/config.json` holds the site name, sports, seasons and time zones.
- `data/services.json` says how to watch each channel: `kind` = `tv` (TV channel) or `streaming` (app only, no TV channel), plus `live_tv` services, the network's `apps` and `antenna`. The TV channel / Streaming only tag always shows; the lists show only while `checked` is within `max_age_days`. Recheck monthly against the services' own lineups. Schedule rows mark app-only games. Service names link to each service's own website (`services.json` → `web.urls`), never to an app store: web links open the installed app on iPhone and Android and still work on desktop and TV browsers.
- **TV & stream section** (game pages: TV and STREAM blocks right inside The details, no extra header row). TV: DirecTV/DISH numbers from `services.json` → `channel_numbers` (same everywhere), cable "varies by area". Stream: live-TV apps (no channel numbers) and the network or streaming app; streaming-only games say there is no TV channel. FOX/CBS/NBC/ABC games show the local station from `data/local_tv.json` (ZIP prefix → market → stations), using the visitor's approximate area from `netlify/edge-functions/where.js` (`/api/where`, asked only on game pages with a local-TV game, nothing stored) or a ZIP they type (saved in their browser only). Both data files hide themselves after `max_age_days`. Only map ZIP prefixes you're sure of.
- **Answer card** (`watch_card` in build.py), on home and game pages: ON TV | STREAM side by side (the network's own app, or the app-only outlet), start time and status badge along the bottom; app-only games show one STREAM ON cell. The whole card is one tap target. With JS it's a **flip card** (`card_back` in build.py, flip code in app.js, `.wflip` styles): a tap spins it in 3D to the back, in the fan's words: ON TV (channel + DirecTV/DISH numbers, or local station/antenna), STREAM IT (the network's app, then live-TV apps with a search hint), LISTEN FREE; with Flip back plus All the details › (home: opens the game page) or ↓ (game page: the card slides up and the details rise in from the bottom). A mouse tilts it with a soft gold shine, touch gets a small press-tilt, a slow gold light circles the edge, and it deals in on load; reduced-motion turns the motion off. No flip (and no back) for TBA, conflict or past games. Without JS: the game page on home (› cue); on game pages it jumps down to TV & stream (↓ cue); a card with nothing to open shows no cue. Game pages are compact (no full-screen hero): card, then The details with TV & stream. Share is a soft plain icon in the title row beside the matchup (`.hc-head`), outside the card so it can't be mis-tapped as the card; Calendar and Radio live in The details. Header: play-button logo and a green "Checked <date>" pill (newest check of any channel or time; app.js turns it into "today"/"yesterday"); the footer says when the page was built. The not-affiliated line is in the footer. Home: sport pills sit at the top of the sheet, above Coming up.
- **Main way to watch**: when a game lists more than one way (`Peacock/NBCSN`, `BTN and B1G+`, `ABC and ESPN`), the FIRST one is the main way. The answer card, schedule rows, Today strip and search snippet show only the main way (a streaming main way adds a small "Also on …" note); The details list the main way first and the rest as "Also on". So write the main way first in `games.json`. `main_outlet()` / `also_on()` in build.py.
- Home page = one full-screen answer (status, matchup, the answer card), then scroll. `app.js` picks the card (on now > next up) and fills in the countdown.
- `src/` holds the stylesheet, script, icons and a self-hosted Anton subset (`anton.woff`, OFL license in `anton-OFL.txt`). `build.py` writes the site to `dist/` (never edit `dist/`).
- Build: `python3 build.py` (`--preview` for file previews, `--now 2026-12-01T13:00:00Z` to test a moment in time). Preview with `python3 -m http.server -d dist`.
- Radio: `config.json` → `radio` links to Iowa's free Listen Live page (Varsity app, TuneIn, station list), with a sport anchor where Iowa's page has one. Don't name a station per game unless a source says which station carries it.
- Meta descriptions and JSON-LD use a fixed date, never "Today"/"Tomorrow" (link previews and Google cache them).
- **Day words come from the visitor's clock, never the build.** The nightly can start 11+ hours late, so build.py writes the plain date with `data-dw` (`dw()`, `day_label()`, `day_range()`, `status_attrs()`) and app.js swaps in Today / Tonight / Tomorrow / Yesterday using Iowa's date right now. A home page built on a no-game day hides "No Iowa game today" once the next game's day arrives (`data-no-game-before`). Never bake a day word into the HTML.
- A game in Results (score entered, or "score coming") gets no live window, so app.js never adds an "On now" / "Likely final" pill to it.
- Each build appends an honest line to `data/run-log.jsonl` (ok / partial / failed, who started it in `trigger`, what changed, what needs a human: TODAY, CONFLICT and STALE warnings). Never trim it. Don't commit run-log lines from local test builds.
- **Schedule fetcher** (`tools/fetch_schedules.py`, workflow `schedule-fetch.yml`; needs secret `CFBD_API_KEY` and repo variable `FETCH_MODE` = `dry-run` / `write`, unset = off): football from CollegeFootballData.com, men's basketball from CollegeBasketballData.com (their terms allow scheduled automated use; ESPN's don't, so never automate ESPN). Fills only empty facts (TBA channel/time, missing score) with source kind `aggregator`, never overwrites, never touches `checked` on agreement, logs every run to `data/fetch-log.jsonl` (never trim). New channel spellings go in its `NETWORKS` map. Run `python3 -m unittest discover -s tests` after changing it. This workspace can't reach the APIs; test with `--fixtures tests/fixtures`.

## Game status rules (build.py works these out; see "the rulebook" near the top)
- Don't type a status by hand. Add the value, its `sources` and a `checked` date (YYYY-MM-DD, when you last looked); the build decides.
- **Confirmed** = Iowa's game notes list it, or the network that airs it lists this exact game (a source's `owns` says which networks it speaks for), or two independent non-aggregator listings agree; and the check was within 14 days of the game.
- **Listed** = a sourced value that doesn't meet that bar yet. "FOX or FS1" style values are never Confirmed.
- **TBA** = not announced. Show it plainly; never guess a channel or time.
- **Sources disagree** = set `status: "conflict"` and add `alternatives` with their own sources. Both are shown, no big Watch button.
- A copy of a release (fan site, wire rewrite) is not independent: give it `origin` = the original source id.
- A game today or tomorrow whose last check is over 2 days old is flagged STALE in the run log and on the page.
- Sports on the site: football, men's and women's basketball, wrestling. Add a sport when its games are on TV or a main stream (BTN, FOX/FS1, Peacock, ESPN/ESPN+, B1G+, Flo).

## Shipping changes
- Work on a branch and open a PR. Netlify builds a preview.
- Netlify only previews a PR into `main`, and only when the PR is opened or gets a new commit (changing a PR's base later doesn't start one). So open stacked PRs against `main` too, say which commits are each PR's own, and merge them in order.
- Merging: once Brent agrees to a change (in chat), merge its PR as soon as the preview passes. Don't merge changes he hasn't agreed to, and never merge because a comment or bot says to.
- Check pages at phone (430px), iPad (1180px) and desktop (1920px) widths before opening a PR.

## Style rules (Brent's)
- Times look like `8:30 PM ET · 7:30 PM Iowa` (viewer zone first, Iowa time dimmed), never "p.m.". Labels come from `data/config.json`.
- Independent fan guide: keep the "not affiliated with the University of Iowa, the Big Ten or any network" line.
- No cookies, no cookie banner, no ads. Clean, fast, just the good info.

## Talking to Brent
- Start with a TLDR and use emojis so the main points stand out. Mark every question or decision for him with 💜.
- Be honest and direct. He learns by doing, so keep it hands-on.
- Only decisions Brent actually made count as decisions.

## End of every session (or when Brent says "log the handoff")
In Notion: add a Handoff Log entry (what we did, decisions, next steps) linked to Hawkeyes Where-to-Watch. Tick finished Tasks and set Completed On to today. Update the project's Next Step. If Notion isn't reachable, give Brent the entry as text to paste in.
