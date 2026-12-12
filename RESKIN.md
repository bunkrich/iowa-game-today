# RESKIN.md: the On Air reskin plan

Written Dec 9, 2026. **Status: OK'd by Brent on Dec 9 (his answers are in section 10). All three PRs are open (Dec 10): ① [#30](https://github.com/bunkrich/iowa-game-today/pull/30), ② [#31](https://github.com/bunkrich/iowa-game-today/pull/31), ③ [#32](https://github.com/bunkrich/iowa-game-today/pull/32). Nothing merges before Sat Dec 19.**

Target design: the approved canvas, [Iowa Game Today · On Air redesign](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93) (round 2, approved Dec 9, 22 boards, all 5 comment threads answered).

## TLDR

- 🎨 **Look only.** New colors, type, card and page layouts. The data engine, the status rules, every URL and the day words stay exactly as they are.
- 🧱 **Three PRs, stacked:** ① tokens + header/footer + home + answer card (front and flip back), ② game pages, ③ schedule, desktop guide, 404, share image, small pages.
- 🧪 **Every state tested** with `build.py --now` at 430 / 1180 / 1920 and put side by side with its board.
- 🔒 **Proof of "no logic change":** titles, descriptions, JSON-LD, sitemap, calendar files, the URL list and the run-log line are compared before and after, and must match byte for byte.
- 🚫 **Nothing merges before Sat Dec 19**, and only when Brent says "merge".
- ✅ **Brent answered the questions on Dec 9.** His decisions are in section 10.

## 1. What must NOT change

| Stays as is | Where it lives |
|---|---|
| Every URL and slug, the sitemap, canonicals, robots.txt | `game_path()`, `link()`, `build_extras()` |
| `data/games.json`, `services.json`, `local_tv.json`, run log, fetch log | `data/` (not opened for editing) |
| Status rules: Confirmed / Listed / TBA / Sources disagree, the 14-day window, the 2-day stale rule | `evidence()`, `derive()`, `apply_rules()`, `checks()` |
| Main way to watch, "Also on", TV vs. app only, the 45-day freshness rule | `main_outlet()`, `also_on()`, `outlet_kind()`, `_fresh()` |
| Day words from the visitor's clock, never the build | `dw()`, `day_label()`, `day_range()`, `status_attrs()`, the `data-dw` code in app.js |
| Which card the home page shows (on now, then next up) | `heroTick()` in app.js, `build_home()` game picking |
| Titles, meta descriptions, JSON-LD (fixed dates, never "Today") | `page()`, `build_game()`, `crumbs()` |
| Calendar files with stable event IDs | `write_ics()` |
| No cookies, no banner, no ads. Same cookie-free analytics, same click event names | `page()`, `data-track` |
| Correction form name and fields (Discord forwarding depends on them) | `build_report()` |
| Local station lookup: `/api/where`, ZIP saved only in the browser | `where.js`, app.js |
| Works without JavaScript; reduced motion turns motion off | all templates |
| Times like `8 PM ET · 7 PM Iowa`, never "p.m." | `clock()` |
| "Independent fan guide" and the not-affiliated line. No Iowa marks | footer |
| Schedule fetcher, nightly workflow, tests | `tools/`, `.github/`, `tests/` |

**What I will edit:** `src/styles.css`, `src/app.js`, and only the HTML-writing functions in `build.py` (`page`, `updated_pill`, `badge`, `row`, `watch_card`, `card_back`, `hero_card`, `today_strip`, `result_lead`, the page layout in `build_home` / `build_sport` / `build_game`, `channel_card`, `fact_meta`, `build_about` / `build_report` / `build_me` / `build_404`, and the file-copy list in `build_extras`). Plus new font files and a new `og.png` in `src/`.

## 2. The design system (from the boards)

