#!/usr/bin/env python3
"""
team/model_rules.enc: the team dashboard's Rules tab. How every pick's chance is worked out, sport by sport,
what each factor weighs, the list rules on top, and the weight review (rules_review.py) of those weights
against the graded record.

Every number here is read from the builders' own constants (imported, never retyped), so the tab follows the
code: change a weight in a builder and the tab shows it on the next pass. The wording around the numbers lives
here; when a builder gains or drops a factor, update its section below (test_model_rules.py checks that each
number shown matches its constant).

Encrypted like team/stats.enc (team_stats.encrypt, TEAM_DASH_PASSWORD). The file is only rewritten when its
content changes; the review is recomputed once per ET day (it reads every graded pick, about 15 seconds).
Never put the private strategies (rules.enc on team-data) or the 4% track's study in here.
Standard library only.
"""
import datetime, json, os, sys

import botd
import build as nfl
import build_mlb as mlb
import build_nba as nba
import build_nhl as nhl
import build_tennis as tennis
import build_today
import depth
import news
import rules_review
import team_stats

OUT = os.path.join("team", "model_rules.enc")
CAL_T_FILES = {"nfl": "data.json", "nba": "nba.json", "nhl": "nhl.json", "mlb": "mlb.json"}
STAT_NAMES = {
    "nfl": {"pass_yds": "passing yards", "pass_td": "passing TDs", "pass_att": "pass attempts", "pass_cmp": "completions",
            "pass_int": "interceptions", "rush_att": "carries", "rush_yds": "rushing yards", "rush_td": "rushing TDs",
            "rec": "catches", "tgt": "targets", "rec_yds": "receiving yards", "rec_td": "receiving TDs",
            "rush_rec_yds": "rush + rec yards", "pass_rush_yds": "pass + rush yards", "scrim_td": "anytime TD"},
    "nba": {"pts": "points", "reb": "rebounds", "ast": "assists", "tpm": "threes", "stl": "steals", "blk": "blocks",
            "to": "turnovers", "min": "minutes", "fgm": "FG made", "fga": "FG attempts", "ftm": "FT made",
            "fta": "FT attempts", "pra": "pts + reb + ast", "pr": "pts + reb", "pa": "pts + ast", "ra": "reb + ast"},
    "nhl": {"pts": "points", "g": "goals", "a": "assists", "sog": "shots", "blk": "blocked shots", "hit": "hits",
            "sv": "saves", "toi": "time on ice", "ppp": "power-play points"},
    "mlb": {"h": "hits", "tb": "total bases", "hrr": "hits + runs + RBIs", "r": "runs", "rbi": "RBIs", "hr": "home runs",
            "sb": "steals", "bb": "walks", "so": "strikeouts (batter)", "k": "strikeouts (pitcher)", "outs": "outs recorded",
            "ha": "hits allowed", "er": "earned runs", "pbb": "walks allowed"},
}


# ---------------------------------------------------------------------------
# small formatters: every number on the tab goes through one of these
def pct(x, d=0):
    return f"{x * 100:.{d}f}%"


def cents(x):
    return f"{round(x * 100)}c"


def pts(x):
    """A gap between the model's chance and the price, in percentage points."""
    return f"{x * 100:g} points"


def num(x):
    return f"{x:g}"


def move(ratio, power):
    """What a factor at `ratio` (e.g. 1.10 = 10% above usual) does to the player's numbers at strength `power`."""
    v = ratio ** power - 1
    return ("+" if v >= 0 else "-") + f"{abs(v) * 100:.1f}%"


def recent_share(half_life, max_games, last=10):
    """Share of the weight the newest `last` games carry, of up to max_games weighted 0.5 ** (age / half_life)."""
    w = [0.5 ** (i / half_life) for i in range(int(max_games))]
    return sum(w[:last]) / sum(w)


def step(title, text, weights=None, note=None):
    out = {"t": title, "d": text, "w": [[str(a), str(b)] for a, b in (weights or [])]}
    if note:
        out["n"] = note
    return out


def stat_name(sport, k):
    return STAT_NAMES.get(sport, {}).get(k, k)


def cal_rows(sport, cal):
    """Per-stat calibration (a, b) as readable rows: b < 1 tempers the chance, b > 1 sharpens it; a < 0 moves it toward the under."""
    return [[stat_name(sport, k), f"a {a:+.3f}, b {b:.3f}"] for k, (a, b) in sorted(cal.items())]


def floor_rows(sport, floors):
    return [[stat_name(sport, k), num(v)] for k, v in floors.items()]


def memory(mdl, label="Every stat"):
    hl, mg = mdl["halfLife"], mdl["maxGames"]
    return step(
        "1. The player's games, newest counting most",
        f"Takes the player's last {mg:g} games. Each game's weight halves every {hl:g} games back, so the newest 10 games "
        f"carry {pct(recent_share(hl, mg))} of the weight.",
        [[f"{label}: games used", num(mg)], [f"{label}: half-life", f"{hl:g} games"],
         ["Newest 10 games' share", pct(recent_share(hl, mg))]])


