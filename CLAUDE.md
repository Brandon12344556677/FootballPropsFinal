# Prop Streak Lab

Player-prop research site (NFL, NBA, NHL, MLB, soccer goals, plus tennis match markets) on GitHub Pages. A GitHub Action
rebuilds the data and pages every ~10 minutes and pushes straight to `main`.
README.md has the full feature tour; this file is the working rules.

## Layout

- `build.py` (NFL, the only fatal step), `build_nba.py`, `build_nhl.py`, `build_mlb.py`:
  download data, grade picks, price props off Polymarket/Kalshi, write the sport's
  JSON files and bake them into its page. Standard library only — don't add packages.
- `build_tennis.py` (since Nov 2, 2026): tennis, ATP and WTA singles. Neither exchange lists tennis player props, so it prices match
  markets: match winner (Polymarket US + Kalshi), set winner, exact score, game spread, total games (Kalshi). Elo per player
  (overall + per surface) over ESPN results cached in `tennis_results.json`, played out game by game for every scoreline
  (`HOLD`/`TAU`/`OVER_SHIFT` fit on 2026: `python build_tennis.py backtest`). Its `MODEL` block is Python only: the page shows the
  recorded chances and never recomputes them. Value = ATP match winners only, both players 30+ matches (WTA lost in a Kalshi price backtest, Nov 2, 2026), 30-80c, model 8-20 points over; Top 25 = up to 25 at 90%+ with a $25+ price (the NHL/MLB rule),
  any market. A retirement grades the match winner and voids the rest. `build_today.NOT_FEATURED` keeps tennis off every featured
  feed (home picks, Pick of the Day, 3 Picks, posts, parlays, pooled calibration) and `build_players.py`/`build_games.py` skip it,
  until it has a track record.
