# Prop Streak Lab

An NFL player-prop research site. Pick a player, a stat and a line, and get a
calibrated chance of clearing it — with the raw last 5 / 10 / 15 / 20 hit rates, a
color-coded game log, this week's matchup, injury status, and live Polymarket
prices. Every pick the site makes is recorded before kickoff and graded afterwards,
so the **Past picks** tab shows exactly how well it has done.

Data comes from [nflverse](https://github.com/nflverse) public releases (weekly
player stats, snap counts, schedules, injury reports, rosters). Prices come from Polymarket's
public API.

**It updates itself.** A GitHub Action pulls fresh data every 10 minutes, grades
finished games, records the upcoming picks with their prices, and redeploys the site.

## What's on the page
Every sport page has two views. **Simple**, the default, shows each pick's player, line, chance, both exchanges' prices
and the payout, and last 10 games, one line per list header, and the This week / Player / Past picks tabs. **Pro** adds the
model's edge, opening prices and moves, sorting, each list's full rules and the Tools tab.
After the 18+ check, a new visitor is asked which one they want (anyone who passed the check earlier is asked once). The
Simple | Pro buttons in the header switch views, and the choice is saved in `localStorage` (`psl_view`). `app.js` sets
`<html data-view>`; `app.css` hides `.pro-only` parts and the extra card numbers (`.edgebit`, `.pxmove`, the second
exchange chip) in Simple.

### Research tab
- **Model chance** — the headline number. Instead of "hit 7 of the last 10", the
  model takes the last 30 games, weights recent ones more (half-life 8 games; the
  NBA, NHL and MLB pages use their own, see methodology.html), smooths the values
  into a distribution and reads off the probability of clearing the line. Small samples are shrunk toward 50/50 and every chance comes with an
  80% range. The Last 5/10/15/20 tiles show the plain hit rates for comparison.
- **Game-context adjustment** — before reading off the chance, the distribution is
  scaled for this game: the Vegas implied team points (from the total and spread)
  versus the player's usual, and how much the opponent's defense allows to the
  position versus the league average. The strengths were fitted on the backtest
  with `tools/tune_context.py` and validated on held-out weeks (they're small:
  implied points to the 0.25 power; defense to the 0.75 power for passing, 0.5 for
  receiving, 0.25 for rushing). It also reads the player's role from nflverse
  snap counts: offensive snap share over the last two games against their usual
  (recency-weighted, last eight), to the 0.5 power — a back who just took over the
  job, or a starter who lost it, moves before the box score catches up. On held-out
  weeks that lowered log loss in every stat family (0.5960 -> 0.5924 over 16,993
  cases). For everything but passing stats, each past game is put on the recent
  share by its own snap share, so games already played at the new share aren't
  cut twice (log loss 0.55471 -> 0.55431 on odd weeks, 0.55707 -> 0.55635 on
  even). It's skipped when the injury boost already raises that stat. The tile
  shows the multiplier, and a checkbox turns the adjustment off so you can see the
  raw history.