def smoothing(mdl, floors_rows, kind_text):
    return step(
        "Smoothing the spread of results",
        f"The weighted games are smoothed into a curve (a Gaussian kernel, width {num(mdl['bwConst'])} x spread x "
        f"effective games ^ -0.2) so a line between two past results still gets a sensible chance. The width never goes "
        f"below a floor {kind_text}, so a run of identical games still leaves room for a different one. The chance of "
        f"the over and the under is read off that curve (a push on a whole-number line is set aside).",
        [["Width constant", num(mdl["bwConst"])]] + floors_rows)


def shrink(mdl):
    k = mdl["priorK"]
    return step(
        "Pull toward 50% for small samples",
        f"The chance is pulled toward 50% as if {num(k)} extra game(s) had split evenly. With 5 effective games a 90% "
        f"read becomes {pct((5 * 0.9 + k * 0.5) / (5 + k), 1)}; with 30 it stays {pct((30 * 0.9 + k * 0.5) / (30 + k), 1)}. "
        f"Effective games (neff) count recent games more, so 30 games at this half-life are worth fewer than 30.",
        [["Pseudo-games at 50%", num(k)]])


def calib(sport, cal, extra=""):
    return step(
        "Per-stat calibration",
        "Fitted on a walk-forward backtest (each game predicted from earlier games only), scored on one half of the "
        "data and kept only where it helped both halves. The chance's log-odds become a + b x log-odds: b under 1 "
        "tempers an overconfident stat, b over 1 sharpens it, a below 0 corrects a lean toward the over. Stats not "
        "listed are left as they are." + extra,
        cal_rows(sport, cal))


def cap(pmax, z=None):
    w = [["Highest chance shown or used", pct(pmax)], ["Lowest", pct(1 - pmax)]]
    if z:
        w.append(["Range shown on the page", "80% interval (z " + num(z) + ")"])
    return step("Cap", f"No chance goes above {pct(pmax)} or below {pct(1 - pmax)}: nothing is certain.", w)


def page_temp(sport, cal_t, mv):
    t = cal_t.get(sport)
    if t is None:
        return None
    return step(
        "Temperature on the page (display only)",
        f"Each run fits one temperature T on this sport's graded picks from model version {mv} (log loss, with a pull "
        f"toward T = 1; needs 400 graded picks). The page shows sigmoid(log-odds / T): T over 1 softens the chances, "
        f"under 1 sharpens them. It is not applied to the recorded chance, so the lists, the edge and the record "
        f"all use the chance before it.",
        [["T now", f"{t:.2f}"], ["A recorded 80% shows as", pct(rules_review.sig(rules_review.logit(0.8) / t), 1)]])


def lock_step(lock_min):
    return step("Lock", f"{lock_min} minutes before the start (the site updates about every 10 minutes, so 20-{lock_min} "
                "minutes before) a pick's chance, price and lists freeze as published. That price is the one its "
                "record is judged at. No new picks are made for a locked game.",
                [["Lock before the start", f"{lock_min} min"]])


def depth_step():
    return step("Price and $25 depth",
                f"A pick's price is the cheaper of Polymarket US and Kalshi that has ${depth.MIN_USD:g}+ offered within "
                f"{cents(depth.WITHIN)} of it (a tie stays on Polymarket). With neither, it keeps the cheaper price but is "
                "marked thin and can't make Top 25 or Value.",
                [["Dollars offered", f"${depth.MIN_USD:g}+"], ["Within", cents(depth.WITHIN)]])