- `build_soccer.py` (since Dec 8, 2026): soccer, goal props only (the one soccer player prop either exchange lists: 1+/2+/3+ goals on
  Kalshi's seven league series and Polymarket US, opened ~1 hour before kickoff once lineups are out; both settle a non-starter at the
  last fair price, so only starters are priced and a non-starter's pick is void). Model `soccer_model.py` (Python only, nothing mirrored
  in the page) over ESPN match reports since Jul 2025 in `soccer_results/<YYYY-MM>.json` (`soccer_data.py`: each pass re-reads the last
  4 days and rewrites only those months; `python soccer_data.py backfill` once if the folder is missing). `soccer_backtest.py` (run by
  hand on Kalshi prices) found the market beats the model and only No on 3+ goals made money on both halves (+1.2%, 494 bets, Dec 8,
  2026): Value = No on 3+ goals with a 5c-or-tighter bid-ask and $25+; Top 25 = up to 25 at 90%+ with $25+, one side per player per
  match. Lock 30 minutes before kickoff, as every sport. Featured like the NFL/NBA/NHL/MLB since Dec 12, 2026 (out of
  `build_today.NOT_FEATURED`; was kept off every feed until then); no player or game pages (`build_players.NO_PAGES`: its data isn't that shape).
  Player tab (since Dec 12, 2026): search any player from the last year and check a line on goals, assists, shots, shots on
  target, saves, goals conceded, fouls, cards, offsides or minutes (past results only; ESPN has no passes per player), from
  `soccer_players.json` (`build_soccer.players_doc`, loaded when the tab opens). Matches carry those extra stats from stats
  version 2 (`soccer_data.STATS_V`); older ones are re-read `REFRESH_BUDGET` a run until all have them.
- `build_wnba.py` (since Dec 11, 2026): the WNBA, a copy of `build_nba.py` (same model, MODEL block mirrored in `wnba_template.html`,
  NBA Value/Top 25 rules) with Kalshi as the only price source: neither Polymarket nor Polymarket US lists WNBA props, so each
  Kalshi rung (KXWNBAPTS/REB/AST/3PT, in `kalshi.SERIES["wnba"]`) for a player on the slate becomes a pick (`kalshi_games` →
  `build_market_picks`), priced by `kalshi.apply`. Season May to October (season label = calendar year); Kalshi listed the
  2026 season from May 8 (backtest on those prices, Dec 12, 2026: the market beat the model and no rule made money in both halves of the season; the NBA rules are kept until the WNBA has a live record). Kept off every featured feed by `build_today.NOT_FEATURED`, like tennis, but it has player pages (`build_players.NO_PAGES`
  is tennis and soccer only) and is in the home page player search. `kalshi.parse` takes "structured" markets too (most of the
  2026 WNBA season) and records the bid-ask spread (`ks`, cents, on WNBA picks; private rules can filter on it: `smax`).
- Membership (since Dec 16, 2026; launch steps in `paywall/SETUP.md`): $9.99/month, 7 days free, Stripe (price in `wrangler.toml`).
  The site moves to a Cloudflare Worker with static assets (`worker/index.mjs` + `wrangler.toml`, not Pages: Pages' Git builds cap at 500 a month,
  the bot pushes ~4,300), sent by `paywall/deploy.sh` at the end of each pass (skipped until `CLOUDFLARE_API_TOKEN`/`CLOUDFLARE_ACCOUNT_ID` exist;
  never fails the pass; `.assetsignore` keeps the code unserved). The Worker runs `functions/_middleware.js` (written as Pages Functions, run
  unchanged by the Worker), which gates every request with `paywall/gate.mjs`: an **allow-list** of
  free paths (home, Record, Methodology, guides, legal, join, og/, p/, team/, tiktok/, assets, `botd.json`, `record.json`,
  `today_free.json`), everything else members only (a new file is paid by default; a free page must never need a paid file:
  `test_paywall.py`). Non-members asking for `/today.json` get `today_free.json` (`build_today.free_doc`: first 2 picks plus
  `locked` counts). Sign-in is an emailed one-time link (Resend), then an HMAC-signed cookie `psl_s` re-checked against KV every
  10 minutes; `functions/api/` has checkout, welcome, stripe-webhook, login, verify, portal, me. `PAYWALL` in `wrangler.toml`
  switches it on (`post_daily.paywall_on` reads it: the free posts become Pick of the Day plus a join link). The watchdog and
  site checks pass the gate with `WATCHDOG_TOKEN`. Tests: `node --test paywall/*.test.mjs` (also run on every PR that touches the membership code: `paywall_tests.yml`). The return from checkout (`/api/welcome`) signs in once, within a day. No npm packages in `functions/`.
- `build_today.py` → `today.json` (home feed) and `today_free.json` (its teaser for non-members), each sport's full picks history split into `<base>_part1..N.json` (`write_parts`, 12 MB a part: Cloudflare serves no file over 25 MiB, so the boards' Past tabs load the parts through `PS.loadPicksDoc` and `paywall/cf_build.sh`, run by deploy.sh, leaves the full `*_picks.json` out of the deploy; since Dec 16, 2026), runs `botd.py` → `botd.json` (Pick of the Day; called Bet of the Day before Oct 12, 2026).
- `build_record.py` → `record.html` + `record.json` (from `record_template.html`; since Nov 17, 2026): the public Record page, every list in
  every sport with units, 30-day figures, weekly units lines, calibration and model-vs-market, the lists that are up first ("What's winning", since Dec 8, 2026), then every list that is down ("What's losing").
  Reuses build_today's calibration/fair_weight and depth.real_price; tennis shown apart as a sport under test. Non-fatal step.
- `build_players.py` → `players/`, `build_games.py` → `games/` (one page per upcoming game), `best/` (today's best props
  per sport) and `p/` (link-preview pages for shared picks, kept 14 days after the game), `cards.py` (after build_games: the 1200x630
  link-preview cards, `og/<site|home|record|sport>.png` and a card per Value pick's share page `p/<sport>/<key>.png`, drawn by `og/draw.html`
  in headless Chrome, only when missing or changed, daily ones at most once a day; same copy rules as the ads), `health.py` → `health.json`,
  `post_daily.py` (Discord/Telegram, and the daily picks email via Buttondown: `BUTTONDOWN_API_KEY`, sign-up form on the
  home page shown once `NEWSLETTER` is set in index.html; paused Dec 1-11, 2026, back since the LLC was approved; every
  email carries the LLC's postal address, set in Buttondown, as CAN-SPAM requires), `watchdog.py` (own workflow, started by every update run, so about every 20 min, with a 30-min schedule as backup: checks the live site and keeps one
  "Site watchdog" GitHub issue open while something is broken, and restarts the update chain when no update run has started in 30+ minutes (`restart_chain`, via `start_run.py`); the team dashboard reads it). `build_today.py` also writes `search.json` (home page player search).