- **Color:** black `#07070A`, ink `#F5F2EA`, dim `#A9A598`, gold `#FFCD00`, on-air red `#FF5544`, changed blue `#7FCBFF`, checked green `#7DDB9A`. Hairlines are white at 9%.
- **Type:** Anton for the channel, time and scores. Inter Tight for names and body. JetBrains Mono for small caps labels and the countdown. All three **self-hosted** like Anton is today (no Google Fonts request, all open-licensed OFL). Inter Tight and JetBrains Mono add roughly 60 to 85 KB, downloaded once and cached.
- **Shape:** card radius 22, panels 20, chips 12. Gold contour lines behind the first screen.
- **Floors:** 12 px smallest text, 44 px smallest tap target.
- **Signal meter** (replaces the badge pills, same four statuses, nothing new):

| `build.py` status | Bars | Words |
|---|---|---|
| `confirmed` | 4 of 4 gold | Confirmed |
| `listed` | 2 of 4 gold | Listed |
| `tba` | 0 of 4 | TBA |
| `conflict` | 4 of 4 red | Sources disagree |
| + stale flag (`_stale`) | same bars, gray chip | Needs a fresh check |
| + `changed_from` (2 days) | same bars, blue chip | Changed from FS1 |

The words always show next to the bars, so color is never the only signal.

## 3. Which board maps to which page

Phone boards are drawn at 390 wide; I test at 430. Layout switches: phone under 700, iPad 700 to 1199, desktop 1200 and up.