# ---------------------------------------------------------------------------
def nfl_block(cal_t):
    m, c = nfl.MODEL, nfl.CTX
    fams = ("pass", "rush", "rec")
    ctx_w = []
    for f in fams:
        ctx_w += [[f"{f}: team points strength", f"{num(c['betaPts'][f])} (10% more points: {move(1.1, c['betaPts'][f])})"],
                  [f"{f}: spread strength", num(c["betaSpr"][f]) + (" (off)" if not c["betaSpr"][f] else "")],
                  [f"{f}: opponent defense strength", f"{num(c['gamma'][f])} (defense allowing 10% more: {move(1.1, c['gamma'][f])})"]]
    ctx_w += [["Snap-share strength", f"{num(c['usage'])} (snaps up 20%: {move(1.2, c['usage'])})"],
              ["Scale kept between", f"{num(c['clampLo'])} and {num(c['clampHi'])}"],
              ["Last season's defense counts as", f"{num(nfl.DEF_PRIOR_GAMES)} games"]]
    steps = [
        memory(m),
        step("2. This game's context",
             "Every past game is scaled by one factor for this game: (this game's implied team points / the player's "
             "usual) ^ points strength x exp(spread strength x spread swing in TDs) x (what the opponent allows per game / "
             "league average) ^ defense strength, then x (recent snap share / usual) ^ snap strength. Implied points come "
             "from the Vegas total and spread. For non-passing stats each past game is first put on the recent snap share "
             "(so a player back from injury on a snap count isn't cut twice). Strengths fitted by tune_context.py on "
             "held-out weeks.", ctx_w),
        step("3. Injuries: next man up",
             "When a back or receiver is out, each teammate's past games are rebuilt as if he had sat them: a share of his "
             "carries or targets goes to his real backups (players with a real role), at their own per-carry or per-target "
             "rates pulled toward their position's. Fitted by tune_injury.py.",
             [["Carries handed on (backs)", pct(nfl.NMU_LAMBDA["rush"])], ["Targets handed on (receivers)", pct(nfl.NMU_LAMBDA["rec"]) + (" (off: targets scatter)" if not nfl.NMU_LAMBDA["rec"] else "")],
              ["Weight of each game he already missed", num(nfl.NMU_EMP)], ["Missed games counted, at most", num(nfl.NMU_EMP_GAMES)],
              ["Position average mixed into rates", f"{num(nfl.NMU_EFF_K)} carries/targets"], ["An heir needs", f"{pct(nfl.NMU_MIN_SHARE)} of his group's work"]]),
        step("4. Trades: the hand-off",
             "A player now on another team is gone from his old team for good, so his old teammates' games are rebuilt "
             "without him (no 'newly out' limit), and he is projected from his own log with his new team's game. Fitted "
             "by tune_trade.py.",
             [[f"Share of his {f} work handed on", pct(v)] for f, v in nfl.TRADE_LAMBDA.items()]),
        smoothing(m, [["Floor: counts", num(m["bwFloorCount"])], ["Floor: yards", num(m["bwFloorYards"])],
                      ["Floor: rec / rush / anytime TDs", num(m["bwFloorTd"])]], "(one for counts, one for yards, one for touchdowns)"),
        shrink(m),
        calib("nfl", nfl.CAL),
        cap(nfl.P_MAX, m["z"]),
    ]
    t = page_temp("nfl", cal_t, nfl.MODEL_V)
    if t:
        steps.append(t)
    lists = [
        step("Top 25 Surest",
             f"Up to {nfl.TOP_N} sides with a price (not thin, not held), ranked by the model's chance (50%+), one line per "
             f"player and stat. A prop is left off both lists when any of its lines is more than {pts(nfl.WIDE_EDGE)} over "
             "the price: a gap that wide is usually news the model can't see.",
             [["Picks", nfl.TOP_N], ["Lowest chance", "50%"], ["Skipped when the widest gap is over", pts(nfl.WIDE_EDGE)]]),
        step("Value",
             f"Price {cents(nfl.VALUE_MIN_PRICE)}+, the model {pts(nfl.VALUE_MIN_EDGE)} to {pts(nfl.VALUE_MAX_EDGE)} over "
             f"the price, {num(nfl.VALUE_MIN_NEFF)}+ effective games, either side, ranked by the gap, one line per prop.",
             [["Lowest price", cents(nfl.VALUE_MIN_PRICE)], ["Gap", f"{pts(nfl.VALUE_MIN_EDGE)} to {pts(nfl.VALUE_MAX_EDGE)}"],
              ["Effective games", f"{num(nfl.VALUE_MIN_NEFF)}+"], ["Safety cap", nfl.VALUE_N]]),
        step("Holds",
             "Until a questionable or doubtful player is settled (Active or Out; the inactives come out 90 minutes before "
             "kickoff), his props and the props of teammates his status moves stay off both lists. A quarterback's status "
             "holds the whole passing game; a back's, the other backs; a receiver's, the other pass catchers.",
             [[f"{pos} unsure holds", ", ".join(sorted(g))] for pos, g in nfl.HOLD_GROUP.items()]),
        depth_step(), lock_step(nfl.LOCK_MIN)]
    return {"key": "nfl", "name": "NFL", "mv": nfl.MODEL_V, "steps": steps, "lists": lists}