- `edge_report.py` → `team/edges.enc` (every pass: which strategies make money, encrypted like the stats);
  `site_checks.py` (own daily workflow: search basics, keeps a "Site checks" GitHub issue).
  Polymarket and Kalshi links are plain links (no referral codes) since Oct 13, 2026, except the home page's
  "Get $25 free on Polymarket" box (button and QR code) (`polymarket-qr.svg`, hand-made, no outside service) to polymarket.us/join/propstreaklab
  (Nov 30, 2026, disclosed beside it and in terms.html section 3) and the "Join our squad" box beside it with its own button and QR code (`polymarket-squad-qr.svg`; Dec 1, 2026), one referral disclosure under both.
  The social links (Instagram, TikTok, X) sit under the home page's headline since Dec 1, 2026 (were in the footer).
  `dashboard_check.py` (in watchdog.yml, with each watchdog check: the team dashboard's page, encrypted numbers, edge tracker; "Team dashboard" issue).
  Private edge-tracker strategies live encrypted in `rules.enc` on `team-data` (the dashboard's Secret methods tab, `team/rules.js`; `team/methodtoday.js` lists today's picks that fit each one, followed live through `parlaylive.js`; the rules and each one's record from the edge tracker on every past pick that fits, with its record since the day it was added shown apart; read by `edge_report.py` load_private and rule_test, which also filter on list, model edge, positions, a price drop since the first price, and a start day); never put them back in the public code.
  `parlay.py` → `team/parlays.enc` (team only, never public): three parlays a day from 11 AM ET (no shared players; legs only from `TEST_PARLAY_SPORTS`, NHL only for now; Polymarket prices only; only prop types Polymarket US lets you parlay, read live by `combos.py`: no NHL assists), each 35-55% by the model, one per payout band (3-3.5x, 3.5-4x, 4-4.5x),
  plus separate NBA and NFL tracks with the same rules, each with its own three a day and record (`team/parlays_nba.enc`, `team/parlays_nfl.enc`) (all three in the dashboard's Parlays tab, with a summary of every set and each payout band; each set also has its own edge-tracker row),
  plus Parlay of the Day (`team/parlay_potd.enc`, the dashboard's Parlay of the Day tab and its own edge-tracker row): one a day from any sport, same legs, timing and grading, paying 3x+ and over 50% by the model, never an NHL assists under (`POTD_RULES`; NBA unders allowed again since Oct 28, 2026, with a tradable Polymarket price and $25+ like every leg), posted on Instagram as the series Parlay Payday (day 1 Oct 28, 2026, earlier days dropped; the tab shows `payday_script`'s script and caption), never a player from that day's 3 Picks of the Day (they come first: `tpod_players`; `tpod.py` skips the parlay's players too), with a Lock button like 3 Picks of the Day's (`potd_locks.enc` on team-data, read by `parlay.load_locks`: a locked day is never remade, filled or closed, and a changed parlay is put back before its games start),
  frozen once made, graded from the legs' picks; the edge tracker's "parlays" row and the dashboard's Model parlays panel read it; `team/parlaylive.js` tracks today's legs live in that panel from ESPN box scores (browser-side, display only).
  `spreads.py` → `team/spreads.enc` (team only, encrypted): a private test of full-game spreads on Polymarket US in every sport. A
  team-strength model per sport (margin ratings for NBA/NFL, scoring rates for NHL/MLB, calibrated on the previous season:
  `python spreads.py backtest`) fit on ESPN final scores cached in `spread_scores.json`; a pick when the model is 5-15 points above
  a 35-65c price with $25+ offered, one a game, frozen, graded from the final; the dashboard's Spreads tab and the edge tracker's spreads rows; `team/spreadlive.js`
  shows today's picks' live ESPN scores and whether each is covering in that tab (browser-side, display only).
  `arbs.py` → `arbs.json` (public since Dec 3, 2026; before, the dashboard's encrypted `team/arbs.enc`, read once to carry its log over, then deleted): Polymarket US / Kalshi arbitrage on player props. The NFL/NBA/NHL/MLB builders
  pass the prices they already read to `arbs.note` (both sides, paired on player, stat, exact line and game date; saved to `.arbs/`, gitignored),
  then `arbs.py` reads both live books of each pair quoted under $1.00 and keeps those returning 1%+ after taker fees (`FEE`: Polymarket US 0.05,
  Kalshi 0.07 × p × (1 − p)) with $25+ a side at those prices; the public Arbitrage page `arbitrage.html` (hand-written, draws arbs.json; linked in every footer, in the sitemap). Live check (Dec 4, 2026): arbs.json's `watch` (the `WATCH` props closest to an arb) are re-read by the page every 20 seconds while it's on screen (pauses after 10 minutes): Polymarket US directly, Kalshi through the Cloudflare Worker in `relay/` (Kalshi's API has no CORS; `KALSHI_RELAY` in arbitrage.html, empty = off), with arbs.py's fill/fee math ported to JS (keep the two the same; privacy.html names Cloudflare). The page shows a Live / Not live badge; `watchdog.py` check_arbs flags a stale arbs.json (`checked`, stamped every pass) or a relay that doesn't answer, is over its daily limit or drops the CORS header ("arbs" in the watchdog issue). Not a list of picks, so not in the edge tracker.
  `roi4.py` → `team/roi4.enc` (team only, encrypted; since Nov 17, 2026): the "4% return" track, paper bets sized in units on recorded
  picks bought at the 11 AM ET price (the owner buys at 11 AM: `record_p11` keeps each day's price at the first pass from 11 AM in `state["p11"]`; the lock price where there is none, as prices barely move after 11 AM; never `px0`, which was often far below anything buyable) with $25+ offered. Every bet is priced on Polymarket US only (its price `pp`, $25+ offered there, the whole stake within 2c), and fees are taken out of every bet and of the returns segments are judged on (`FEE`: Polymarket's 0.11 app taker fee, as the track is a paper proof of concept that assumes buying at the posted price; 0 once real limit orders are placed and marked Filled; the public site stays before fees; since Nov 30, 2026). Each day's plan (frozen at the day's first run) bets only the menu segments
  (NFL, NBA and MLB: each one's Value, Top 25, model 10+ points over; NHL and tennis out since Nov 30, 2026, `RULE_SPORTS`) with 300+ graded picks on 6+ days in the last 42 returning 4%+, bootstrap low end
  above zero; one bet per player, stat and game; quarter Kelly on the segment's shrunk return, 0.10-1u, 5u a game, 10u a day ($1,000 of the $5,000 bank; 25u before Dec 1, 2026). Frozen,
  graded from the picks; the first run freezes a walk-forward backtest and `roi4_study.py`'s study of every other method into the file
  (results stay encrypted: never put them in public code, the README or a PR). Dashboard tab 4% return; edge tracker row "roi4".
  The target is a 4%+ ROI each month, units won ÷ units bet that month (`MONTH_TARGET`; since Nov 23, 2026; was the bank up 4% a month, and before that 4% a day, dropped as unreachable), on paper until `REVIEW_ON`
  (Feb 15, 2027, the end of the NFL season), when the live months are judged; the tab shows each month and a seeded outlook.
  Posted picks (`post`, `state["posted"]`): the same plan posted from 11 AM ET at the Polymarket US price ($25+ offered there, game
  30+ minutes away, Polymarket event link from the sport files' "links", NFL kickoff from slate.json), frozen, graded at that price:
  what the team buys by hand, its own record and edge-tracker row "roi4-posted". Each posted card gives the order (a limit buy 1¢ under the posted price, shares for its stake: no taker fee); the Filled / Not filled buttons (Nov 30, 2026) were dropped the same day, as the two $5,000 records cover both ways of buying. Two pick sets (Nov 30, 2026): the posted picks (`plans`, judged with the taker fee) and the limit-order picks (`plans_lim`/`posted_lim`: the same rule judged without fees, posted at the same price; edge-tracker row "roi4-limit"). `watch_fills` checks every new limit-order pick on paper at each pass until 30 minutes before its start: would a full-size limit buy 1¢ under the posted price have filled (Polymarket's price at or under the limit with the whole stake offered)? Filled ones make `state["limit"]` (`limit_bets`: at the limit, no fee; its own $5,000 bank), the tab's second full section, "The $5,000 month: only limit orders" (the first: "buying at the posted price"; both drawn by `drawBank`). `dad_bank` (since Nov 30, 2026): the posted picks bought with a real bankroll, $5,000 at the start of each month
  (`START_USD`, no money added, the profit kept), `UNIT_USD` a unit in posted order, a pick skipped when the cash isn't free (open bets tie it up);
  the tab's "The $5,000 month". The at-lock bets (at the lock price) are kept
  only as a comparison under More detail. `season` = the backtest until the posted picks began, then the posted picks. The tab's headline (tiles, month table, Past picks) is `dad_bank_all`: those same bets through the $5,000-a-month bank, skipped bets marked (since Nov 30, 2026).
  Depth (since Nov 27, 2026): every bet, at-lock or posted, needs its whole stake in dollars offered within 2c on its exchange
  (`UNIT_USD` = $100 a unit, the owner's size; `deep_enough`). Older bets that broke it are kept, marked "thin" (`mark_thin`) and
  left out of every record and the edge tracker; `BACKTEST_V` bumps replay the frozen backtest once under a changed rule.
  `tpod.py` → `team/tpod.enc` (team only, encrypted; build_today.py runs it after Pick of the Day): 3 Picks of the Day for TikTok from the
  private methods (rules.enc), each judged by its record in the pick's sport (30+ picks there, in profit): 35-75c on Polymarket with $25+ offered on that side (NBA unders were not tradable there Oct 22-28, 2026), model 60%+ and 5+ points over the price, no news flag or price drop, three games, at most two of a kind unless a third proven pick would otherwise lose its slot to a fill-in;
  no parlay (the fun parlay was dropped Oct 23, 2026; older days keep theirs in the file, unread). Frozen once made, graded like Pick of the Day; a script and caption that never name a method. After filming, the tab's Lock button saves the day's picks to `tpod_locks.enc` on `team-data` (needs a GitHub token, as in Expenses); `tpod.load_locks` reads it through the API each run, and a locked day is never remade or filled (picks changed after filming are put back). Dashboard tab 3 Picks of the Day (each pick shows how to say the player's name: `team/pronounce.js`, from Wikipedia in the browser, with a Hear it voice; today's picks followed live through `parlaylive.js`).
  A pending pick whose Polymarket US market is no longer listed loses its Polymarket price (`depth.drop_vanished`; the builders record every listed prop per game).
  A Polymarket US side marked not tradable (every NBA player prop's under, Oct 22-28, 2026) gets no Polymarket price (`depth.tradable_sides`/`side_ok`).
  `depth.guard` holds a 30c+ price jump until a second run confirms it (the `pj` pick column).
  Polymarket US prices (NBA/NHL/MLB, since Dec 4, 2026): every listed prop is priced from the event listing's best quotes
  (`depth.pmus_quote`); a full order book (the dollars offered, for the $25 rule) is read only for props with a pending pick
  (`pending_keys`, so picks load before the fetch), plus `depth.verify` for list candidates. One book per prop was over half of each pass.
- `model_rules.py` → `team/model_rules.enc` (team only, encrypted; every pass, after edge_report; since Dec 4, 2026): the dashboard's Rules tab.
  Each sport's steps from game log to chance and the list rules, with every weight imported from the builders (MODEL, CTX, CAL, BW_FLOOR,
  NMU/TRADE_LAMBDA, ELO/HOLD/TAU, VALUE_*, botd.RULES, depth...), never retyped: a new factor or list rule also gets a line in its sport's
  block there (`test_model_rules.py`). Plus the weight review, `rules_review.py` (once per ET day): the current model version's graded
  live picks at their lock price (depth.real_price), the first 60% of game days fit and the rest test; it checks calibration (stretch),
  the fair-chance blend, the recorded context scale (`adj`), effective games, and the lists (and a few candidate list rules), and only
  calls a change when the earlier days' fit also wins on the later days. Hand-run backtests (`HAND_CHECKS`) and the recommended changes
  (`RECOMMEND`) are dated constants there. Nothing from rules.enc or the 4% track's study goes in it.
- `team_stats.py` → `team/stats.enc`: GoatCounter visitor totals (and traffic spikes; ranges today, yesterday, 7/30/90 days and, since Dec 1, 2026,
  all time from the first visit, `dall`, the dashboard's All time button), encrypted with the
  `TEAM_DASH_PASSWORD` secret, for the password-protected team dashboard `team/index.html`
  (hand-written, noindex, not in the sitemap). Totals only — no IPs or per-visitor data.
  The dashboard is split into tabs (Overview, Audience, Picks & edges, 4% return, Rules, Social, Sponsors, Affiliates, Expenses: each panel has
  `data-view`). Sign-ups, Parlays, Parlay of the Day and 3 Picks of the Day were removed Dec 1, 2026 (Sign-ups' tracked links, clicks and link builder
  moved to Audience; its email panel went with the newsletter). parlay.py and tpod.py still run and feed the edge tracker; their tabs are gone. Spreads and Secret methods were removed the same day: spreads.py still
  runs, and the private strategies in rules.enc are still graded (their own "Private methods" table under the edge tracker in Picks & edges since Dec 12, 2026) but can no longer be edited on the dashboard (rules.js,
  methodtoday.js and spreadlive.js are no longer loaded). `app.js` feeds it anonymous GoatCounter events, `time/<range>`, `click/<what>/<page>`, `view/<n>`, `visitor/new|returning`
  (the visitor's n-th page today: page views and unique visitors) and `ref/<code>/visit|new`; their labels are mirrored in `team_stats.py`
  (TIME_RANGES, CLICK_RE, VIEW_RE, REF_RE) and `team/index.html`. `view/<n>` and `ref/` are disclosed in privacy.html and cookies.html.
- Affiliate program (private: no public page; the team recruits affiliates and they sign an agreement): links are `/?ref=<code>`. `app.js` sends `ref/<code>/visit` on
  arrival and `ref/<code>/new` once a never-seen browser has had the site on screen 20 seconds; every affiliate arrival also sends `ref/<code>/stay/<mark>` as the visit passes each time mark (STAY_MARKS in `team_stats.py`; the tab's
  tracking table shows average time on site); affiliates are paid $0.20 per
  `new`, every 2 weeks, $10 minimum (rolls over), $50 cap, 15 a week to avoid a warning. The dashboard's Affiliates tab
  (`AFF_*` constants) does the math, keeps the team's affiliate list (code, name, email, phone, warnings sent) in
  `affiliates.enc` on the `team-data` branch via `expenses.js`'s `window.psaTeamData`, and flags last week's under-15s
  with the warning email. Keep the dashboard constants, the warning email text and the signed agreement in sync.
- `team/ads.js`: the dashboard's Meta ads panel. Draws feed and story ads on a canvas from the public `today.json`
  (`calib`, `record`, `picks`, `streaks`) and writes the Ads Manager text; `team/ads/` holds the example PNGs.
  Its Video size hands off to `team/ads_video.js`: each ad kind's `script()` is what the owner films, and the 15s Reel
  (their clip, the story image, an optional screen recording, captions, end card) is recorded in the browser. Clips are never uploaded.
  Ad copy avoids "bet", "lock" and exchange names and carries an 18+ line (Meta restricts gambling ads).
- `tiktok_post.py` (own workflow, `tiktok.yml`, daily after 11 ET): three short videos and one photo carousel, uploaded to the
  TikTok inbox as drafts (the owner adds a sound and posts). `plan_day()` picks the videos from the sports playing today,
  rotating sport × angle (value gap, hit streak, season record); `team/render.html` draws them in headless Chrome with
  ads.js's cards (same copy rules), ffmpeg makes the slideshows. Carousel JPEGs are committed to `tiktok/<day>/` because
  TikTok pulls photos from our verified URL prefix; `tiktok/posted.json` feeds the dashboard's Social tab.
  `tiktok_auth.py` + `tiktok/callback.html`: the one-time sign-in that gives the `TIKTOK_REFRESH_TOKEN` secret.
- Shared helpers: `news.py`, `holds.py`, `kalshi.py`, `depth.py`.
- `splits.py` (since Dec 11, 2026; display only, never the model or a list): `mates` (each team's key players this season and the team games each one missed: the NBA/NHL Matchup panel's "With / without a teammate") and `defPos` (stats allowed to guards/forwards/centers, NHL forwards/defensemen, ranked: its "By position" line) in nba.json/nhl.json. The model's defense factor still reads the whole-team `defense`.
- `update_pass.sh` is one full pass; `.github/workflows/update.yml` runs it twice per run, and each run starts
  the next one when it ends (the 20-minute schedule is only a backup: GitHub's scheduler stalls). `start_run.py` starts the
  next run and the watchdog check and confirms each one really started (a request GitHub accepts can still end in "startup_failure"), asking again if not.
- `app.js` / `app.css`: shared look and behavior for every page. Sport pages have a Simple (default) and a Pro view:
  `<html data-view>`, chosen in the 18+ check (one pop-up; Simple pre-selected) or with the header toggle. Anything new that only a regular needs
  (extra numbers, sort/filter controls, long notes) goes in Pro: class `pro-only`, or a rule in the Simple/Pro block of `app.css`.
  Every sport page has the same top: the Value record banner (`PS.valueBanner`, in `#valueweekbar`) and the games strip
  (`PS.gameStrip`, in `#gamestrip`, setting the filter bar's game); each template only passes its own record, rule text and games.
  A new piece that every board shows belongs in app.js/app.css the same way, not copied into each template.
  "Live now" (`PSLive.liveBoard`, since Dec 3, 2026) is one of these: the home page and the NFL/NBA/NHL/MLB pages follow today's listed
  picks and tracked bets through started games from ESPN box scores in the browser (NFL reads slate.json's locked picks; tennis has none).
  Time per visit: app.js sends `visit/start` and `visit/<mark>` (30s to 20m on screen across a tab's pages, sessionStorage only);
  `team_stats.py` VISIT_MARKS mirrors the marks for the dashboard's Audience tab; privacy.html and cookies.html disclose it.

## Generated files — never edit by hand

The bot overwrites these on every pass, so hand edits are lost and cause merge conflicts:

- `nfl.html` ← `template.html`; `nba.html` ← `nba_template.html`; `nhl.html` ← `nhl_template.html`;
  `mlb.html` ← `mlb_template.html`; `wnba.html` ← `wnba_template.html`; `tennis.html` ← `tennis_template.html`; `soccer.html` ← `soccer_template.html`; `record.html` ← `record_template.html`. Edit the template (and the builder), never the output page.
- `data.json`, `slate.json`, `picks.json`, `weekly.json`, `*_picks.json`, `*_stats.json`,
  `nba.json`, `wnba.json`, `nhl.json`, `mlb.json`, `tennis.json`, `tennis_results.json`, `soccer.json`, `soccer_results/`, `soccer_players.json`, `record.json`, `today.json`, `today_free.json`, `botd.json`, `health.json`, `top_cache.json`,
  `sitemap.xml`, `robots.txt`, `players/`, `games/`, `best/`, `p/`, `team/stats.enc`, `team/edges.enc`, `team/parlays.enc`, `team/parlays_nba.enc`, `team/parlays_nfl.enc`, `team/parlay_potd.enc`, `team/spreads.enc`, `arbs.json`, `team/tpod.enc`, `team/roi4.enc`, `team/model_rules.enc`, `spread_scores.json`, `fast_hist.json`, `*_picks_recent.json`, `picks_part*.json`, `*_picks_part*.json`, `search.json`,
  `tiktok/<day>/` and `tiktok/posted.json` (the TikTok workflow; `tiktok/callback.html` is hand-written),
  `og/*.png`, `og/state.json` and `p/<sport>/*.png` (cards.py; `og/draw.html` is hand-written).

`index.html` (home page), `methodology.html`, `guides/`, and the legal pages are hand-written and safe to edit.

## Rules that bite

- **The model is mirrored.** The block marked `MODEL` in each builder is copied line-for-line
  into its template's `// ==== MODEL` block. Change both together. `model_sync.mjs` checks the NFL pair.
- **Cache-busting.** When you change `app.js` or `app.css`, bump the `?v=YYYYMMDDx` query on every
  page and template that loads them (`index.html`, all `*_template.html`/`template.html`, the
  hand-written pages), or browsers keep the old file.
- **The service worker pins app.js/app.css.** `sw.js` precaches `app.js`/`app.css` at their `?v=`: bump its `SHELL`
  line (and `VERSION`, kept equal to the app.js version) with every cache-bust, or `test_sw.py` fails. Pages and `.json`
  stay network-first (a saved copy only when the network fails); never make them cache-first, and keep `/team/` out.
- **Keep the public explanation in sync.** A change to a rule users see (list cutoffs, lock
  times, Bet of the Day windows, grading) also updates `methodology.html` and any on-page note
  in `app.js`/the templates, and the README if it describes it.
- **One set of design tokens.** Colors, text sizes, corners and the tap size live in app.css's `:root` (`--ps-*`); page CSS uses
  `var(--ps-...)`, never the hex, and translucent brand colors are `rgba(var(--ps-green-rgb),.14)`. The pages' short names
  (`--bg`, `--green`, `--accent`...) are aliases of the tokens. A seasonal theme overrides tokens only (christmas.css's
  `html.christmas{...}` block; Nov 27 - Dec 31, 2026, after thanksgiving.css). Nothing smaller than 12px; on touch screens every control gets 44px (the `pointer:coarse`
  block at the end of app.css). Changing christmas.js/.css also bumps their `?v=` on every page (and in build_players.py, which the game, best and player pages use).
- **A page's script must parse.** One `//` comment that swallowed a closing brace took the whole tennis page down for 5 days (Nov 11-16, 2026).
  After the last edit to any template or app.js, load the built page in a browser and check the console; the watchdog renders every sport page.
- **The edge tracker follows every list change.** Adding, removing or changing a list, a list rule or what gets
  recommended (Value, Top 25, Pick of the Day, a new sport) also updates `edge_report.py` STRATEGIES in
  the same PR, so the team dashboard's edge tracker shows it. The owner treats it as the most important number.
- **Never rewrite recorded picks** (past entries in the picks files or `botd.json`) except
  through a builder's grading/void logic. The track record is the product.
- **Non-NFL steps must not break the deploy.** Only `build.py` may exit non-zero in `update_pass.sh`.

## Tests

```
python -m unittest discover -p "test_*.py"   # also writes model_cases.json
node model_sync.mjs                          # JS model in template.html == Python model
node --test paywall/*.test.mjs                         # the membership gate (functions/, paywall/gate.mjs)
python -m http.server 8000                   # preview; pages fetch JSON, so don't open as files
```

Add or update a `test_*.py` case for any change to model, grading, locking, or list rules.

## Workflow

- Work on a branch and open a PR into `main`. `main` is protected: every PR needs
  Brandon's approval (`.github/CODEOWNERS`), and direct pushes are refused except for the
  update bot, which pushes with the `DEPLOY_KEY` deploy key.
- Before pushing, `git pull --rebase origin main` — `main` gets an "Auto-update data" commit
  every ~10 minutes. Don't commit regenerated data files in a PR.
- PR titles describe the user-visible change in plain words, with specifics
  (e.g. "Lock picks 30 minutes before the start (was 20)"). The body says what changed
  where and how it was tested.
