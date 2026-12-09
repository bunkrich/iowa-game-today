# Iowa Game Today: soft rebuild audit (Phase 1)

Written Dec 8, 2026. Read-only audit: nothing in the site, the data or the rules was changed.
Audited commit: `8e9d6ba` (main, after the flip card and the Discord form alerts).

## TLDR

- 🟢 **The engine is sound and the reskin can stay in the template and CSS layer.** The rulebook, the data files, the nightly build and every URL can be left exactly as they are.
- 🔴 **One real accuracy bug, and it lands on CFP morning.** GitHub starts the "nightly" rebuild 11 to 13 hours late (4 of 4 scheduled runs so far), so the first rebuild of the day arrives around noon Iowa time. The words "Today" and "Tomorrow" are baked in at build time, so every morning the site is a day behind. I replayed Sat Dec 19 at 9:30 AM Iowa: the home page says **"No Iowa game today"** and **"Tomorrow"** 90 minutes before kickoff at Tennessee. The live site does the same for Wed Dec 9 (women's Cy-Hawk game) until a rebuild lands. Channel and time stay right; the day words are wrong. Small fix, separate from the reskin, and the sooner the better.
- 🟡 **The canvas shows several things the site has no data for** (a check time of day, rankings, a dated signal log, a season calendar feed, per-game share images) and leaves out one thing the site has (the flip card). Each needs a decision before the build.
- 🟡 **The signal meter needs one mapping decision.** In build.py, Changed and Stale are flags on top of a status, not statuses. The canvas draws them as if they replace it.
- 🟢 Speed, SEO and accessibility are strong today (Lighthouse 95 to 100, local and live). The job of the reskin is to not lose that.
- 💜 **21 questions for you at the bottom**, each with my recommendation. Then I stop and wait.

## How I checked

- Read all of `build.py` (1,021 lines), `src/styles.css` (462), `src/app.js` (375), the data files, both workflows, the edge function, the fetcher and its tests (18 pass).
- Built the site in a scratch copy (never in the repo, so the run log has no line from me) and looked at 13 page types at 430, 1180 and 1920 px.
- Ran Lighthouse 12 (mobile and desktop) on the home page, a game page and a sport page.
- Checked every built page (100 HTML files) for titles, descriptions, canonicals, headings and structured data.
- Measured tap targets, text sizes, focus rings and reduced motion in a real browser (Chromium).
- Read all 15 canvas artboards and all 5 comment threads, the rebuild brief, and the Notion project page, tasks and handoffs.
- Pulled the Actions run history from GitHub for the nightly workflow.

- Checked the live site last, after you approved network access to `iowagametoday.com`: served headers, redirects, the 404, live Lighthouse and screenshots at the three widths. Results are in "Live checks" near the end. The live CSS and JS are the same files as the audited commit.

## Scorecard

| # | Area | Score | One line |
|---|------|-------|----------|
| 1 | Architecture | 🟡 Yellow | Reskin fits the template/CSS layer. Templates share one file with the rules and have no tests. |
| 2 | Data pipeline and run log | 🔴 Red | Rules and log are honest. The nightly runs about 12 hours late, which makes "Today" wrong every morning. |
| 3 | Accuracy UX | 🟡 Yellow | Per-fact sources and honest wording are great. The header "Checked" pill can overstate. |
| 4 | Design consistency vs the canvas | 🔴 Red | Expected before a reskin: only 1 of 15 artboards has your decisions, and 7 page states have no artboard. |
| 5 | Performance | 🟢 Green | 95 to 100. One layout shift on game pages. |
| 6 | SEO | 🟢 Green | Clean titles, canonicals, sitemap and structured data. Small gaps only. |
| 7 | Accessibility | 🟡 Yellow | Lighthouse 100, but some tap targets and text are too small, and the flip card's name is off. |
| 8 | Security headers and forms | 🟡 Yellow | Good basics, confirmed live (HSTS, compression). No content security policy. |
| 9 | Dead code | 🟡 Yellow | About 5 KB of dead CSS, two unused functions, one dead script block. |

---

## 1. Architecture 🟡

**Can the reskin happen at the template/CSS layer? Yes.**

What makes it safe:

- The rulebook is its own block: `build.py:64-113` (`owns`, `evidence`, `derive`, `st`), plus `apply_rules()` at `build.py:931` and `checks()` at `build.py:952`. Nothing in the reskin needs to touch these lines. I can prove it afterwards: zero diff in that block, and `data/last_build.json` (every game's status) identical before and after.
- URLs come from one function, `game_path()` at `build.py:195`, and the sport slugs in `data/config.json`. The reskin does not touch either.
- The badge is already presentation only: `badge()` at `build.py:164` turns a status into words. The signal meter replaces what `badge()` draws, not what `derive()` decides.
- The script talks to the page through `data-*` attributes (`data-live-start`, `data-live-end`, `data-flip`, `data-status`, `data-hc`), not through class names for looks. Keep those and the behaviour survives.

What makes it Yellow:

- **Templates and rules share one file.** All markup is f-strings inside `build.py`: `page()` :257, `row()` :313, `channel_card()` :432, `watch_card()` :531, `card_back()` :599, `hero_card()` :643, `today_strip()` :659, `result_lead()` :668, `build_home()` :689, `build_sport()` :725, `build_game()` :743, `fact_meta()` :816, `build_about()` :862, `build_report()` :890, `build_me()` :902, `build_404()` :913. A reskin edits most of these.
- **No tests on the HTML.** `tests/` covers only the fetcher. A broken template would not fail anything.
- **The stylesheet is layered rounds of overrides.** `src/styles.css` declares `:root` three times (lines 1, 100, 143) and later rules undo earlier ones. Another layer on top would make it worse. The reskin should be one clean stylesheet built from tokens.
- **No way to build test states without side effects.** `build.py` has only `--preview` and `--now` (`build.py:24-26`). Every build appends to `data/run-log.jsonl` and rewrites `data/last_build.json`. The live data has no conflict, no "changed" and no TBA channel, so Phase 2 needs a fixture build that writes somewhere else.
- **One column at every width.** `styles.css:20` caps everything at 680 px. The canvas desktop board is a real wide layout with a week guide. That is new template work, not just CSS.

## 2. Data pipeline and run log 🔴

### 🔴 The nightly rebuild runs about 12 hours late

`.github/workflows/nightly.yml:12-14` asks for 06:10, 09:40 and 12:40 UTC (12:10 AM, 3:40 AM and 6:40 AM Iowa). What GitHub actually did:

| Asked for (UTC) | Started (UTC) | Late by | Iowa time it landed |
|---|---|---|---|
| Dec 7, 06:10 | Dec 7, 19:04 | 12 h 54 m | 1:04 PM |
| Dec 8, 06:10 | Dec 8, 18:07 | 11 h 57 m | 12:07 PM |
| Dec 8, 09:40 | Dec 8, 21:32 | 11 h 52 m | 3:32 PM |
| Dec 8, 12:40 | Dec 8, 23:46 | 11 h 06 m | 5:46 PM |

That is every scheduled run so far (4 of 4). All ran and all succeeded, just half a day late. It is only two days of history, so the delay may move, but GitHub does not promise schedule timing.

**Why it matters.** `day_label()` at `build.py:121-125` and `status_text()` at `build.py:517-521` write "Today", "Tonight" and "Tomorrow" into the HTML at build time. So do the home headline, the Today strip (`build.py:666`), the split between "Coming up" and "Recent results", and the stale flag. Between midnight and the first rebuild (around noon), all of those describe yesterday.

**Replayed for the CFP game.** Build as of Fri Dec 18, 3:30 PM Iowa (later than any nightly so far would have run), viewed Sat Dec 19, 9:30 AM Iowa:

- Home: "No Iowa game today." then "NEXT UP · TOMORROW · KICKS OFF IN 1H 30M".
- Football page: "Tomorrow · 11 AM CT".
- ABC and the time are correct. The countdown is correct (the script computes it live). Only the day words are wrong.

**Confirmed on the live site.** I loaded the live home page (built Dec 8, 5:46 PM Iowa) with the browser clock set to Wed Dec 9, 8:00 AM Iowa. It reads: "No Iowa game today. NEXT UP · TOMORROW · TIPS OFF IN 11H 00M · Iowa vs. Iowa State". That game is that night. The women's schedule row says "Tomorrow · 7 PM CT". Unless something redeploys the site first, that is what visitors see Wednesday morning until the late nightly lands around noon.

**Stopgap that needs no code:** run the "Nightly rebuild" workflow by hand after midnight Iowa time (Actions tab, Run workflow). Any merge to main also redeploys.

The About page says: "The site rebuilds every night, so "Today" always means today" (`build.py:872`). Right now that is not true.

**Fix (needs your OK, question 1):** bake the plain date ("Sat, Dec 19") into the HTML and let `app.js` add Today / Tonight / Tomorrow and the "no game today" line from the visitor's own clock. Without JavaScript the page shows the plain date, which is never wrong. No rule changes, no URL changes. The nightly still matters for scores and status, but the day words stop depending on it.

### The rest of the pipeline

- 🟢 **Rulebook.** Statuses come from evidence, never typed. Duplicate games and future scores fail the build (`build.py:931-950`). 91 games, 40 sources. Outlets today: 6 Confirmed, 51 Listed, 0 TBA, 0 conflict.
- 🟢 **Run log.** `data/run-log.jsonl` has 8 honest lines with what changed and what needs you. Never trimmed.
- 🟡 **The log can't tell who built.** No `trigger` field, so nightly, manual and local builds look alike. One line (Dec 7, 19:19 UTC) matches no Actions run, so it came from a build outside the workflow.
- 🟡 **STALE doesn't reach `needs_brent`.** `build.py:1005` passes only CONFLICT and TODAY warnings. A stale game tomorrow shows on the page but not in the "needs a human" list.
- 🟡 **Two rule paths have never run on real data.** No game has `changed_from` or `alternatives`, so "Changed from X" and "Sources disagree" have never rendered live. They need fixtures to test.
- 🟡 **The fetcher is off.** `data/fetch-log.jsonl` has one dry run (45 of 45 games matched). Women's basketball and wrestling are all hand entry.
- 🟡 **The CFP game goes stale on game day** unless someone rechecks it Dec 17 to 19 (last checked Dec 7). You already have a task for this, due Dec 16. A check on Dec 16 would be 3 days old by kickoff, so it would still show "Needs a fresh check" on Saturday; the recheck needs to be Dec 17 or later.
- ℹ️ `data/services.json`: CBS, NBC, TNT, ABC and ACCNX have no `checked` date, so their service lists stay hidden. For the CFP game this is fine: the page shows ABC by antenna and local station, and the ESPN lists.

## 3. Accuracy UX 🟡

🟢 What works:

- Every fact has its own sources and last-check date, behind a "Sources" toggle with the reason for its badge (`fact_meta()`, `build.py:816`).
- Honest wording: "On now" and "Likely final" (the site only knows the schedule, not the broadcast), "Scheduled on" for past games, "Listed · not yet confirmed".
- "FOX or FS1" games can never show Confirmed. TBA is shown plainly.
- Streaming lists hide themselves after 45 days without a check.

🟡 What doesn't:

- **The header pill can overstate.** `updated_pill()` at `build.py:247` shows the newest check of *any* game. A game page last checked 12 days ago can sit under a green "Checked today". On a trust site, the pill should speak for the page it is on.
- **Day words can be wrong** (section 2).
- **The style rule "never p.m." is broken on 3 pages.** Two game notes (`data/games.json` lines 370 and 995) and one source label (line 89) say "p.m." or "a.m.". They show on `/football/2026-10-03-ohio-state/`, `/mens-basketball/2026-12-21-alabama/` and `/football/2026-10-31-wisconsin/`. This is wording inside game data, so I left it alone (question 19).
- **The direct "Watch on X" button** shows only for a Confirmed channel with a direct link, which is right. Only 2 games have a link. With the button cut from the design, that link needs a new home (question 5).

## 4. Design consistency vs the canvas 🔴

Red here means "a lot of canvas work before any code", which is what Phase 1.5 is for.

### Where the canvas stands

15 artboards. **Only "Main" has all your decisions applied.** The other 14 still show the old pattern somewhere: a headline or status row above the card, a separate gold Watch button, a 4-box countdown, a week strip above the fold, or a two-size score.

| Artboard | What still breaks a decision |
|---|---|
| Main | Still has a "Last game" line on the first screen (question 6). |
| Tomorrow (no game today) | Headline, two buttons and the week strip above the fold. |
| OnAir | Headline, gold "Watch now" button, radio row. Footer says "LIVE since". |
| DoubleDay | Headline, two cards, note box. |
| Final | Score in two sizes and colours instead of one line. |
| NotFinal, TimeTBA, Conflict, Changed, Stale | Kicker and headline above the card. |
| GamePage (CFP) | 4-box countdown, rankings, future promise in the signal log. |
| Schedule | Rows show no trust level. "Subscribe in Calendar" does not exist. |
| Desktop | Status row, separate countdown, gold Watch button, "Checked today · 9:12 AM" on two ideas. |
| LostSignal (404), ShareCard | Fine in style. ShareCard needs a feature the site doesn't have. |

### Every page type to reskin

| Page type | URL | Built by | Count |
|---|---|---|---|
| Home | `/` | `build_home()` `build.py:689` | 1 |
| Sport schedule | `/mens-basketball/`, `/womens-basketball/`, `/football/`, `/wrestling/` | `build_sport()` :725 | 4 |
| Game page | `/{sport}/{date-opponent}/` | `build_game()` :743 | 91 |
| About | `/about/` | `build_about()` :862 | 1 |
| Report a fix | `/report/` | `build_report()` :890 | 1 |
| Is this me (analytics opt-out) | `/me/` | `build_me()` :902 | 1 |
| Not found | `/404.html` | `build_404()` :913 | 1 |
| Not HTML, keep as is | `/cal/*.ics` (53), `sitemap.xml`, `robots.txt`, `site.webmanifest` | `write_ics()` :847, `build_extras()` :920 | |
| Art to redraw, same paths | `og.png`, icons, favicon | `src/` | |

Game page states that each need to look right: TV game, app-only game (Peacock, B1G+, ESPN+, Flo), local-station game with the ZIP box (FOX, CBS, NBC, ABC), not final ("FOX or FS1"), channel TBA, time TBA, sources disagree, changed, stale, on now, likely final, final with score, "score coming", multi-day event (wrestling), neutral site (CFP), and a game with a direct watch link.

### Every component to reskin

| Component | Today | On Air change |
|---|---|---|
| Page shell: head, header, footer | `page()` :257 | New header and footer. Keep the not-affiliated line and every meta tag. |
| "Checked" pill | `updated_pill()` :247 | One line. What it says is question 4. |
| Answer card | `watch_card()` :531, `ch_size()` :507, `first_app()` :525 | Matchup, countdown and signal meter move inside. Channel glows when on now. |
| Card back (flip) | `card_back()` :599, flip code in `app.js`, `.wflip` styles | Not on the canvas at all (question 8). |
| Hero wrapper | `hero_card()` :643, `status_text()` :517 | Status row and outside headline go away. The `h1` moves inside the card (still one `h1` per page). |
| Double day / busy day | `today_strip()` :659 | Question 7. |
| Result lead | `result_lead()` :668 | "L 71–91" on one line. |
| Schedule row | `row()` :313 | New row with a small meter. |
| Trust badge | `badge()` :164 | Becomes the signal meter. Words stay. |
| TV & stream block | `channel_card()` :432, `_fresh()` :366, `app_link()` :376, `local_tv_json()` :424 | TV / Stream / Radio panels. Same facts, same links. |
| Sources toggle | `fact_meta()` :816, `source_links()` :236 | Becomes the signal log. |
| Times | `time_html()` :136, `clock()` :115, `day_range()` :127 | Mono type. Format unchanged. |
| Sport pills, back links, breadcrumbs | `page()`, `crumbs()` :840 | Restyle. |
| Share icon | `share_icon_btn()` :639 | Restyle. |
| Record line | `record()` :212 | Restyle. |
| Correction form, opt-out page | `build_report()`, `build_me()` | Restyle only. Form name and field names must not change. |
| Script behaviours | `src/app.js`: viewer-zone times, live states, card picker, countdown, flip and tilt, sheet, ZIP lookup | Countdown to seconds, on-air glow, day words (fix 1). |
| Week guide (desktop) | does not exist | New. |

### Signal meter: what build.py actually produces

The meter must map to these and nothing else:

| build.py output | Where | Words on the live site |
|---|---|---|
| `confirmed` | `derive()` | Confirmed |
| `listed` | `derive()` | Listed · not yet confirmed (short: Listed) |
| `tba` | `derive()` | TBA |
| `conflict` | set in data with `alternatives` | Sources disagree |
| flag `_stale` | `checks()` :970. Channel only, game today or tomorrow, last check over 2 days old | Needs a fresh check |
| flag changed | `badge()` :172. `changed_from`, shown for 2 days | Changed from X |
| past games | `badge()` :167-168 | Confirmed before the game / As listed before the game |

Two things follow. **Changed and Stale are flags, not statuses**: a game can be Confirmed *and* Changed, or Confirmed *and* Stale. The canvas draws them as replacing the level (4 blue bars, 1 grey bar). And **the canvas has no TBA state**. Question 3 covers both.

Also: each game has two facts with their own status (channel and time). The live card shows the channel's. The meter on the card should do the same, with the time's status in The details as today.

### Canvas vs what the site can truthfully show

| On the canvas | The site today | What it would take |
|---|---|---|
| "Checked 9:12 AM" | Check **dates** only. No time of day anywhere in the data. | A time would be invented. Question 4. |
| "No. 11 Iowa at No. 6 Tennessee" | No ranking field. Rankings appear only in one typed note. | A new data field and a source. Question 9. |
| Signal log with a dated line per source and "We recheck before kickoff" | One check date per fact, source names and links, and the reason for the badge. No promises about the future. | Build the log from what exists. Question 10. |
| "Subscribe in Calendar" | Per-game `.ics` only. No season feed. | New feature (new URLs, none changed). Question 11. |
| Per-game share image | One static `og.png`. | An image step in the build (a new dependency). Question 12. |
| "LIVE since 8 PM ET", "Iowa is on right now." | The site knows the scheduled window, not the broadcast. Live wording: "On now", then "Likely final". | Keep the ON AIR light. Use "On now" and "Started 8 PM ET". I'll fix this copy in round 2. |
| Stale copy "nightly check didn't finish" | The rule is: game today or tomorrow, last check over 2 days old. | Use the live words "Needs a fresh check". Round 2. |
| Stream cell lists service names | Lists hide after 45 days without a check. | Needs the fallback "or a live-TV app", as today. Round 2. |
| Nav says "Men's" on one board, "Men's hoops" on another | Config uses the full sport name. | Question 20. |
| "Show all 23 upcoming games" | Every game row is in the HTML. | Fine if the rows stay in the HTML and are only folded. |
| Text at 9 to 11 px | Live site already has 10 and 11 px labels. | Floor of 12 px. Question 14. |

### Artboards to add in Phase 1.5

Your list: wrestling, women's game page, busy 3+ game day, iPad width. From the audit, also: card back (flip), app-only game page (Peacock with "Also on NBCSN"), channel TBA, final game page, desktop game page and schedule page, and the small pages (About, Report, Is this me). One note on the busy day: no day in the real data has more than 2 games, so the 3+ board will be a made-up day, labelled as a sample.

## 5. Performance 🟢

Lighthouse 12, local build, simulated slow phone. Local numbers have no compression, so live should be the same or better.

| Page | Perf | A11y | Best practices | SEO | LCP | TBT | CLS |
|---|---|---|---|---|---|---|---|
| Home (mobile) | 98 | 100 | 100 | 100 | 1.5 s | 140 ms | 0 |
| Game page (mobile) | 95 | 100 | 96 | 100 | 1.8 s | 40 ms | **0.137** |
| Sport page (mobile) | 100 | 100 | 100 | 100 | 1.5 s | 20 ms | 0.01 |
| Home (desktop) | 100 | 100 | 100 | 100 | 0.3 s | 0 ms | 0 |
| Game page (desktop) | 100 | 100 | 96 | 100 | 0.4 s | 0 ms | 0.036 |

(The 96 on game pages is a local-only console error: `/api/where` needs Netlify.)

Live site, same settings:

| Page | Perf | A11y | Best practices | SEO | LCP | TBT | CLS |
|---|---|---|---|---|---|---|---|
| Home (mobile) | 99 | 100 | 96 | 100 | 1.1 s | 110 ms | 0 |
| Game page (mobile) | 95 | 100 | 96 | 100 | 1.0 s | 20 ms | **0.137** |
| Sport page (mobile) | 100 | 100 | 96 | 100 | 1.1 s | 80 ms | 0.01 |
| Home (desktop) | 100 | 100 | 96 | 100 | 0.3 s | 0 ms | 0.001 |
| Game page (desktop) | 100 | 100 | 96 | 100 | 0.3 s | 0 ms | 0.036 |

(The live 96 is my workspace, not the site: its network blocks the two analytics scripts, and Lighthouse counts the failed loads. From a normal connection expect 100.)

- **Page weight:** 87 to 98 KB uncompressed. HTML 12 to 16 KB, `styles.css` 33.7 KB, `app.js` 21 KB, `anton.woff` 16.4 KB.
- **Live, compressed: 38 to 40 KB per page.** HTML 3.6 to 5.1 KB, CSS 8.5 KB, JS 6.5 KB, font 16.5 KB. The font is the biggest single piece, which matters when On Air adds two more families.
- 🟡 **Layout shift on game pages (0.137, above the 0.1 "good" line).** When the script turns the flip card on, the front face grows to match the back and pushes The details down. Fix: size the card in CSS so nothing moves.
- 🟡 CSS and JS are not minified, and 19 to 28 KB of the CSS is unused on any one page.
- 🟡 The font ships as `.woff`, not the smaller `.woff2`.
- 🟡 `netlify.toml` sets no long cache for `styles.css?v=…`, `app.js?v=…` or the font, though their URLs already change with every build. Live, they are served `max-age=0, must-revalidate`, so every page view re-asks the server about each one.
- ⚠️ **Reskin risk:** On Air adds two font families (Inter Tight, JetBrains Mono), contour art and more motion. Budget for Phase 2: Lighthouse mobile 95 or better on all three page types, CLS under 0.05, fonts self-hosted as subsetted `.woff2` with no request to Google.

## 6. SEO 🟢

- 🟢 100 HTML pages. No duplicate titles or descriptions. Every canonical points at itself. One `h1` per page, no skipped heading levels.
- 🟢 Structured data parses on every page: SportsEvent on all 91 games, BreadcrumbList on 95 pages, WebSite on home.
- 🟢 `sitemap.xml` has 97 URLs. `/me/` and the 404 page are noindex. Descriptions use fixed dates, never "Today".
- 🟢 Calendar files keep a stable ID, so a changed time updates the event.
- 🟡 `/report/` can be indexed but is not in the sitemap. Pick one (I'd add it to noindex: it is a form, not content).
- 🟡 Some game titles run a little past 60 characters, and the home description is 171. Google may trim them. Not worth changing during a reskin.
- 🟡 One share image for all 100 pages.
- 🟢 Live: a missing page returns a real 404 status with the 404 page. `www.` redirects (301) to the main address. A URL without its closing slash redirects (301) to the one with it.

**Reskin rule:** titles, descriptions, canonicals, structured data and the sitemap must come out byte-for-byte the same. I'll diff them before and after.

## 7. Accessibility 🟡

- 🟢 Lighthouse 100. Skip link, visible gold focus rings, works with JavaScript off, reduced motion stops every animation (I checked in the browser).
- 🟡 **Flip card name.** Lighthouse flags it on every page with a card: the card's spoken name ("Show every way to watch FS1") doesn't match the text on it. On home it is a link that flips instead of going anywhere. In the reskin it should be a real button whose name starts with the visible text, with the game page link kept inside.
- 🟡 **Tap targets under 44 px:** sport pills 40, "Sources" toggle 32, header logo link 28, "Change" (ZIP) 20.
- 🟡 **Text under 12 px:** badges and sport labels 11 px, tags and "app only" 10 px.
- 🟡 Two smooth scrolls ignore reduced motion (`app.js:237` and `:370`).
- 🟢 **Canvas colours pass on the dark background** (#07070A): ink 18:1, dim text 8.2:1 (7.4:1 on the glass card), gold 13.4:1, red text 8.8:1, blue 11.4:1, dark text on gold 13.4:1.
- 🟡 **On glass over contour art,** contrast depends on what sits behind the text. The card needs a solid enough backing, and a plain fallback when "reduce transparency" is on (the live site already has one at `styles.css:127`).
- 🟡 **Empty meter bars are 1.5:1,** which is invisible to some people. Fine only if the word ("Confirmed", "Listed") always sits beside the bars. Colour alone must never carry the meaning.
- 🟡 **New motion** (channel glow, ON AIR pulse, ticking seconds) must stop under reduced motion, and the ticking countdown must not be announced every second by screen readers.

## 8. Security headers and forms 🟡

- 🟢 `netlify.toml` sets `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options` and a `Permissions-Policy`. External links use `rel="noopener"`. No cookies. Analytics loads only on the real hostnames and respects the opt-out.
- 🟢 `/api/where` (`netlify/edge-functions/where.js`) returns only an approximate area, stores nothing, and is marked `no-store`.
- 🟡 **No content security policy.** The pages use small inline scripts (analytics loader `build.py:266`, structured data, the `/me/` script `build.py:907`), so a policy needs hashes or moving those into `app.js`. Worth doing after the reskin, in report-only mode first.
- 🟡 **The form has a honeypot only** (`build.py:893`). Fine at this traffic. If spam starts, Netlify's own filter is the next step (a Netlify setting, so yours to change).
- 🟡 **Discord forward** (`netlify/functions/submission-created.js`, merged today): the webhook is a Netlify secret, failures never block a submission, good. Long answers are cut at 1,000 characters in Discord; the full text stays in Netlify.
- 🟢 Live: HSTS is on (`max-age=31536000`), Brotli compression is on, and all four headers from `netlify.toml` are served on pages and files.
- 🟡 Small: the `/api/where` answer doesn't carry `X-Content-Type-Options` (edge function responses skip the `netlify.toml` headers). One line in `where.js` fixes it.

## 9. Dead code 🟡

- `build.py`: `watch_ways()` (:387) and `when_word()` (:511) are never called. The `radio: true` field on 2 games is never read.
- `src/app.js`: the `[data-hero-sub]` block (:93) looks for an element the build no longer writes.
- `src/styles.css`: 11 classes never appear in any built page or script (`chan-tap`, `hc-badge`, `hc-label`, `hc-stream`, `hc-time`, `icon`, `tvs-link`, `tvs-x`, `kind`, `ways`, `wcard-wrap`), plus the `.chnum summary` rules and `@keyframes liveglow` (:178). About 5 KB.
- GitHub: 22 of 27 remote branches are already merged. Deleting them is a GitHub change, so it's yours to do or to ask for.

The reskin replaces the stylesheet, so the dead CSS goes away on its own. The rest is a few lines.

---

## Top 10 fixes, ranked by impact vs effort

| # | Fix | Impact | Effort | When |
|---|---|---|---|---|
| 1 | Day words ("Today", "Tomorrow", "No game today") from the visitor's clock, not the build clock. Fix the About line with it. | 🔴 High: the site is a day behind every morning, including CFP morning | Small | **As soon as you OK it** (well before Dec 19), own PR |
| 2 | Recheck the CFP game on Dec 17 or later (your existing task, but Dec 16 is one day too early to clear the stale flag) | High | Tiny | Dec 17 to 19 |
| 3 | Make the "Checked" pill speak for its own page | High (trust) | Small | With the reskin |
| 4 | Fixture build: `--data`, `--out`, `--no-log` flags and a sample data file with every state | High for a safe reskin | Small | First step of Phase 2 |
| 5 | Stop the game-page layout shift (CLS 0.137) | Medium | Small | With the reskin |
| 6 | Tap targets to 44 px, text floor 12 px, flip card as a real button, smooth scroll respects reduced motion | Medium | Small | With the reskin |
| 7 | Run log: add `trigger`, and put STALE into `needs_brent` | Medium | Tiny | With fix 1 |
| 8 | Fonts as subsetted `.woff2`, long cache for versioned files, minify CSS and JS at build | Medium | Small | With the reskin |
| 9 | "p.m." wording in 2 notes and 1 source label | Low | Tiny | Any time, with your OK |
| 10 | Content security policy (report-only first), `/report/` to noindex, delete dead code | Low to medium | Small to medium | After the reskin |

## Reskin plan

**Phase 1.5, canvas (now, as soon as you answer).** Apply your decisions to all 15 artboards, fix the copy that overclaims, draw the signal meter exactly as you pick in question 3, add the missing artboards, reply in every thread, log each round. Repeat until you say approved.

**Phase 2, build (only after canvas approval).**

1. **Safety net first.** Add the fixture build (fix 4) and a compare script: file list of `dist/`, sitemap, titles, descriptions, canonicals, structured data, `.ics` files and `last_build.json`, before vs after. The reskin passes only if all of those are identical.
2. **Tokens.** One `:root` with the On Air palette, type scale, spacing and motion. Self-hosted Anton, Inter Tight and JetBrains Mono (all open licences), subsetted `.woff2`.
3. **Components**, in this order: page shell and pill, signal meter, answer card (front, back, on-air state), schedule row, TV / Stream / Radio panels, signal log, result line, pills and buttons, form.
4. **Page types:** home, game page, sport page, then About, Report, Is this me, 404. Then the desktop layout and week guide.
5. **States:** busy day, double day, no-game day, on now, TBA, not final, conflict, changed, stale, final, CFP, app-only. Screenshots of each at 430, 1180 and 1920.
6. **Proof:** Lighthouse before and after, the compare script's output, the URL check.
7. **One PR.** Wait for your "merge". Not before Dec 19 unless you say so.

Templates stay as f-strings in `build.py` (no new framework). The rulebook block gets zero diff.

Fix 1 is not part of the reskin. If you approve it, it goes out as its own small PR this week.

## Risk list

| Risk | How I'd guard it |
|---|---|
| Wrong day words on CFP morning (today's site, before any reskin) | Fix 1 before Dec 19 |
| The reskin quietly changes a status | Zero diff in the rulebook block, identical `last_build.json` |
| A URL changes or disappears | Identical `dist/` file list and sitemap. Any change stops and asks you. |
| Search snippets change | Titles, descriptions and structured data diffed to be identical |
| The site gets slower (two more fonts, art, motion) | Budget in section 5, measured before and after |
| The design promises what the data can't back (check time, rankings, future rechecks) | Questions 4, 9, 10. Nothing invented. |
| "ON AIR" reads as "we know it's on" | Keep the "On now" and "Likely final" wording |
| Changed or Stale hides whether a channel is Confirmed | Question 3 |
| Motion bothers people or drains batteries | Everything stops under reduced motion. No animation off screen. |
| Text over contour art is hard to read | Solid card backing, checked contrast, reduce-transparency fallback |
| The flip card (which you like) gets lost because it isn't on the canvas | Question 8, plus a card-back artboard |
| The correction form breaks | Form name and field names unchanged, one test submission on the preview |
| Analytics events stop | Keep every `data-track` attribute |
| Other sessions change `build.py` or `styles.css` during the reskin | Keep other PRs away from templates and CSS until the reskin merges, or I rebase |
| Conflict and Changed have never run on real data | Fixtures in Phase 2 |
| A bowl game appears mid-reskin (Cotton Bowl if Iowa wins) | Data-only change, lands on main as usual, the reskin branch picks it up |

## What I couldn't check

- **The plain `http://` redirect.** This workspace only makes HTTPS requests, so I couldn't watch `http://` bounce to `https://`. HSTS is on and Netlify forces HTTPS by default, so I expect it works.
- **Lighthouse "best practices" from a normal connection.** Mine blocks the analytics hosts (see section 5).
- **Search Console and Netlify settings.** Off-limits by your rules, and not needed for this audit.
- **The `FETCH_MODE` repo variable.** Not readable from here. The fetch log shows one dry run and no writes.

## Live checks (Dec 8, about 6:15 PM Iowa)

| Check | Result |
|---|---|
| Home, CFP game page, men's basketball page at 430, 1180, 1920 | Match the local build of the audited commit. Same `styles.css` and `app.js` version. |
| `https://www.iowagametoday.com/` | 301 to `https://iowagametoday.com/` |
| `/football/2026-postseason` (no closing slash) | 301 to `/football/2026-postseason/` |
| A made-up URL | 404 status, 404 page |
| HSTS | `max-age=31536000` |
| Compression | Brotli on HTML, CSS, JS, sitemap |
| Security headers | All four from `netlify.toml` served |
| Caching | HTML, CSS, JS, font: `max-age=0, must-revalidate`. `og.png`: 7 days. `/api/where`: `private, no-store`. |
| `/cal/fb-2026-postseason.ics` | 200, `text/calendar` |
| `robots.txt`, `sitemap.xml` | 200 |
| Lighthouse | Table in section 5 |
| Day words with the clock at Wed Dec 9, 8:00 AM Iowa | Wrong, as predicted (section 2) |

---

## 💜 Questions for Brent

Each has my recommendation. "All as recommended" is a fine answer.

**Before Dec 19**

1. 💜 **Ship the day-words fix now, as its own small PR?** It makes "Today", "Tomorrow" and "No game today" come from the visitor's clock, so the late nightly can't make them wrong. No rule, data or URL changes. **Recommend: yes, right away.** It's wrong every morning now, and it must be live well before Sat Dec 19.
2. 💜 **Add `trigger` to the run log and put STALE games into `needs_brent`, in the same PR?** **Recommend: yes.** Tiny, and it makes the log tell you about a stale game before game day.

**Canvas, round 2**

3. 💜 **Signal meter mapping.** build.py has 4 statuses plus 2 flags. Pick one:
   - **(a) Bars show the status, flags sit beside them.** Confirmed = 4 gold bars. Listed = 2 gold bars. TBA = 0 bars. Sources disagree = 4 red bars. Then a small blue "Changed from X" chip or a grey "Needs a fresh check" chip next to the meter when the flag is on.
   - (b) As drawn on the canvas: Changed and Stale take over the whole meter, with a fixed order when two apply (Sources disagree, then Stale, then Changed, then the status).
   - **Recommend (a).** It matches build.py exactly and never hides whether a channel is Confirmed.
4. 💜 **What the "Checked" pill says.** The data has check dates, not times, so "Checked 9:12 AM" would be made up. **Recommend:** one line, "Checked today" / "Checked yesterday" / "Checked Dec 7", and it speaks for the game on that page (on home, the game in the card). A time of day can come later if the fetcher starts recording one.
5. 💜 **Cut the gold Watch button on On now and Desktop too?** (Open in your canvas thread.) **Recommend: yes, everywhere**, as your decision list already says. The 2 games with a direct link keep it as the first row on the back of the card and in the Stream panel.
6. 💜 **The "Last game" line on the first screen: keep or move?** (Open in your thread.) **Recommend: move it below the fold.** First screen stays header, card, hint.
7. 💜 **No game today, and two or more games in a day: still one card?** **Recommend: yes.** No game today: the card shows the next game with a longer countdown ("T–3D 04H"), no headline. Two or more today: the card shows the game that is on now or next, and the hint under it reads "2 games today ↓" with the others as the first rows below the fold.
8. 💜 **Keep the flip card, tilt and gold shine in On Air?** It shipped Dec 8 and isn't on the canvas. **Recommend: keep it**, and I'll draw the back of the card as an artboard.
9. 💜 **Rankings ("No. 11 Iowa at No. 6 Tennessee").** The site has no ranking data. **Recommend: drop them from the design.** Adding them means a new data field and a new source to keep current, which is a new source by your rules.
10. 💜 **Signal log.** **Recommend: build it only from what the data has:** each source's name and link, the last-check date, and the plain reason for the level ("Two independent listings agree"). No per-source timestamps and no "we recheck before kickoff" line, since nothing guarantees that.
11. 💜 **"Subscribe in Calendar" (a season feed per sport).** Doesn't exist yet. **Recommend: leave it out of the reskin PR and build it right after as its own PR.** Until then the button stays "Add to calendar" per game. I'll save it as an Idea in Notion.
12. 💜 **Per-game share images.** Needs an image step in the build. **Recommend: not now.** Redraw the one `og.png` in the On Air style; save per-game images as an Idea.
13. 💜 **Desktop week guide** (sports down the side, days across). It's new but buildable from the data you have. **Recommend: keep it**, below the fold like everything else.
14. 💜 **Floor of 12 px text and 44 px tap targets, even where the canvas draws smaller?** **Recommend: yes.**

**From the rebuild brief (your 4 open questions)**

15. 💜 **Which sports count? Add swimming, track and tennis, which stream on B1G+?** **Recommend: skip them for now.** Keep the rule "on TV or a main stream", and add gymnastics, baseball and softball when their TV lists come out. B1G+ carries nearly every home meet, and all of it would be hand entry.
16. 💜 **Women's wrestling: add events once TV or a stream is announced?** **Recommend: yes, as soon as Iowa or the broadcaster names one** (the NCAA Championships in Coralville, Mar 5 to 6, first). Not before.
17. 💜 **Keep the word "Listed" or switch to "Known so far"?** **Recommend: keep "Listed".** It's short, it fits beside the meter, and "Listed · not yet confirmed" already explains it.
18. 💜 **Is 14 days the right confirm window?** **Recommend: keep 14 for now.** Changing it is a rule change, so it stays out of the reskin. Revisit when the fetcher is writing daily checks; 7 days may fit better then.

**Housekeeping**

19. 💜 **Fix "p.m." / "a.m." in 2 game notes and 1 source label?** Wording only, no facts change. **Recommend: yes**, in the question-1 PR.
20. 💜 **Nav labels.** **Recommend: "Men's", "Women's", "Football", "Wrestling"** in the pills, full sport names in page titles (unchanged).
21. 💜 **Long cache for versioned files in `netlify.toml`?** It's a file in the repo, so it goes through the PR like any code, but it does change how Netlify serves the site. **Recommend: yes**, as part of the reskin PR.