def nba_block(cal_t):
    m, c = nba.MODEL, nba.CTX
    steps = [
        memory(m),
        step("2. This game's context",
             "Every past game is scaled by (this game's implied team points / the player's usual) ^ points strength x "
             "(what the opponent allows per game in this stat / league average) ^ defense strength, kept within the clamp, "
             "then x (minutes in the last 3 games / usual minutes) ^ minutes strength. Rest, back-to-backs, pace and home "
             "court were tested and left out (none beat the model without them on both halves).",
             [["Team points strength", f"{num(c['betaPts'])} (10% more points: {move(1.1, c['betaPts'])})"],
              ["Opponent defense strength", f"{num(c['gamma'])} (defense allowing 10% more: {move(1.1, c['gamma'])})"],
              ["Minutes strength", f"{num(c['minutes'])} (minutes up 20%: {move(1.2, c['minutes'])})"],
              ["Scale kept between", f"{num(c['clampLo'])} and {num(c['clampHi'])}"],
              ["Stats with no opponent factor", ", ".join(stat_name("nba", k) for k, v in nba.DEF_FOR.items() if v is None)]]),
        step("3. Injuries (test only)",
             f"A test adds {pct(news.NBA_OUT_BOOST)} per 48 missing teammate minutes to {', '.join(stat_name('nba', s) for s in sorted(news.NBA_OUT_STATS))}. "
             "It is recorded beside the pick and graded, but doesn't change the chance or the lists.",
             [["Boost per 48 missing minutes", pct(news.NBA_OUT_BOOST)]]),
        smoothing(m, floor_rows("nba", nba.BW_FLOOR), "set per stat"),
        shrink(m),
        calib("nba", nba.CAL),
        cap(nba.P_MAX, m["z"]),
    ]
    t = page_temp("nba", cal_t, nba.MODEL_V)
    if t:
        steps.append(t)
    lists = [
        step("Top 25 Surest",
             f"Up to {nba.TOP_N} sides with a price (not thin, not held), ranked by chance (50%+), one line per prop; a prop "
             f"is skipped when its widest gap over the price passes {pts(nba.T_MAX_GAP)}.",
             [["Picks", nba.TOP_N], ["Lowest chance", "50%"], ["Skipped when the widest gap is over", pts(nba.T_MAX_GAP)]]),
        step("Value",
             f"{' and '.join(s + 's' for s in nba.VALUE_SIDES).capitalize()} only, price {cents(nba.VALUE_MIN_PRICE)} to under "
             f"{cents(nba.VALUE_MAX_PRICE)}, the model {pts(nba.VALUE_MIN_EDGE)}+ over the price, {num(nba.VALUE_NEFF)}+ "
             "effective games, ranked by the gap.",
             [["Sides", ", ".join(nba.VALUE_SIDES)], ["Price", f"{cents(nba.VALUE_MIN_PRICE)} to under {cents(nba.VALUE_MAX_PRICE)}"],
              ["Gap", f"{pts(nba.VALUE_MIN_EDGE)}+"], ["Effective games", f"{num(nba.VALUE_NEFF)}+"], ["Safety cap", nba.VALUE_N]]),
        step("Holds", "While a player, or a teammate in his group (guards, forwards, centers) playing 20+ minutes over his "
             "last 5, is day-to-day, his props stay off both lists.", []),
        depth_step(), lock_step(nba.LOCK_MIN)]
    return {"key": "nba", "name": "NBA", "mv": nba.MODEL_V, "steps": steps, "lists": lists}


def nhl_block(cal_t):
    m, c = nhl.MODEL, nhl.CTX
    use = ", ".join(stat_name("nhl", s) for s in nhl.USAGE_STATS)
    steps = [
        memory(m),
        step("2. This game's context",
             "Every past game is scaled by (this game's implied team goals / the player's usual) ^ points strength x (what "
             f"the opponent allows / league average) ^ defense strength, kept within the clamp. For {use} also x (time on "
             "ice in the last 2 games / usual) ^ ice-time strength, and x (1 + back-to-back) on the second night of a "
             "back-to-back.",
             [["Team goals strength", f"{num(c['betaPts'])} (10% more goals: {move(1.1, c['betaPts'])})"],
              ["Opponent defense strength", f"{num(c['gamma'])} (allowing 10% more: {move(1.1, c['gamma'])})"],
              ["Ice-time strength", f"{num(c['toi'])} (ice time up 20%: {move(1.2, c['toi'])})"],
              ["Back-to-back", f"{c['b2b'] * 100:+g}%"], ["Scale kept between", f"{num(c['clampLo'])} and {num(c['clampHi'])}"],
              ["Stats with no opponent factor", ", ".join(stat_name("nhl", k) for k, v in nhl.DEF_FOR.items() if v is None)]]),
        smoothing(m, floor_rows("nhl", nhl.BW_FLOOR), "set per stat"),
        shrink(m),
        calib("nhl", nhl.CAL),
        cap(nhl.P_MAX, m["z"]),
    ]
    t = page_temp("nhl", cal_t, nhl.MODEL_V)
    if t:
        steps.append(t)
    lists = [
        step("Top 25 Surest",
             f"Up to {nhl.TOP_N} sides the model gives {pct(nhl.T_MIN_PROB)}+ with a price (not thin, not held), ranked by "
             "chance, one line per prop. Goal unders are left off.",
             [["Picks", nhl.TOP_N], ["Lowest chance", pct(nhl.T_MIN_PROB)], ["Left off", "goal unders"]]),
        step("Value",
             f"Price {cents(nhl.VALUE_MIN_PRICE)}+, the model {pts(nhl.VALUE_MIN_EDGE)}+ over the price, "
             f"{num(nhl.VALUE_MIN_NEFF)}+ effective games, either side, ranked by the gap.",
             [["Lowest price", cents(nhl.VALUE_MIN_PRICE)], ["Gap", f"{pts(nhl.VALUE_MIN_EDGE)}+"],
              ["Effective games", f"{num(nhl.VALUE_MIN_NEFF)}+"], ["Safety cap", nhl.VALUE_N]]),
        step("Holds", "While a player, or a teammate in his group (forwards, defense, goalies) with a real role, is "
             "day-to-day, his props stay off both lists.", []),
        depth_step(), lock_step(nhl.LOCK_MIN)]
    return {"key": "nhl", "name": "NHL", "mv": nhl.MODEL_V, "steps": steps, "lists": lists}


