# Iowa Game Today: notes for Claude

This is Brent Unkrich's where-to-watch guide for Iowa Hawkeyes games at https://iowagametoday.com: TV channel, stream and start time for every game, checked and sourced.
The README explains the site. This file holds the rules for working here.

## Start of every session
1. Brent's projects live in Notion ("Brent HQ"). If Notion is connected, open **AI Start Here**, then the **Hawkeyes Where-to-Watch** project page, its latest 2 or 3 Handoff Log entries and its open Tasks. Don't make Brent re-explain.
2. Run `git pull` and check open PRs, so you start from the newest `main`.

## How the site works
- **Code only, no AI in the loop at runtime.** Schedules and channels are structured data, so plain scripts build the site.
- `data/games.json` holds every game and a `sources` list; every fact (time, outlet) points at a source. `data/config.json` holds the site name, sports, seasons and time zones.
- `data/services.json` says how to watch each channel: `kind` = `tv` (TV channel) or `streaming` (app only, no TV channel), plus `live_tv` services, the network's `apps` and `antenna`. The lists show only while `checked` is within `max_age_days`. Recheck monthly against the services' own lineups. Rows mark app-only games "App only". Service names link to each service's own website (`services.json` → `web.urls`), never to an app store: web links open the installed app on iPhone and Android and still work on desktop and TV browsers.
- **The look is "On Air"** (reskin of Dec 2026; `RESKIN.md` maps every page and card state to its canvas board). Near-black page, gold channel names in Anton, small labels in JetBrains Mono, text in Inter Tight; all three fonts are self-hosted in `src/`. The **signal meter** (`badge()` in build.py) is four small bars plus the status word: Confirmed 4 gold, Listed 2 gold, TBA none, Sources disagree 4 red. Rows and guide cells show the bars alone (the word stays for screen readers). Gray chip = Needs a fresh check, blue chip = Changed from.
- **Answer card** (`watch_card` in build.py), on home and game pages: sport + tag chip and the countdown on top (app.js fills it: `T–02:14:09`, then a red ON AIR), the matchup, the date and venue, then ON TV | STREAM side by side (the network's own app, or the app-only outlet), start time and signal meter along the bottom; app-only games show one STREAM ON cell. The whole card is one tap target. With JS it's a **flip card** (`card_back` in build.py, flip code in app.js, `.wflip` styles): a tap spins it in 3D to the back, every way to watch (antenna, network app, live-TV services, radio) with Flip back plus All the details › (home) or Channel numbers ↓ (game page). A mouse tilts it with a soft gold shine, touch gets a small press-tilt, a slow gold light circles the edge, and it deals in on load; reduced-motion turns the motion off. No flip (and no back) for TBA, conflict or past games. Without JS: the game page on home; on game pages it jumps down to Every way to watch; a card with nothing to open is plain.
- **Header** (every page): play-button logo, the sport links on iPad landscape and desktop (pills under the header on phones), and a green "Checked <date>" pill. The pill is the check date of that page's own game (a schedule page: the newest check of its games; home: the card on screen). It never borrows another game's date: no check date, no pill. app.js turns the date into "today" / "yesterday". The footer says when the page was built and holds the not-affiliated line.
- **Home** = one full-screen answer card, then scroll. `app.js` picks the card (on now > next up). Under the fold on phones and iPads: sport pills, today's other games on a busy day, This week rows (`home_row`), Last game. On desktop (1200px and up) those rows give way to the **week guide** (`week_guide`: sports down, seven days across starting yesterday, a sport with no game that week shows its next one), the last game card and the signal key. Both sets are in the HTML; styles.css shows one. The guide's dates are plain and app.js marks today's column from the visitor's clock.
- **Game pages** (`build_game`): breadcrumb + Share, the card, then **Every way to watch** (`channel_card`): a TV panel, a Stream panel and Radio. TV: DirecTV/DISH numbers from `services.json` → `channel_numbers` (same everywhere), cable "varies by area". Stream: the network's app as the big row (a checked direct link becomes it, only while Confirmed), live-TV apps as chips; streaming-only games say there is no TV channel. FOX/CBS/NBC/ABC games show the local station from `data/local_tv.json` (ZIP prefix → market → stations), using the visitor's approximate area from `netlify/edge-functions/where.js` (`/api/where`, asked only on game pages with a local-TV game, nothing stored) or a ZIP they type (saved in their browser only). Both data files hide themselves after `max_age_days`. Only map ZIP prefixes you're sure of. Then the game's note, the **signal log** (`signal_log`: every source as a link with its check date, the meter and the plain reason for the status), Add to calendar and Report a fix.
- **Sport pages** (`build_sport`, rows from `row()`): the sport's name big (the H1 still reads "Iowa men's basketball TV schedule 2026–27" for Google and screen readers), the record, a Badge key button, Coming up by month, then Results. A row is date | opponent · tag over the start time | channel with its small bars ("App only" under an app-only one). A long list opens on its first 10 rows with "Show all N upcoming games" (app.js; without JS every row shows). app.js adds "Starts in 25 min" / "On now" / "Likely final" above a row from its start time.
- **404** (`build_404`): gold color bars, "Lost the signal", the next game, Back to today. Every link is root-relative because a 404 can be served at any depth. **Share image**: `src/og.png` (1200×630) is a saved picture of the canvas's share card, not built by build.py; redraw it by hand if the wording changes.
- **Main way to watch**: when a game lists more than one way (`Peacock/NBCSN`, `BTN and B1G+`, `ABC and ESPN`), the FIRST one is the main way. The answer card, home and schedule rows, the week guide and the search snippet show only the main way (a streaming main way adds a small "Also on …" note); Every way to watch lists the main way first and the rest as "Also on". So write the main way first in `games.json`. `main_outlet()` / `also_on()` in build.py.
- `src/` holds the stylesheet, script, icons, the contour art, `og.png` and the three self-hosted fonts with their OFL licenses (`anton.woff` is a subset: letters, digits and `&'()+,-./:?·–’` only, so check a new channel name's characters). `build.py` writes the site to `dist/` (never edit `dist/`).
- Build: `python3 build.py` (`--preview` for file previews, `--now 2026-12-01T13:00:00Z` to test a moment in time). Preview with `python3 -m http.server -d dist`.
- Radio: `config.json` → `radio` links to Iowa's free Listen Live page (Varsity app, TuneIn, station list), with a sport anchor where Iowa's page has one. Don't name a station per game unless a source says which station carries it.
- Meta descriptions and JSON-LD use a fixed date, never "Today"/"Tomorrow" (link previews and Google cache them).
- **Day words come from the visitor's clock, never the build.** The nightly can start 11+ hours late, so build.py writes the plain date with `data-dw` (`dw()`, `day_label()`, `day_range()`, `card_date()`, `sched_date()`) and app.js swaps in Today / Tonight / Tomorrow / Yesterday using Iowa's date right now. The same goes for "today" in the week guide (`data-gday`) and for which home card shows (`data-final-before`). Never bake a day word into the HTML.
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