- **Trades** — a quarterback, back, receiver or tight end who played for a team this
  season and is now on another (traded, released and signed, claimed: found from the
  game log's teams against the current roster, no hand-kept list) leaves his work to
  his old team for good. Each teammate's games with him are rebuilt as if he had sat
  them, handing on half his carries and targets (a quarter of a quarterback's passes and
  carries) by how the group split the work; he's projected from his own log in his new
  team's games. On 45 such moves in 2024-26 that lowered log loss for receiving
  (0.6211 -> 0.6174) and rushing (0.6467 -> 0.6405) props; `tune_trade.py` re-fits it.
  The page shows it as "Volume ▲ ... (now HOU)".
- **This week strip** — opponent, kickoff, Vegas spread and total from the schedule.
- **Badges** — official injury report status, injured reserve / practice squad,
  offseason team changes ("now with X, log from Y"), rookies, small samples.
- **Trend & usage** — last-5 vs last-20 average, current streak against your line,
  target share (or carries / pass attempts) trend.
- **Share** — every prop has its own link (`nfl.html#player/<id>/<stat>/<line>/<side>/<name>`,
  same on every sport page). The address bar follows what you're researching, and the
  🔗 Share button copies it (or opens the phone's share sheet). Opening one loads that
  exact player, prop, line and side.
- **My bets** — tap **+ Track this bet** on a pick's details or the Player tab's verdict card and it's
  listed in the Tools tab, graded from the box score (the game is matched by its exact date — or NFL
  season and week — and opponent), with your record and units at the price you tracked it at. Saved
  on the device only.
- **Bet calculator** — type your Polymarket price to get the multiplier, edge,
  expected value and a quarter-Kelly stake.
- **Parlay builder** — combined model chance, real payout at your prices, and a
  warning when legs come from the same game (they're correlated).
- **Filter bar** (Today tab, every sport page) — narrow Value spots and Top 25 Surest to one game,
  one prop, over or under, a price band, or only starred players (`PS.filterBar`, app.js). Remembered
  on the device per sport.
- **Watchlist across sports** — a ☆ on every pick card and in each pick's details sheet stars the
  player; the Tools tab's Watchlist shows every starred player's upcoming priced props on that page
  and links to starred players on the other sport pages (`PS.watch`, `PS.renderWatchlist`; saved on
  the device in `psl_watch_all`, older per-sport watchlists carried over).
- **Every listed line** (Player tab, NFL/NBA/NHL/MLB) — under the verdict, every line the exchanges
  list for that player and stat, with the model's chance, both prices and the edge, the best edge
  marked (`PS.lineLadder`). Tennis lists the player's upcoming priced sides instead.
- **Exact market links** — "Find this prop on Polymarket / Kalshi" opens that game's market, not the
  exchange's home page: the builders save each game's Polymarket US event and Kalshi event per stat
  (`depth.exchange_links` → `links` in each sport's JSON), and `PS.exchangeUrls` builds the URLs.
- **Bet calculator and parlay builder on every sport** — the NFL page's tools, shared in app.js
  (`PS.betCalc`, `PS.parlaySlip`) and added to the NBA, NHL, MLB and tennis Tools tabs.
- **Parlay by payout** (Tools tab, every sport page, tennis included) — set a payout range (say
  1.4x–1.6x), a lowest model chance (say 90%) and the most legs, and `PS.parlayFinder` (app.js)
  finds the parlay with the highest model chance whose real payout lands in the range: each leg at
  the cheaper of Polymarket and Kalshi with $25+ offered, no locked or started picks, one leg per
  game unless you allow same-game legs. A beam search, checked against brute force. It shows the
  market's own chance (1 / the payout) beside the model's, and when nothing reaches the chance you
  asked for it says so, with the likeliest parlay at that payout and the most it can pay at that chance.
- **Distribution, matchup & splits, game log** — histogram of the last 20 with
  your line, home/away splits, history vs the opponent (auto-selected for this
  week) and the opponent's defense-vs-position rank, blended across this season
  and last.
- **Why this number** — under the tiles, the model shows its work: the
  recency-weighted average and spread, how many standard deviations your line sits
  from it, what the Vegas number, the opponent's defense and the snap share scaled it by, how much
  a thin sample was shrunk toward 50/50, and the calibration temperature — each
  step with the running probability. "Show the math" prints the whole chain on one
  line.
- **Top 25 Surest** — the 25 player props on this week's Polymarket board with the
  highest model chance, regardless of payout, each with the **live Polymarket US
  price** for that side and the model's edge over it.
- **Value spots** — two rules, both stated on the panel itself so readers know what
  qualifies: **(1)** Polymarket gives it at least a **30% chance** (an ask of 30¢ or
  more) and **(2)** the model puts it at least **15 points higher** — so a 30¢ ask
  needs 45%, a 50¢ ask needs 65%, a 70¢ ask needs 85%. Rule 1 is what keeps penny
  longshots off the list: a 6¢ ask against an 11% model chance is a huge percentage
  edge and a bad bet. Everything clearing both is listed, ranked by that edge in
  points — no fixed top 25 — and props still need 6+ effective games of history.
  **Both sides of every market are tested**, so an under appears whenever its ask is
  the cheap one. Both rules are judged on the **live Polymarket US price shown in the
  row** — the price you'd actually pay — so the edge printed is always the edge the
  row qualified on, and a prop leaves the list as soon as its price moves against it.
  This matters more than it sounds: the global book's Under prices are derived from
  `1 - bestBid` on a mostly one-sided NFL book, so they run far too rich and were
  quietly keeping unders off the list. On a live board it roughly doubled the list and
  took it from all-overs to about half unders. `build.py` prices its recorded picks
  the same way (see below), so Past picks and the board agree.
- **Hit streak leaderboard** (Tools tab) — longest active over streaks, now alongside the
  model's chance that the streak extends and the live Polymarket price for it.

The **Polymarket** column on those three boards reads Polymarket US, the exchange
the site's links point to. One request per game prices every prop in it, so the
three boards share a single refresh about once a minute. A price is only ever used
for the **same line** — where Polymarket US lists a prop at a different number (the
hit-streak board uses the site's own seeded lines, so this is common there) the row
says so and shows that price as context, with no edge, since an edge against a
different bet is meaningless.

### Past picks tab
- **Live picks** — everything the auto-updater recorded before kickoff (all modeled
  props, tagged Top 25 Surest / Value where they qualified), graded from the
  box score: hit, miss, push, or DNP.
- **Backtest** — what the model would have said before every past game using
  only earlier games, at the site's auto-seeded line, graded. This is what makes
  the calibration chart meaningful from day one.
- **Filters** — source, list, season, week, team, opponent, position, prop, side,
  result, player search. Summary tiles, a calibration chart ("when it said 80%,
  how often did it hit?"), hit rate by week, a breakdown by recommendation list
  and by prop type, and a sortable table. The live record of each list also shows
  next to its heading on the Research tab.

## Polymarket and Kalshi links
The links to Polymarket and Kalshi are plain links to `https://polymarket.us` and
`https://kalshi.com`, with no referral codes: the "Find this prop on…" buttons in a pick's
details (`REF` in `app.js`) and `guides/polymarket-and-kalshi.html`. (The sport pages' header
buttons for the two exchanges were removed on Oct 15, 2026.) The boards' "Join our Polymarket
group" button links to the Prop Streak Lab squad, also without a referral tag.

## Membership
Since Dec 2026 the boards are for members: 7 days free, then $9.99 a month through Stripe, cancelled any
time from **Account** in the header. Free for everyone: the home page (Pick of the Day and the first two of
today's picks), the Record, Methodology, guides and legal pages. The site is served by a Cloudflare Worker (`worker/index.mjs`, sent by `paywall/deploy.sh` after each update pass), where
`functions/_middleware.js` checks each request against the free list in `paywall/gate.mjs`; members sign in
with an emailed one-time link. While `PAYWALL` in `wrangler.toml` is off, everything stays free.
Launch steps (server for the update runs, Cloudflare, Stripe, Resend, secrets): `paywall/SETUP.md`.

## Offline app
`sw.js` (a service worker, registered by `app.js`) makes the home-screen app open instantly and keeps
working offline. Pages and `.json` data always come from the network when it answers, and are saved
as they load; only when the network fails or stays silent for 4 seconds does the last saved copy come
back, with a small bar saying "Offline: showing data from 9:42 PM". A page never saved shows
`offline.html`. `app.js`, `app.css`, fonts and icons are served from the cache (a new `?v=` is a new
file). Prices fetched from Polymarket/Kalshi, anything under `/team/` and any `{cache:'no-store'}`
fetch are never cached. `?nosw` on any page removes it from that browser; `KILL = true` in `sw.js`
removes it everywhere.

---

## What's in this folder

| File | What it does |
|------|--------------|
| `index.html` | The website. Self-contained with the current dataset baked in. |
| `template.html` | The same page with a `__DATA__` placeholder. The builder fills it in. Don't delete it. |
| `build.py` | Downloads nflverse and Polymarket data, rebuilds everything below. Standard library only. |
| `data.json` | The dataset (player game logs, this week's schedule, injuries, defense ranks). |
| `slate.json` | This week's Polymarket player-prop events, used by the board scan. |
| `picks.json` | Every recorded pick, live and backtest, with grades. Read by the Past picks tab. |
| `build_soccer.py` | The soccer builder (since Dec 8, 2026; featured like the other sports since Dec 12, 2026). Goal props only, the one soccer player prop either exchange lists: 1+, 2+ and 3+ goals for each starter on Kalshi (UCL, EPL, La Liga, Serie A, Bundesliga, Ligue 1, MLS) and Polymarket US, both opened about an hour before kickoff, once lineups are out. The model is `soccer_model.py` (goals per 90 blended with shots on target, expected minutes as a starter, team attack and defence, calibrated; `python soccer_model.py backtest` / `fit`), over ESPN match reports since Jul 2025 kept a month a file in `soccer_results/` (`soccer_data.py`; `python soccer_data.py backfill` fills missing months). `soccer_backtest.py <prices.json>` is the multi-layer price backtest that chose Value = No on 3+ goals. Records and grades the picks (`soccer_picks.json`; a player who doesn't start is void), writes `soccer.json` and `soccer.html` (from `soccer_template.html`). Never fails the deploy. |
| `build_wnba.py` | The WNBA builder (since Dec 11, 2026; a sport under test, first games May 2027). A copy of `build_nba.py` with Kalshi as the only price source, since neither Polymarket nor Polymarket US lists WNBA player props: points, rebounds, assists and threes. Same model and list rules as the NBA until the WNBA has graded picks of its own; kept off the home page and the other featured lists until then. Writes `wnba.json`, `wnba_picks.json`, `wnba_stats.json` and `wnba.html` (from `wnba_template.html`). |
| `build_tennis.py` | The tennis builder (ATP and WTA singles, match markets, not player props). Reads every result from ESPN's tennis scoreboards (cached in `tennis_results.json`), rates every player (Elo, overall and per surface), plays each upcoming match out game by game for the chance of every scoreline, prices the match winner (Polymarket US and Kalshi), set winners, exact scores, game spreads and total games (Kalshi), records and grades the picks (`tennis_picks.json`), and writes `tennis.json` and `tennis.html` (from `tennis_template.html`). `python build_tennis.py backtest` prints the calibration and totals checks. Standard library only; never fails the deploy. |
| `build_record.py` | Writes the public **Record page** (`record.html`, `record.json`, from `record_template.html`) every pass: every list in every sport, all-time and last 30 days (picks, hit rate, units and return at the recorded price, price move), a weekly units line per list, calibration, model vs. market (Brier scores), Pick of the Day, and a "What's losing" block that names the lists that are down. Tennis is shown apart as a sport under test. Linked from the trust line on every page. Tested in `test_build_record.py`. |
| `build_today.py` | Runs after the five builders and writes `today.json` from their picks and season records, plus `live` (every Value and Top 25 pick in today's games, which the home page's "Live now" section follows from ESPN's live box scores, with your tracked bets) and three agent feeds: `fast` (featured props whose price moved 10¢+ in the last hour, from snapshots in `fast_hist.json`; shown on the home page and in the board's pick details), `fastAll` (the same for every upcoming priced pick, Value and Top 25 or not, up to 25, each with `why`: what the injury and lineup feeds say; the team dashboard's Moving fast panel), `flags` (featured picks whose player is on an injury report or missing from a posted lineup) and `promo` (today's Value spots against a usual day), both for the team dashboard. Standard library only; never fails the deploy. |
| `slim.py` | Keeps the NHL, NBA and MLB pages light. Each builder still writes its full `<sport>.json` (every player's game log, read by the other scripts), but bakes a slim copy into `<sport>.html`: only players with a pending pick on a list (the Today tab's cards) keep their game logs; everyone else keeps their name, position and team (`lazy: 1`, `gn` = games). The page draws Today from that, then loads `<sport>.json` in the background (`ensureFull()` in each template) and waits on it wherever another player's log is needed: the Player tab, the hit-streak leaderboard, Compare, tracked bets, the parlay slip and the bet-slip scanner. If that file can't load, the page says so and the picks keep working. Tested in `test_slim_players.py`. |
| `today.json` | The home page's cross-sport **Today** feed (the best upcoming value spots, at most 3 per sport up top, each linking to its prop) and the season records on the sport tiles. |
| `botd.py` | **Pick of the Day** for the home page (renamed from "Bet of the Day", its Lock now "Safe Pick", for Meta ad review), run by `build_today.py`: a **Safe Pick** (`lock` in the data) (price 90–91¢ and a model chance of 90%+; 90–96¢ until Nov 25, 2026, when picks at 92–96¢ were found to lose money while 90–91¢ came out slightly ahead) and a **Value Shot** (price 30–50¢, so 2x or more, and a model chance of 70–80%), from every sport's upcoming picks. Picked from 11 AM ET, never swapped once posted, "No bet today" if nothing qualifies by 7:30 PM ET. Skips players the news flags (injury status, limited practice, not in a posted lineup) and props with under 6 effective games. Graded from each sport's own picks file; a DNP is a void. |
| `botd.json` | Every Bet of the Day ever posted (that's the record), its results, the running record per slot, and how picks inside each slot's price/chance window have done on the whole graded record (the "picks like this" rate the home page quotes). |
| `tiktok_post.py` | Once a day (its own workflow, `tiktok.yml`): three short videos and one photo carousel from today's picks, sent to the TikTok inbox as drafts to post from the app. See *Daily TikTok drafts* below. |
| `post_daily.py` | Once a day, posts yesterday's Value results and today's best value (with links) to Discord and/or Telegram, and emails it (with Bet of the Day) to the daily picks list through Buttondown (`BUTTONDOWN_API_KEY`). Needs the secrets below; does nothing without them. |
| `health.py` | Last in every run (every 10 minutes): reads every step's log for a data source that failed (`skipped (…)`), a builder that crashed, a stale data file or picks stuck ungraded, and keeps `health.json`. A problem that lasts 18 runs in a row (~3 hours) turns the run red, so GitHub emails you (then at most once a day while it lasts). The site still deploys either way. |
| `news.py` | Pre-game news in **test mode**, used by the NFL, NBA and MLB builders: ESPN injury reports, MLB's posted lineups, and Open-Meteo forecasts at outdoor NFL stadiums and MLB parks. It's recorded on each pending pick (`nw`) with `p2`, the chance the pick would have with the news at the strength the backtest found. It changes no chance or list. Each build logs `news test: ...` lines, including how `p2` compares with the live chance on graded picks. A feed that can't be reached records nothing. |
| `test_news.py` | Unit tests for `news.py` and the builders' `news_test` steps, on payloads shaped like the real feeds: `python -m unittest test_news`. |
| `test_botd.py` | Unit tests for `botd.py`: the slot rules, the news filter, posting at 11 AM ET without ever swapping, closing empty days, grading and the record: `python -m unittest test_botd`. |
| `methodology.html` | "How the model works" — the public write-up of the model, the matchup adjustments, calibration, the list rules and how picks are graded. Linked from every footer and the trust line under each hero. |
| `cards.py` + `og/draw.html` | **Link-preview cards** (1200x630 `og:image`) so a shared link unfurls as a wide card instead of the square logo: `og/site.png` (player, game and guide pages), `og/<sport>.png` (each sport page: its lists over 30 days, losses in red), `og/home.png` (today's Pick of the Day, both picks), `og/record.png` (every sport's Value units), and one card per Value pick's share page (`p/<sport>/<key>.png`, queued by `build_games.py`, drawn once with the price and chance "as of" that day, deleted with the page). `og/draw.html` draws them on a canvas with the site's fonts and writes 256-colour PNGs (about 35 KB each); `cards.py` opens it in headless Chrome after `build_games.py`, only for cards that are missing or changed (`og/state.json`), the daily ones at most once a day. No Chrome: nothing drawn, pages keep their images. Tested in `test_cards.py`. |
| `build_players.py` → `players/` | One static page per most-bet player (up to 60 per sport): title, description and share preview, this week's props with model chance, price, edge and call, the last 10 games, and a link into the full model; plus `players/index.html`. Rebuilt once a day (`--force` rebuilds now); the pages are re-added to `sitemap.xml` every run, since `build.py` rewrites it. |
| `app.js` / `app.css` | Shared look and behavior for every page: fonts (Archivo headlines, Inter body and numbers), colors, icons (Lucide, swapped in for emoji at runtime), the verdict card, pick-details sheet, one-time 18+ check, explainers, share links, ticker (no page shows it since Oct 13, 2026) and trust line. |
| Design tokens | The top of `app.css` is the site's one design system: colors (`--ps-bg`, `--ps-green`, with `-rgb` twins for tints), a type scale (12px floor), corner radii and the 44px tap size. Every page's CSS reads them, so a seasonal theme is one block of overrides (see `christmas.css`; `thanksgiving.css` before it). The end of `app.css` makes controls 44px on touch screens and cross-fades between pages (`@view-transition`, off with reduced motion). Home pick cards draw a price-since-listed sparkline (`PS.pxSpark`, from `today.json`'s `sp`, kept in `fast_hist.json` by `build_today.py`; tested in `test_spark.py`). |
| `fonts/` | Self-hosted fonts (Barlow Condensed for labels, Archivo, Inter), with their SIL Open Font License files. |
| `LICENSE-lucide-icons.txt` | License notice for the Lucide icon shapes bundled in `app.js`. |
| `start_run.py` | Used by the update job to start the next update run and a watchdog check: it asks GitHub for the run, then checks that run really started and asks again if it didn't (on Nov 11, 2026 a request GitHub accepted ended in "startup_failure" and the chain stopped for an hour). Tested in `test_start_run.py`. |
| `.github/workflows/update.yml` | The update job: two update passes 10 minutes apart per run, and each run starts the next when it ends, so the site updates about every 10 minutes even when GitHub's scheduler stalls. The 20-minute schedule restarts the chain if a run is ever lost. |
| `watchdog.py` | Its own workflow (`.github/workflows/watchdog.yml`), started by every update run when it ends (about every 20 minutes; its 30-minute schedule is a backup, since GitHub sometimes goes hours without starting it): checks the live site from the outside, and restarts the update chain itself when no update run is queued or running and none has started in 30 minutes. Is the update job still running and passing, is the data fresh, does every main page and data file load, and does each board open in headless Chrome without script errors? A problem opens one GitHub issue ("Site watchdog: …"), updated as it changes and closed once everything passes; the team dashboard's health panel shows it too. |
| `dashboard_check.py` | Runs after `watchdog.py` on every watchdog check: the team dashboard loads with no script errors and has every part its script uses, `team/stats.enc` and `team/edges.enc` open with the team password and are fresh, and `today.json` still has the fields its panels read. Problems open one "Team dashboard" GitHub issue. |
| Affiliate links | Private affiliate program (no public page): affiliates the team recruits share `propstreaklab.com/?ref=<code>` and are paid $0.20 per new viewer (a first-time browser that keeps the site on screen 20 seconds), every two weeks once they reach $10. `app.js` counts these as `ref/<code>/new` events; `team_stats.py` and the dashboard's Affiliates tab total them per pay period and week. Every arrival through a link also sends `ref/<code>/stay/<mark>` as the visit passes 0s, 10s, 20s, 1, 3, 10 and 30 minutes on screen, which the tab turns into each affiliate's average time on site. |
| `site_checks.py` | Its own workflow (`.github/workflows/site_checks.yml`), once a day: every sitemap page loads and has a title, description, heading and canonical link (and no stray noindex); robots.txt allows crawling; links on the hand-written pages work. Problems open one "Site checks" GitHub issue. |
| `edge_report.py` | Every update pass (~10 minutes, rewritten only when the numbers change): grades every recorded pick with a market price as a flat $1 bet for a fixed set of strategies (each list, NHL Value since the regular season, the Pick of the Day's Value Shot and Safe Pick from `botd.json`, what was losing) plus the team's private strategies, kept encrypted in `rules.enc` on the `team-data` branch and edited from the dashboard (`team/rules.js`), with a likely range and the last 7 days, into `team/edges.enc` for the team dashboard. |
| `parlay.py` | Every pass, team only: three a day from 11 AM ET (never sharing a player), 2-4 leg parlays from the NHL priced on Polymarket, that the model puts at 35-55%, one each paying 3-3.5x, 3.5-4x and 4-4.5x the stake, frozen once made and graded from its legs' picks, into `team/parlays.enc` (encrypted) for the dashboard's Model parlays (NHL) panel and the edge tracker. Separate NBA and NFL tracks run the same rules on those sports' picks, each with its own three a day, record, panel and edge-tracker row (`team/parlays_nba.enc`, `team/parlays_nfl.enc`); all three are in the dashboard's Parlays tab. A fourth track, Parlay of the Day (`team/parlay_potd.enc`, its own tab and edge-tracker row), makes one 2-4 leg parlay a day from any sport, paying 3x or more and over 50% by the model, with no NHL assists unders (NBA unders only when Polymarket sells them with $25+ offered, like every leg), and never a player from that day's 3 Picks of the Day (those come first). It's posted on Instagram as the series Parlay Payday (day 1: Oct 28, 2026): the tab shows a script to read on camera and a caption for each day. Never on the public site. In that panel, `team/parlaylive.js` follows today's legs live (each leg's number against its line, the game clock, whether the parlay is still alive) from ESPN's public box scores every 30 seconds; display only, the record stays parlay.py's grading. |
| `spreads.py` | Every pass, team only: a private test of full-game spreads on Polymarket US in every sport. Fits a team-strength model per sport on ESPN final scores (cached in `spread_scores.json`): margin ratings for the NBA and NFL, scoring rates for the NHL and MLB, calibrated on the previous season (`python spreads.py backtest` prints the check). From 11 AM ET it prices every line of each game's spread ladder and records the best side when the model is 5-15 points above a 35-65c price with $25+ offered (one a game, frozen once made), graded from the final score, into `team/spreads.enc` (encrypted) for the dashboard's Spreads tab and the edge tracker. Never on the public site. |
| `arbs.py` | Every pass: Polymarket US / Kalshi arbitrage. Each builder hands it the prices it already read from both exchanges (`arbs.note`, saved to `.arbs/`, not committed); it pairs the same player, stat, line and game, reads both live order books for each pair quoted under $1.00 after fees, and keeps the ones returning 1%+ after taker fees (Polymarket US 0.05, Kalshi 0.07 × p × (1 − p) a contract) with $25+ on each side at those prices. Writes `arbs.json` for the public **Arbitrage page** (`arbitrage.html`: the arbs now, the closest misses and the last 30 days); until Dec 3, 2026 it was the team dashboard's Arbitrage tab (`team/arbs.enc`, carried over and removed on the first run). While the page is open it re-checks the closest props (`watch`) every 20 seconds itself: Polymarket US directly and Kalshi through a small Cloudflare Worker (`relay/kalshi-relay.js`, set up per `relay/README.md`), with the same math as arbs.py. |
| `roi4.py` | Every pass, team only: the "4% return" track. Paper bets, sized in units, on the site's own recorded picks that could really be bought ($25+ offered, at the locked price): each day bets only the segments (each sport's Value, Top 25, or model 10+ points over the price) that have returned 4%+ over the last 42 days with the low end of their range above zero, one bet per player, stat and game, quarter Kelly on the segment's shrunk past return, capped per bet, game and day. Frozen once made, graded from the picks' results. The first run freezes a walk-forward backtest and a study of every other method tried (`roi4_study.py`) into `team/roi4.enc` (encrypted) for the dashboard's 4% return tab and the edge tracker. `python roi4.py backtest` and `python roi4_study.py` print them. Never on the public site. |
| `tpod.py` | Team only, run by `build_today.py`: 3 Picks of the Day for posting on TikTok, from the private methods in `rules.enc`, each judged by its record in the pick's own sport (30+ graded picks there and in profit; 35-75c, model 60%+ and 5+ points over the price, no news flag or price drop, three different games, at most two of one kind of bet, unless the only other choice for the slot is a fill-in); no parlay (dropped Oct 23, 2026). Frozen once made, graded like Pick of the Day, each with the reasons it's strong, a script to read on camera and a caption (neither names a method). Encrypted in `team/tpod.enc`; the dashboard's 3 Picks of the Day tab, where a Lock button (after filming) keeps that day's picks exactly as they are. |
| `update_pass.sh` | One update pass: every builder, the health check, commit + push. Only the NFL build is fatal. |
| `tests/` | Unit tests for the model, market parsing, grading, and a check that the JavaScript model matches the Python one. |
| `tune_trade.py` | Re-fits the trade hand-off (`TRADE_LAMBDA` in `build.py`) on every mid-season team change of the last seasons. |
| `tools/tune_context.py` | Re-fits the game-context adjustment strengths on the backtest. Run it when a season of new data has accumulated. |

## How the pipeline works

1. `build.py` downloads the last three seasons of weekly stats and snap counts, the
   schedule, the current season's injury reports and roster.
2. It builds `data.json`: per-player game logs (regular season + playoffs), current
   team from the roster, injury status, this week's games with kickoff and Vegas
   lines, and blended defense-vs-position ranks.
3. It grades any pending live picks whose game is final **and** whose box score is
   in the stats file.
4. It fetches this week's board from **Polymarket US** (since Oct 21, 2026, when the
   global Polymarket event list went away; the global list is only a fallback), prices
   every prop there (one request per game), models them, assigns the Top 25 Surest / Value
   tags, and upserts them into `picks.json` (a pick is refreshed on every run until
   kickoff, then frozen and graded). Picks are keyed by side, so the opposite side of
   a market is recorded too when it is a value candidate. The slate dates Sunday- and
   Monday-night games a day later than the schedule does, so the schedule date is
   tried first when building the Polymarket US slug.
5. It regenerates the walk-forward backtest, refuses to publish if the dataset
   shrank suspiciously, and writes `index.html`.

The workflow runs **daily at 09:00 UTC** (5 AM EDT / 4 AM EST) — it grades any
finished games, refreshes this week's pending picks, and freezes each pick at
kickoff. Run it any time from the Actions tab with "Run workflow".

## Running it yourself
```
python build.py                                  # rebuilds everything
python -m unittest discover -s tests -v          # unit tests
node tests/model_sync.mjs                        # JS model == Python model
python -m http.server 8000                       # then open http://localhost:8000
```
The board scan and the Past picks tab fetch `slate.json` / `picks.json`, so open
the site through a web server (or the hosted URL) rather than as a file. The
Polymarket API also has to be reachable from where you run the build; if it
isn't, the build keeps the previous `slate.json` and skips recording new live
picks but still updates stats, grades, and the backtest.

## Daily Discord / Telegram post (optional)
The update job can post once a day, after 11 AM ET: yesterday's Value spots results
(wins and losses) and today's best value, each linking straight to its prop. Add either or both as **Settings → Secrets and variables → Actions →
New repository secret**:
- **Discord:** in your server, *Server settings → Integrations → Webhooks → New
  webhook*, pick the channel, *Copy Webhook URL*, save it as `DISCORD_WEBHOOK_URL`.
- **Telegram:** message @BotFather, send `/newbot`, save the token as
  `TELEGRAM_BOT_TOKEN`. Add the bot to your channel as an admin, and save the
  channel's `@username` (or its numeric id) as `TELEGRAM_CHAT_ID`.

To test right away: **Actions → Update NFL data → Run workflow**, set *post* to `1`.
`python post_daily.py --dry-run` prints the message without sending it.

## Daily TikTok drafts (optional)
Every day after 11 AM ET, `.github/workflows/tiktok.yml` puts three short videos and one photo
carousel in the @propstreaklab TikTok inbox as drafts. Open TikTok, add a sound, paste the caption
from the team dashboard's Social tab and post. The videos follow the sports playing that day and
rotate between value spots, hit streaks and the season record, so every sport and kind of fan gets
a turn. TikTok holds about 5 drafts at a time, so post or delete each day's drafts the same day.

One-time setup (steps 1–3 were done on Oct 20, 2026):
1. developers.tiktok.com: organization **Prop Streak Lab**, app **Prop Streak Lab** (type Other) with
   **Login Kit** (redirect URI `https://propstreaklab.com/tiktok/callback.html`) and **Content Posting API**
   (Upload to TikTok only; Direct Post off). Scopes `user.info.basic` and `video.upload`.
2. propstreaklab.com is verified as a domain property by DNS: two `tiktok-developers-site-verification`
   TXT records on Namecheap, one for Production and one for the Sandbox. Leave them in place: TikTok pulls
   the carousel images from the verified domain.
3. The app runs from its Sandbox, **Daily drafts**, with @propstreaklab as the target user. Production
   needs TikTok's review, which asks for a screen recording of the flow working; until then the Sandbox
   works for our own account.
4. Save the **Sandbox's** Client key and Client secret as the repository secrets `TIKTOK_CLIENT_KEY` and
   `TIKTOK_CLIENT_SECRET`, run `python tiktok_auth.py` on your computer (it asks for the key and secret,
   hidden), and save the refresh token it prints as `TIKTOK_REFRESH_TOKEN`. It lasts a year; the dashboard
   says when to redo it. After switching to Production, redo this step with the Production key and secret.
5. Set the TikTok bio link to `https://propstreaklab.com/?utm_source=tiktok&utm_campaign=tiktok-bio`.

To test: **Actions → TikTok drafts → Run workflow** with *dry_run* `1` (draws everything, sends
nothing), then *force* `1`. `team/render.html` on the site previews every draft today's data could make.
TikTok limits gambling content, so a post may be age-restricted or kept off the For You feed.

## One-time GitHub setup
1. Create a **public** repository and upload everything in this folder, including
   the `.github/workflows/update.yml` file (create it via *Add file → Create new
   file* if the folder doesn't drag in).
2. **Settings → Pages**: deploy from branch `main`, folder `/ (root)`.
3. **Settings → Actions → General → Workflow permissions**: *Read and write*.
4. **Actions** tab → enable workflows → run "Update NFL data" once.

## Honest limits
- Backward-looking. The model knows the game log, the Vegas line, the opponent's
  defense, snap counts and the injury report, but not weather, a coaching change,
  or who else is out on the team. The backtest lines are self-seeded from history, so the
  edge the adjustments show there is larger than against a real market, which
  already prices the line and the matchup.
- Rookies and returning players appear in search right away but have no chance
  until their first box score.
- Polymarket's global book can differ from Polymarket US. Always check your price.
- Calibration is measured, not promised. Look at the Past picks tab before trusting
  a number.
- Research aid, **not betting advice**.