def mlb_block(cal_t):
    m, b, c = mlb.MODEL, mlb.MODEL_BAT, mlb.CTX
    sp = ", ".join(stat_name("mlb", s) for s in sorted(mlb.SP_STATS))
    mem = memory(m, "Pitchers")
    mem["d"] = (f"Hitters: last {b['maxGames']:g} lineup starts, weight halving every {b['halfLife']:g} games (newest 10 "
                f"carry {pct(recent_share(b['halfLife'], b['maxGames']))}). Pitchers: last {m['maxGames']:g} starts, halving "
                f"every {m['halfLife']:g} (newest 10 carry {pct(recent_share(m['halfLife'], m['maxGames']))}).")
    mem["w"] = [["Hitters: games used", num(b["maxGames"])], ["Hitters: half-life", f"{b['halfLife']:g} games"],
                ["Pitchers: starts used", num(m["maxGames"])], ["Pitchers: half-life", f"{m['halfLife']:g} starts"]]
    steps = [
        mem,
        step("2. This game's context",
             "Every past game is scaled by (what the opponent allows or does per game in this stat / league average) ^ "
             f"opponent strength, kept within the clamp. For {sp} also x (the opposing starter's hits + walks per out, "
             f"shrunk toward the league with {mlb.SP_PRIOR_OUTS:g} outs of average) ^ starter strength. Pitching stats are "
             f"x {num(c['pstPitch'])} in the postseason (starters come out earlier). Batting-order spot, home field and park "
             "were tested and left out.",
             [["Opponent strength", f"{num(c['gamma'])} (allowing 10% more: {move(1.1, c['gamma'])})"],
              ["Opposing starter strength", f"{num(c['sp'])} (starter allowing 10% more: {move(1.1, c['sp'])})"],
              ["Postseason pitching", "x " + num(c["pstPitch"])], ["Scale kept between", f"{num(c['clampLo'])} and {num(c['clampHi'])}"],
              ["Stats with no opponent factor", ", ".join(stat_name("mlb", k) for k, v in mlb.DEF_FOR.items() if v is None)]]),
        smoothing(m, floor_rows("mlb", mlb.BW_FLOOR), "set per stat"),
        shrink(m),
        calib("mlb", mlb.CAL),
        cap(mlb.P_MAX, m["z"]),
    ]
    t = page_temp("mlb", cal_t, mlb.MODEL_V)
    if t:
        steps.append(t)
    lists = [
        step("Top 25 Surest",
             f"Up to {mlb.TOP_N} sides the model gives {pct(mlb.T_MIN_PROB)}+ with a price (not thin, not held), ranked by chance.",
             [["Picks", mlb.TOP_N], ["Lowest chance", pct(mlb.T_MIN_PROB)]]),
        step("Value",
             f"{' and '.join(s + 's' for s in mlb.VALUE_SIDES).capitalize()} only, price {cents(mlb.VALUE_MIN_PRICE)}+, the model "
             f"{pts(mlb.VALUE_MIN_EDGE)}+ over the price, {num(mlb.VALUE_MIN_NEFF)}+ effective games. MLB overs are never "
             "featured on the home page or as Pick of the Day.",
             [["Sides", ", ".join(mlb.VALUE_SIDES)], ["Lowest price", cents(mlb.VALUE_MIN_PRICE)],
              ["Gap", f"{pts(mlb.VALUE_MIN_EDGE)}+"], ["Effective games", f"{num(mlb.VALUE_MIN_NEFF)}+"]]),
        step("Holds", "A day-to-day hitter, or a lineup regular out of the posted lineup, holds his props off both lists; a "
             "pitcher's status only holds his own.", []),
        depth_step(), lock_step(mlb.LOCK_MIN)]
    return {"key": "mlb", "name": "MLB", "mv": mlb.MODEL_V, "steps": steps, "lists": lists}