| # | Canvas board | Real page | PR | Test moment (`--now`, UTC) |
|---|---|---|---|---|
| 1 | [Game day · one card](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-Main) | `/` on a game day | ① | `2026-12-09T22:45:00Z` (women's Cy-Hawk, T–02:15) |
| 2 | [No game today · next up](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-Tomorrow) | `/` with no game today | ① | `2026-12-08T23:00:00Z` |
| 3 | [On now](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-OnAir) | `/` while a game is on | ① | `2026-12-10T01:40:00Z` (women's Cy-Hawk) |
| 4 | [Two games today](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-DoubleDay) | `/` on a 2-game day | ① | `2026-12-13T16:30:00Z` |
| 5 | [Just ended](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-Final) | `/` after today's last game has a score | ① | `2026-12-08T03:30:00Z` (L 71–91) |
| 6 | [Card back](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-CardBack) | flip side of the card, home and game pages | ① | any game day |
| 7 | [Network not picked yet](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-NotFinal) | card for "FOX or FS1" | ① | `2027-01-16T18:00:00Z` |
| 8 | [Time TBA](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-TimeTBA) | card with no start time | ① | `2027-02-06T15:00:00Z` |
| 9 | [Sources disagree](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-Conflict) | card for a conflict | ① | sample data (none live today) |
| 10 | [Channel changed](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-Changed) | card with `changed_from` | ① | sample data (none live today) |
| 11 | [Needs a fresh check](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-Stale) | card with the stale flag | ① | `2026-12-12T18:00:00Z` |
| 12 | [App only · Peacock](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-AppOnly) | card when the main way is an app | ① | `2026-12-21T18:00:00Z` |
| 13 | [Channel TBA](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-ChannelTBA) | card with no channel | ① | sample data (every real TBA game is already played) |
| 14 | [Wrestling · two-day event](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-Wrestling) | card for an event with an end date | ① | `2027-01-03T18:00:00Z`, plus the dual `2026-12-11T20:00:00Z` |
| 15 | [Busy day · 3 games](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-BusyDay) | `/` on a 3+ game day, with the rows under the fold | ① | sample data (real busiest day is 2 games) |
| 16 | [iPad home](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-iPad) | `/` at 700 to 1199 | ① | `2026-12-10T21:45:00Z` (men's Cy-Hawk, as drawn) |
| 17 | [Desktop home](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-Desktop) | `/` at 1200 and up. First screen in ①, week guide + last game + signal key in ③ | ① ③ | `2026-12-10T21:45:00Z` |
| 18 | [Game page · CFP](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-GamePage) | `/football/2026-postseason/` and every upcoming game page | ② | today, and `2026-12-19T15:30:00Z` |
| 19 | [Game page · women's Cy-Hawk](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-WomensGame) | `/womens-basketball/2026-12-09-iowa-state/` (cable channel game) | ② | `2026-12-09T14:00:00Z` |
| 20 | [Sport page · Men's basketball](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-Schedule) | `/mens-basketball/`, `/womens-basketball/`, `/football/`, `/wrestling/` | ③ | today |
| 21 | [404 · Lost signal](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-LostSignal) | `/404.html` | ③ | today |
| 22 | [Share image](https://claude.ai/artifact/5RnXV6vmPd6tbcKeZdEu93#artboard-ShareCard) | `/og.png` (one image for the whole site) | ③ | n/a |

**Pages with no board** (built from the same pieces, in PR ③ unless noted):
- **Finished game page** (PR ②): the "Just ended" card, then the signal log and score source. No "ways to watch".
- **Game page and schedule on iPad / desktop:** the phone layout in a centered column, with the desktop header.
- **About, Report a correction, Is this me?:** same tokens. About's badge list becomes the signal key from the desktop board.

"Sample data" means a scratch copy of the repo outside the working folder with one game edited. The real `games.json` is never touched.

## 4. The answer card: every state

One card on the first screen, always. Top row: sport + tag chip on the left, countdown on the right. Then the matchup, then date and venue. Then the answer. Then start time and the signal meter. The whole card is one tap target (flip with JS; link to the game page without).

| State | What triggers it (already in the code) | What the card shows |
|---|---|---|
| Upcoming, TV channel | main way is a TV channel | ON TV + channel huge in gold. STREAM + the network's app + "or YouTube TV, Hulu…". Time. Meter. |
| Countdown | a start time in the future (browser clock) | `T–02:14:09` under 24 hours, `T–1D 02H` beyond. Blank when the time is TBA or JS is off. |
| On now | browser clock inside the game window | Red pulsing border, red ON AIR light where the countdown was, label becomes ON NOW, channel glows. "Tipped off 8 PM ET". Strip: "No live scores here…" |
| Over, no score yet | game window ended, no result entered | The next game's card, with a quiet strip: "Today's game is over. Score coming soon." |
| Final | today's last game has a result | FINAL top right. `L 71–91` on one line. "Aired on FS1". Strip: "Next up: …" |
| App only | main way is streaming only | One wide cell: STREAM ON + the app huge. "App only, no TV channel." plus "Also on NBCSN" when there is one. |
| Network not picked | value has " or " (FOX or FS1) | `FOX or FS1` side by side. "One of these two." Meter: Listed. |
| Channel TBA | no channel value | Gray `TBA`. "We never guess a channel." Meter: TBA (0 bars). |
| Time TBA | no start time | Channel as normal. Time reads `TBA`, "We never guess a time". No countdown. |
| Sources disagree | `conflict` + a sourced alternative | NOT SETTLED YET in red. Two boxes, one per listing, each with its source and check date. Red meter. No flip. |
| Changed | `changed_from`, for 2 days | Blue border. "Was ~~FS1~~" under the channel. Blue chip "Changed from FS1" beside the meter. |
| Needs a fresh check | stale flag (today or tomorrow, check over 2 days old) | Gray chip beside the meter. Header pill dot goes gray. Strip: "Our last good check was Dec 17…" |
| Multi-day event | `end_date` set | Tag chip, "2 DAYS" where the countdown goes, date range, "All day". |
| Two or more games today | more than one game left today | Still one card (on now, else next up). The hint under it says "2 games today". The other games are rows right under the fold. |
| Card back | flip (JS only; not on TBA, conflict or past games, same as today) | **Rewritten Dec 10 after Brent's feedback** (commit `1ce9d27`; he asked for the rewrite, the DirecTV chip rename (now "DirecTV app"), the search hint and frosted cards; dropping the matchup line and the frost strength are Claude's choices, waiting on him), so it no longer matches the board's back: ON TV (channel in gold with DirecTV/DISH numbers, or the local station and "free with an antenna"; "Also on" for a second TV way), STREAM IT (the network's app as one big row, then live-TV chips with a "search “FS1”" hint), LISTEN FREE. App-only: STREAM ONLY, "No TV channel". No matchup line. "Flip back" and "All the details" (› on home, ↓ on a game page). Card and back are lightly frosted glass. |

Kept from the live card: 3D flip, mouse tilt with gold shine, touch press-tilt, the slow gold edge light, the deal-in on load. Reduced motion turns all of it off, plus the new pulse, glow and blinking colons.

## 5. Page by page

**Header (all pages).** Gold play-button mark + "Iowa Game Today". Checked pill on the right, always one line. On iPad and desktop the sport links (Men's, Women's, Football, Wrestling, About) sit in the header.

**Home `/`.** First screen is header, one centered card, and a small hint (This week ↓ / Coming up ↓ / 2 games today ↓ / Up next ↓). Under the fold on phone: sport pills, today's other games (busy days), this week's rows, last game, footer. On desktop under the fold: the week guide grid (sports down, 7 days across), last game, signal key.

**Game page.** Breadcrumb + share icon. The card. Then "Every way to watch": **TV** panel (local station + ZIP box for FOX/CBS/NBC/ABC, DirecTV / DISH / cable rows), **Stream** panel (the network's app as the big row, live-TV app chips), **Radio** panel. The game note row. **Signal log** (each source as a link with its check date, the meter, and the plain reason for the status). "Add to calendar" + "Report a fix". Back link. Footer.

**Sport page.** Sport pills (current one gold). Small "2026–27 · WHERE TO WATCH" line, sport name in Anton, record on the right. "Badge key" button. Coming up, grouped by month. Long lists fold behind "Show all 23 upcoming games" (JS only; without JS all rows show). Results rows with `W 67–66` in gold, losses in gray.

**404.** Gold color bars with scan lines, "Lost the signal", the next game as a row, "Back to today".

**Share image.** New `og.png`, 1200×630, drawn from the board and saved as a file. No new build step.

## 6. Small behavior changes the canvas brings

All of these are presentation, and all were decided Dec 9 or drawn on the approved boards. Listed here so nothing is a surprise.

1. **Checked pill** shows the check date of that page's own game (today it shows the newest check on the whole site). On home it follows the card on screen. When that game has no check date, the pill is hidden (Brent, Dec 9). It never borrows another game's date.
2. **"No Iowa game today."** goes away. A no-game day shows the next game's card with its countdown.
3. **Today's other games** move from the first screen to just under the fold.
4. **Gold Watch button** is cut everywhere. A verified direct watch link (2 games have one) becomes the big row in the game page's Stream panel, under the same rule as today (only when Confirmed).
5. **Countdown** lives in the card and ticks every second.
6. **Game page details** become "Every way to watch" + the signal log. Start time and venue live in the card; the start time's sources stay in the signal log.
7. **Sport page H1** shows "Men's basketball" big. The full "Iowa men's basketball TV schedule 2026–27" stays in the H1 for Google and screen readers, the same trick the game page uses now.
8. **Long cache** for the versioned CSS, JS and font files (one `netlify.toml` header rule; decided Dec 9, its own commit so it's easy to drop).

## 7. Drawn on the canvas, not in our data

The boards have a few lines that were written by hand. The build shows what the data really has:

| On the board | What the site will show |
|---|---|
| Signal log sentences ("Iowa's football schedule lists ABC and ESPN") | The source's own label as a link, with the check date |
| "Win and Iowa plays Notre Dame…" with a gold W | The game's `note` from `games.json`, as written |
| Breadcrumb "Football › Postseason" | "Football › CFP First Round" (the tag), or the date when there's no tag |
| "It locks in when the Big Ten announces it" | "It locks in once it's announced" (we don't know who announces) |
| "score from Iowa's box score" inside the card | "Aired on FS1" in the card; the score source link stays on the game page |
| Short names in the desktop guide ("WIU", "Iowa St.") | Full opponent names, clipped to fit |
| "vs Alabama · Des Moines" in schedule rows | Opponent + tag. No city (it isn't its own field) |
| Wrestling "day 1 of 2" | "Through tomorrow", the day-word text the site already has |
| Gold "Tournament" chip on the Soldier Salute | The chip shows a game's `tag` only. Soldier Salute has none, so no chip |
| "Session times come from the meet…" | "App only, no TV channel." |

## 8. The three PRs

Stacked, so each preview shows everything up to that point. Merge in order: #30, then #31, then #32.

All three PRs point at `main`, because Netlify only builds a preview for a PR into `main`. So until the earlier ones merge, #31's diff also shows ①, and #32's shows ① and ②. Each PR's own work is its last commits (listed at the top of its description).

| PR | What's in it | The site after it |
|---|---|---|
| ① Home + answer card | Tokens, fonts, contour art, header, pill, footer, signal meter, the card (all states + flip back), home first screen at all 3 widths, home rows under the fold | Home is done. Game and sport pages have the new header, card and colors, with their old sections restyled so nothing looks broken. |
| ② Game pages | Every way to watch (TV, Stream, Radio), signal log, actions, finished-game page | Home + game pages done. |
| ③ The rest | Sport pages, desktop week guide + signal key, 404, share image, About / Report / Is this me?, long-cache rule, dead CSS removed, CLAUDE.md and README updated | Everything done. |

## 9. Testing (each PR)

1. **Every state** in the two tables above, built with `build.py --now` and screenshotted at **430, 1180 and 1920**. The browser clock is set to the same moment, since on-air and countdown come from the visitor's clock.
2. **Side by side:** each screenshot next to its canvas board. Sheets go in chat, not in the repo.
3. **Day-word check:** build at one moment and view at another (built on a no-game day, opened on game day).
4. **No-logic-change proof:** build `main` and the PR at the same `--now` values, then compare the list of pages, every `<title>`, description, canonical and JSON-LD block, `sitemap.xml`, every `.ics` file and the run-log line. All must match byte for byte.
5. **No JavaScript** and **reduced motion** passes on home, a game page and a sport page.
6. **Checks:** 18 unit tests pass, no sideways scroll at 430, tap targets 44 px, Lighthouse before and after.
7. **Netlify preview** green on the PR. Test builds run in a scratch copy, so no test lines land in `run-log.jsonl`.

No merge before Sat Dec 19. I merge nothing until Brent says "merge". The Dec 17/18 CFP recheck is a data PR and doesn't touch these files, so the two won't collide.

## 10. Brent's decisions (Dec 9)

Brent answered on the questions page on Dec 9. These are his decisions:

1. **Day word in the card: yes.** The card's date line turns into Today / Tonight / Tomorrow on the day, from the visitor's clock ("Tonight · Carver-Hawkeye Arena", "Tomorrow · Wed, Dec 9 · …", plain date otherwise).
2. **Checked pill when a game has no check date: hide the pill on those pages.** (My pick was to show "Independent fan guide" there. Brent chose to hide it.) The pill never borrows another game's date.
3. **Signal bars on schedule rows: yes.** Small bars, no words, beside each upcoming channel.
4. **Two more branches: yes.** PR ① from `claude/epic-knuth-5utd42`; `claude/reskin-2-game-pages` and `claude/reskin-3-schedule-desktop` for ② and ③.
5. **Rankings in the CFP note:** leave it for now and fix that one line in the Dec 17/18 CFP recheck.
6. **OK to start: go.** PR ① is under way.

Not part of the reskin: the men's Cy-Hawk recheck was done on Dec 9 in its own data PR (#29).