def tennis_block():
    e = tennis.ELO
    tours = ("atp", "wta")
    steps = [
        step("1. Elo ratings",
             f"Every player starts at {e['start']:g} and moves after each match by K = {e['k']:g} / (matches played + "
             f"{e['kOff']:g}) ^ {e['kPow']:g}, so new players move fast and settled ones slowly. Each keeps an overall and a "
             "per-surface (hard, clay, grass) rating. Retirements count as matches played but don't move ratings.",
             [["K", num(e["k"])], ["K offset", num(e["kOff"])], ["K power", num(e["kPow"])], ["Start", num(e["start"])],
              ["Matches needed to be priced", tennis.MIN_MATCHES]]),
        step("2. Surface weight",
             f"The rating gap is {pct(1 - e['surfW'])} the overall gap and {pct(e['surfW'])} the surface gap, then turned into "
             "a best-of-3 win chance (the Elo curve), with a per-tour calibration power on the log-odds (1 = unchanged).",
             [["Surface share", pct(e["surfW"])]] + [[f"{t.upper()} calibration power", num(tennis.CAL[t])] for t in tours]),
        step("3. Played out game by game",
             "The win chance is turned into each player's hold rate on serve (an even match holds at HOLD, the gap between "
             "the players spread by TAU from match to match), and the match is played out point by point for every "
             "scoreline: set winner, exact score, game spread and total games all come from that. Fitted on 2026 results "
             "(python build_tennis.py backtest checks the Elo part).",
             [[f"{t.upper()} {s}: hold / spread", f"{tennis.HOLD[t][s]:g} / {tennis.TAU[t][s]:g}"] for t in tours for s in ("hard", "clay", "grass")]),
        step("4. Total games shift",
             "A log-odds shift on total-games overs only (positive = more overs), fitted where the over rate missed.",
             [[f"{t.upper()} shift", f"{tennis.OVER_SHIFT[t]:+g}"] for t in tours]),
        cap(tennis.P_MAX),
        step("No market blend, no temperature",
             "Tennis chances are never blended with the price and have no page temperature: the page shows the recorded chance.", []),
    ]
    lists = [
        step("Value",
             f"{', '.join(t.upper() for t in sorted(tennis.VALUE_TOURS))} match winners only, both players with "
             f"{tennis.VALUE_MIN_MATCHES}+ matches, price {cents(tennis.VALUE_MIN_PRICE)} to {cents(tennis.VALUE_MAX_PRICE)}, "
             f"the model {pts(tennis.VALUE_MIN_EDGE)} to {pts(tennis.VALUE_MAX_EDGE)} over (a bigger gap is almost always news), "
             "one side per market.",
             [["Tours", ", ".join(t.upper() for t in sorted(tennis.VALUE_TOURS))], ["Markets", ", ".join(tennis.STAT_TEXT.get(s, s) for s in sorted(tennis.VALUE_STATS))],
              ["Matches each", f"{tennis.VALUE_MIN_MATCHES}+"], ["Price", f"{cents(tennis.VALUE_MIN_PRICE)} to {cents(tennis.VALUE_MAX_PRICE)}"],
              ["Gap", f"{pts(tennis.VALUE_MIN_EDGE)} to {pts(tennis.VALUE_MAX_EDGE)}"]]),
        step("Top 25 Surest",
             f"Up to {tennis.TOP_N} sides at {pct(tennis.T_MIN_PROB)}+ with a price, any market, one per market.",
             [["Picks", tennis.TOP_N], ["Lowest chance", pct(tennis.T_MIN_PROB)]]),
        step("Not featured", "Tennis stays off the home page, Pick of the Day, 3 Picks, posts, parlays and the pooled "
             "calibration until it has a track record.", []),
        depth_step(), lock_step(tennis.LOCK_MIN)]
    return {"key": "tennis", "name": "Tennis", "mv": tennis.MODEL_V, "steps": steps, "lists": lists}


def shared_block(fair):
    w = fair.get("w")
    r = botd.RULES
    rng = lambda a: f"{cents(a[0])} to {cents(a[1])}"
    rngp = lambda a: f"{pct(a[0])} to {pct(a[1])}"
    return [
        step("Fair chance: model blended with the market",
             f"Where the site shows a 'fair' chance it is {num(w)} x the model + {num(round(1 - w, 2))} x the price. The weight "
             "is refitted every pass on every graded live pick with a price, pooled across the featured sports (lowest "
             "Brier score, kept between 0.1 and 0.9; 0.2 until there are 200). It sits at the floor because the market "
             "predicts better than the model on its own.",
             [["Model weight", num(w)], ["Graded picks it's fitted on", f"{fair.get('n', 0):,}"],
              ["Brier: model alone", fair.get("brierModel", "")], ["Brier: market alone", fair.get("brierMarket", "")]]),
        step("Pick of the Day",
             f"Picked from {botd.PICK_FROM.strftime('%I:%M %p').lstrip('0')} ET to {botd.PICK_UNTIL.strftime('%I:%M %p').lstrip('0')} "
             f"ET from today's games starting {int(botd.MIN_LEAD.total_seconds() // 60)}+ minutes later, two slots, different "
             f"players, no news flag, {num(botd.MIN_NEFF)}+ effective games; a slot still empty at the end is closed.",
             [["Safe Pick: price", rng(r["lock"]["price"])], ["Safe Pick: chance", rngp(r["lock"]["prob"])],
              ["Value Shot: price", rng(r["value"]["price"])], ["Value Shot: chance", rngp(r["value"]["prob"])]]),
        step("Home page picks",
             f"Value spots first (by gap), then safe picks that still pay (price {cents(build_today.SAFE_MAX_PRICE)} or less, "
             f"model over the price) by chance; one per player, {build_today.PER_SPORT} per sport before the others get a "
             f"turn, up to {build_today.MAX_PICKS}. Not featured: {', '.join(sorted(build_today.NOT_FEATURED))}.",
             [["Most picks", build_today.MAX_PICKS], ["Safe pick price, at most", cents(build_today.SAFE_MAX_PRICE)],
              ["Per sport first", build_today.PER_SPORT]]),
        step("Price checks",
             f"A pending price that jumps {cents(depth.JUMP)}+ between two runs is held until the next run confirms it (within "
             f"{cents(depth.CONFIRM)}); a price under {cents(depth.FLOOR)} is never taken. A recorded price under "
             f"{cents(depth.REAL_MIN)} or {cents(depth.REAL_JUMP)}+ from the first one can't have been real: the pick counts "
             "in wins and losses but not in units.",
             [["Jump held", f"{cents(depth.JUMP)}+"], ["Confirm within", cents(depth.CONFIRM)],
              ["Not a real price: under", cents(depth.REAL_MIN)], ["Not a real price: moved", f"{cents(depth.REAL_JUMP)}+"]]),
    ]


# ---------------------------------------------------------------------------
# Checks that need game logs (not just the graded picks), run by hand. Kept here as dated results: rerun the command
# shown and update the numbers when the weights change. Nothing below changes a weight.
HAND_CHECKS_DAY = "2026-12-04"
HAND_CHECKS = [
    {"sport": "nfl", "t": "Game-context strengths, by season (tune_context.py's backtest cases: fit on 2025, scored on 2026)",
     "how": "python tune_context.py, with its cases split by season instead of odd/even weeks",
     "rows": [["Family", "No context", "Today's strengths", "Refit on 2025"],
              ["Receiving (7,010 props in 2026)", "0.5638", "0.5626", "0.5627 (defense 0.25)"],
              ["Rushing (1,327)", "0.6720", "0.6693", "0.6693 (same as today)"],
              ["Passing (1,165)", "0.6329", "0.6390", "0.6390 (same as today)"],
              ["Passing, 2026 weeks 1-9 (883)", "0.6321", "0.6454", ""],
              ["Passing, 2026 weeks 10+ (282)", "0.6355", "0.6187", ""]],
     "k": "bad",
     "find": "Receiving and rushing context hold on the later season. Passing context did worse than none over 2026, all of "
             "it in weeks 1-9 (when the opponent's defense number leans on last season), and helped from week 10. Worth "
             "testing: lean less on last season's defense early on (DEF_PRIOR_GAMES) or a lower passing defense strength "
             "in the first weeks. Not recommended yet: there is one season to test it on."},
    {"sport": "tennis", "t": "Elo settings and total games (python build_tennis.py backtest: 2026 matches, walk-forward)",
     "how": "python build_tennis.py backtest",
     "rows": [["Check", "Result"],
              ["Best Elo settings on the grid", "k 250, power 0.5, surface 30%: today's settings (log loss 0.6370, 8,140 matches)"],
              ["Calibration power that fits best", "ATP 0.96, WTA 1.02: under 0.0001 log loss better than 1, not worth a change"],
              ["Total games, WTA clay", "over the middle line 44.1% of the time, the model said 39.5% (937 matches)"],
              ["Total games, other tours and surfaces", "within 1.5 points of what happened, except ATP grass (45.1% vs 49.4%, 315 matches)"]],
     "k": "good",
     "find": "The Elo weights hold. One tour-wide over shift doesn't fit WTA clay (too few overs read there) or ATP grass (too "
             "many); totals aren't on any list, so this only touches the board. The grid is chosen on the same 2026 matches it "
             "scores, so it confirms today's settings rather than proving new ones."},
    {"sport": "all", "t": "NBA, NHL and MLB game-log weights (half-life, games used, width floors, per-stat calibration)",
     "how": "not rerun",
     "rows": [],
     "k": "info",
     "find": "Their comments cite walk-forward backtests on last season's box scores, but the code for them isn't in the repo, "
             "so these weights weren't re-tested here. The graded record says the end result is calibrated in all three "
             "(see each sport's review). Rebuilding those backtests is a follow-up."},
]

# The changes this review recommends, with before/after numbers from the Dec 4, 2026 run (the findings above update
# daily; these don't). None is made in this PR: each waits for the owner's yes, as its own PR.
RECOMMEND = [
    {"sport": "nfl", "t": "NFL chance runs high: keep the fix on the page only (tested Dec 4, 2026)",
     "d": "The NFL chance runs about 3.5 points high (said 71.3%, hit 67.8% from Nov 12 to Dec 3). Multiplying its log-odds "
          "by 0.80, fitted on Oct 1 - Nov 9 only, cut the later days' log loss from 0.6170 to 0.6085, and the page already "
          "shows a tempered chance (T 1.16 above). Carrying it into the picks was tested and doesn't pay: Top 25 ranks by "
          "chance from 50% up, which a temperature doesn't reorder, so it would pick the same sides; Pick of the Day's Value "
          "Shot on the tempered chance went -22.6% on 48 later picks against -7.8% on 62 today (Safe Pick about the same, "
          "+5.0% vs +5.5%); Value on it returned +4.4% then +1.7% against today's +13.5% then +7.9%; and the 4% track, frozen "
          "for December, reads the recorded chance. So: no change to the recorded chance.",
     "before": "Value Shot -7.8% later", "after": "tempered: -22.6% later (not made)"},
    {"sport": "nba", "t": "NBA Top 25 is losing: no fix found yet",
     "d": "-0.8% on 1,305 picks before Nov 15, -2.4% on 930 since (the later range is below zero). Neither dropping the 90c+ "
          "picks nor keeping only them fixed it on both halves. Recommendation: say so on the record (it already lists losing "
          "lists first) and test a higher chance floor or a minimum gap over the price in a separate review.",
     "before": "-2.4% later", "after": "no tested rule better on both halves"},
    {"sport": "nhl", "t": "NHL Value turned down: watch, don't change yet",
     "d": "+13.0% on 251 picks before Nov 7, -9.4% on 106 since. No tested cut (gap band, tempered chance, side) beat it on "
          "both halves. A lead to watch: Top 25 without 90c+ prices made +1.9% and +3.2% where the full list made -1.5% and +0.2%, "
          "but on 143 and 114 picks.",
     "before": "Value -9.4% later", "after": "no change yet"},
    {"sport": "all", "t": "Keep: market blend, context strengths, NBA/NHL/MLB calibration, tennis Elo",
     "d": "The 0.1 model weight in the fair chance held in every sport (each sport's own fit did no better on later days); "
          "adding more or less game context didn't help any sport's later days; NBA, NHL and MLB chances were within 2.5 points "
          "of what hit; the tennis Elo grid picked today's settings.",
     "before": "", "after": "no change"},
]


def cal_temps():
    out = {}
    for s, path in CAL_T_FILES.items():
        try:
            with open(path, encoding="utf-8") as f:
                t = json.load(f).get("calT")
            if t:
                out[s] = float(t)
        except (OSError, ValueError):
            pass
    return out


def fair_now(docs=None):
    """The fair-chance weight the site uses now: today.json's (build_today.fair_weight, this pass), or worked out
    from the picks files when today.json can't be read."""
    try:
        with open("today.json", encoding="utf-8") as f:
            fair = json.load(f).get("fair")
        if fair and fair.get("w") is not None:
            return fair
    except (OSError, ValueError):
        pass
    docs = docs if docs is not None else rules_review.load_docs()
    return build_today.fair_weight([(s, d) for s, d in docs if s not in build_today.NOT_FEATURED])


def rules_doc(fair, cal_t):
    return {"sports": [nfl_block(cal_t), nba_block(cal_t), nhl_block(cal_t), mlb_block(cal_t), tennis_block()],
            "shared": shared_block(fair), "handDay": HAND_CHECKS_DAY, "hand": HAND_CHECKS, "recommend": RECOMMEND}


def main():
    password = os.environ.get("TEAM_DASH_PASSWORD", "")
    if not password:
        print("model rules: TEAM_DASH_PASSWORD not set, skipping")
        return 0
    now = datetime.datetime.now(datetime.timezone.utc)
    today = now.astimezone(build_today.ET).date().isoformat()
    old = {}
    try:
        with open(OUT, encoding="ascii") as f:
            old = json.loads(team_stats.decrypt(f.read().strip(), password))
    except Exception:
        pass
    rev = old.get("review")
    docs = None
    if not rev or rev.get("day") != today or "--review" in sys.argv:
        docs = rules_review.load_docs()     # every picks file: once a day
        rev = dict(rules_review.review(docs), day=today)
    doc = {"generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), **rules_doc(fair_now(docs), cal_temps())}
    doc["review"] = rev
    if old and {k: v for k, v in old.items() if k != "generated_at"} == {k: v for k, v in doc.items() if k != "generated_at"}:
        print("model rules: no change")
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="ascii") as f:
        f.write(team_stats.encrypt(json.dumps(doc, separators=(",", ":")), password) + "\n")
    print(f"model rules: wrote {OUT} (review of {rev.get('day')})")
    return 0


if __name__ == "__main__":
    if "--print" in sys.argv:
        json.dump(rules_doc(fair_now(), cal_temps()), sys.stdout, indent=1)
        sys.exit(0)
    try:
        sys.exit(main())
    except Exception as e:
        print(f"model rules failed ({type(e).__name__}: {e})")
        sys.exit(0)
