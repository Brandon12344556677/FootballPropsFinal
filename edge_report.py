"""
Prop Streak Lab — edge tracker: once a day, which betting strategies are actually making money.

Grades every recorded live pick that has a market price and a result (picks.json and the
other sports' picks files) as a flat $1 bet at its recorded price, for a fixed set of
strategies: each sport's Value and Top 25 lists, NHL Value since the regular season, the
team's private strategies (rules.enc, see load_private), the daily model parlays and Parlay of the Day (parlay.py,
each graded as one bet at the product of its legs' prices), the home page's Pick of the Day
(botd.json: the Value Shot and the Safe Pick, each at its frozen price), and the bets that were losing. Each gets its
record, return, a likely range (a bootstrap over game days, since picks from one night win
and lose together) and the last 7 days, so the team sees an edge grow or fade.

Each sport also has two market-move rows: picks whose price had risen, or fallen, MOVE cents or more
from the first recorded price (px0) to the last one before the game (pxc), bought at that closing
price. The move is only known at lock, so the closing price is the only one it could be bet at:
the same picks staked at px0 look far better (or worse) than anyone could have got. Every row
also carries its average closing line value (clv: pxc minus px0, in cents).

Prices that can't have been real are left out: under 10c, or 35c+ away from the pick's
first price (a stale or pulled book; depth.guard stops new ones from being recorded).

Writes team/edges.enc, encrypted like team/stats.enc (team_stats.encrypt, TEAM_DASH_PASSWORD),
for the team dashboard. Runs from update_pass.sh every pass (~10 minutes); the file is rewritten
only when the numbers changed (the bootstrap is seeded, so the same picks give the same report). Without
the password it does nothing. Standard library only; never fails the deploy.
"""
import datetime
import json
import os
import random
import sys
from zoneinfo import ZoneInfo

import depth
import team_stats

OUT = os.path.join("team", "edges.enc")
PARLAYS = os.path.join("team", "parlays.enc")
PARLAYS_NBA = os.path.join("team", "parlays_nba.enc")   # parlay.py's NBA track, its own row
PARLAYS_NFL = os.path.join("team", "parlays_nfl.enc")   # and its NFL track
PARLAY_POTD = os.path.join("team", "parlay_potd.enc")   # and Parlay of the Day
SPREADS = os.path.join("team", "spreads.enc")           # spreads.py: the private game-spread test
ROI4 = os.path.join("team", "roi4.enc")                 # roi4.py: the 4% return track
BOTD = "botd.json"
ET = ZoneInfo("America/New_York")
FILES = [("nfl", "picks.json"), ("nhl", "nhl_picks.json"), ("mlb", "mlb_picks.json"), ("nba", "nba_picks.json"),
         ("tennis", "tennis_picks.json"), ("soccer", "soccer_picks.json"), ("wnba", "wnba_picks.json")]
NHL_REGULAR = "2026-09-29"     # NHL 2026-27 regular season opener: anything earlier is left out (current season only)
BOOT = 400
WAITING = {"nba", "tennis", "soccer", "wnba"}   # rows shown even before their first graded pick (NBA season Oct 2026; tennis added Nov 2, 2026; soccer Dec 8, 2026; WNBA Dec 11, 2026, first games May 2027)
WAITING_KEYS = {"parlays", "parlays-nba", "parlays-nfl", "parlay-potd", "spreads-all", "spreads-nba", "spreads-nfl", "spreads-nhl", "spreads-mlb", "botd-value", "botd-lock", "botd-lock-9091", "roi4", "roi4-posted", "roi4-limit"}     # and rows for lists that start posting later
OWN_ROWS = {"parlay", "parlay-nba", "parlay-nfl", "parlay-potd", "spread", "botd", "roi4", "roi4-posted", "roi4-limit"}  # rows that repeat picks already counted: only their own strategies grade them
MOVE = 3   # cents the price must have moved from its first recording (px0) to the close (pxc) for the market-move rows


def moved(sign):
    """Test for the market-move rows: the pick's price rose (sign 1) or fell (sign -1) MOVE cents or
    more between its first recording and the last price before its game. stake = "pc" has build()
    bet the row at that closing price: by the time the move is known, the first price is gone."""
    def test(p):
        return p.get("pc") is not None and p.get("mv") is not None and p["mv"] * sign >= MOVE
    test.stake = "pc"
    return test


STRATEGIES = [   # (key, label, sport or None, test)
    ("nhl-value", "NHL Value spots", "nhl", lambda p: "V" in p["lists"]),
    ("nhl-top", "NHL Top 25 Surest", "nhl", lambda p: "T" in p["lists"]),
    ("nhl-top-rule", "NHL Top 25, current rule (no goal unders)", "nhl", lambda p: "T" in p["lists"] and not (p["stat"] == "g" and p["side"] == "under")),
    ("nfl-value", "NFL Value spots", "nfl", lambda p: "V" in p["lists"]),
    ("nfl-top", "NFL Top 25 Surest", "nfl", lambda p: "T" in p["lists"]),
    ("mlb-value", "MLB Value spots (unders, the current rule)", "mlb", lambda p: "V" in p["lists"] and p["side"] == "under"),
    ("mlb-top", "MLB Top 25 Surest", "mlb", lambda p: "T" in p["lists"]),
    ("nba-value", "NBA Value spots (overs 30-60¢, 20+ games: the current rule)", "nba",
     lambda p: "V" in p["lists"] and p["side"] == "over" and (p.get("neff") or 0) >= 20 and 0.30 <= p["pr"] < 0.60),
    ("nba-value-all", "NBA Value spots, every pick incl. the old rule", "nba", lambda p: "V" in p["lists"]),
    ("nba-top", "NBA Top 25 Surest", "nba", lambda p: "T" in p["lists"]),
    ("nba-unders", "NBA unders", "nba", lambda p: p["side"] == "under"),
    ("nba-overs", "NBA overs", "nba", lambda p: p["side"] == "over"),
    ("all-nhl", "Every NHL pick", "nhl", lambda p: True),
    ("all-mlb", "Every MLB pick", "mlb", lambda p: True),
    ("all-nfl", "Every NFL pick", "nfl", lambda p: True),
    ("all-nba", "Every NBA pick", "nba", lambda p: True),
    ("tennis-value", "Tennis Value spots (ATP match winners, both players 30+ matches)", "tennis", lambda p: "V" in p["lists"]),
    ("tennis-ml-wta-edge", "Tennis WTA match winners the old Value rule took (30-80c, model 8-20 over)", "tennis",
     lambda p: p["stat"] == "ml" and p.get("tour") == "wta" and 0.30 <= p["pr"] <= 0.80 and 0.08 <= (p["prob"] or 0) - p["pr"] <= 0.20),
    ("tennis-top", "Tennis Top 25 Surest", "tennis", lambda p: "T" in p["lists"]),
    ("tennis-ml", "Tennis match winners, every priced side", "tennis", lambda p: p["stat"] == "ml"),
    ("tennis-ml-fav", "Tennis match winners, model favorite (50%+)", "tennis", lambda p: p["stat"] == "ml" and (p["prob"] or 0) >= 0.5),
    ("tennis-sets", "Tennis set winners", "tennis", lambda p: p["stat"] == "set"),
    ("tennis-exact", "Tennis exact scores", "tennis", lambda p: p["stat"] == "exact"),
    ("tennis-spread", "Tennis game spreads", "tennis", lambda p: p["stat"] == "spread"),
    ("tennis-games-over", "Tennis total games, overs", "tennis", lambda p: p["stat"] == "games" and p["side"] == "over"),
    ("tennis-games-under", "Tennis total games, unders", "tennis", lambda p: p["stat"] == "games" and p["side"] == "under"),
    ("all-tennis", "Every tennis pick", "tennis", lambda p: True),
    # soccer (since Dec 8, 2026): goal props only. Value = No on 3+ goals (the one backtest rule that held)
    ("soccer-value", "Soccer Value (No on 3+ goals, bid-ask 5c or tighter)", "soccer", lambda p: "V" in p["lists"]),
    ("soccer-top", "Soccer Top 25 Surest", "soccer", lambda p: "T" in p["lists"]),
    ("soccer-no3", "Soccer No on 3+ goals, every priced one", "soccer", lambda p: p["side"] == "under" and float(p["line"] or 0) == 2.5),
    ("soccer-no2", "Soccer No on 2+ goals", "soccer", lambda p: p["side"] == "under" and float(p["line"] or 0) == 1.5),
    ("soccer-no1", "Soccer No on 1+ goals (to not score)", "soccer", lambda p: p["side"] == "under" and float(p["line"] or 0) == 0.5),
    ("soccer-yes", "Soccer Yes on every rung (to score 1+, 2+, 3+)", "soccer", lambda p: p["side"] == "over"),
    ("soccer-yes-edge", "Soccer Yes where the model is 5+ points over the price", "soccer",
     lambda p: p["side"] == "over" and (p["prob"] or 0) - p["pr"] >= 0.05),
    ("all-soccer", "Every soccer pick", "soccer", lambda p: True),
    # WNBA (since Dec 11, 2026; first games May 2027): Kalshi player props only
    ("wnba-value", "WNBA Value spots", "wnba", lambda p: "V" in p["lists"]),
    ("wnba-top", "WNBA Top 25 Surest", "wnba", lambda p: "T" in p["lists"]),
    ("wnba-overs", "WNBA overs", "wnba", lambda p: p["side"] == "over"),
    ("wnba-unders", "WNBA unders", "wnba", lambda p: p["side"] == "under"),
    ("all-wnba", "Every WNBA pick", "wnba", lambda p: True),
    ("nhl-rose", f"NHL picks whose price rose {MOVE}c+ before lock, bought at the closing price", "nhl", moved(1)),
    ("nhl-fell", f"NHL picks whose price fell {MOVE}c+ before lock, bought at the closing price", "nhl", moved(-1)),
    ("nfl-rose", f"NFL picks whose price rose {MOVE}c+ before lock, bought at the closing price", "nfl", moved(1)),
    ("nfl-fell", f"NFL picks whose price fell {MOVE}c+ before lock, bought at the closing price", "nfl", moved(-1)),
    ("mlb-rose", f"MLB picks whose price rose {MOVE}c+ before lock, bought at the closing price", "mlb", moved(1)),
    ("mlb-fell", f"MLB picks whose price fell {MOVE}c+ before lock, bought at the closing price", "mlb", moved(-1)),
    ("nba-rose", f"NBA picks whose price rose {MOVE}c+ before lock, bought at the closing price", "nba", moved(1)),
    ("nba-fell", f"NBA picks whose price fell {MOVE}c+ before lock, bought at the closing price", "nba", moved(-1)),
    ("tennis-rose", f"Tennis picks whose price rose {MOVE}c+ before lock, bought at the closing price", "tennis", moved(1)),
    ("tennis-fell", f"Tennis picks whose price fell {MOVE}c+ before lock, bought at the closing price", "tennis", moved(-1)),
    ("soccer-rose", f"Soccer picks whose price rose {MOVE}c+ before lock, bought at the closing price", "soccer", moved(1)),
    ("soccer-fell", f"Soccer picks whose price fell {MOVE}c+ before lock, bought at the closing price", "soccer", moved(-1)),
    ("wnba-rose", f"WNBA picks whose price rose {MOVE}c+ before lock, bought at the closing price", "wnba", moved(1)),
    ("wnba-fell", f"WNBA picks whose price fell {MOVE}c+ before lock, bought at the closing price", "wnba", moved(-1)),
    ("botd-value", "Value Shot (Pick of the Day, pays 2x+)", "botd", lambda p: p["lists"] == "value"),
    ("botd-lock", "Safe Pick of the Day", "botd", lambda p: p["lists"] == "lock"),
    # the Safe Pick's 90-91c band (was 90-96c), from the day it started: its own record, apart from the old band's
    ("botd-lock-9091", "Safe Pick of the Day, 90-91c rule (since Nov 25, 2026)", "botd",
     lambda p: p["lists"] == "lock" and p["day"] >= "2026-11-25"),
    ("parlays", "Model parlays, NHL (three a day, 3-4.5x, 35-55% by the model)", "parlay", lambda p: True),
    ("parlays-nba", "Model parlays, NBA (same rules, own three a day)", "parlay-nba", lambda p: True),
    ("parlays-nfl", "Model parlays, NFL (same rules, own three a day)", "parlay-nfl", lambda p: True),
    ("parlay-potd", "Parlay of the Day (one a day, any sport, pays 3x+, over 50% by the model)", "parlay-potd", lambda p: True),
    ("spreads-all", "Game spreads, every sport (private test)", "spread", lambda p: True),
    ("spreads-nba", "Game spreads, NBA", "spread", lambda p: p["lists"] == "nba"),
    ("spreads-nfl", "Game spreads, NFL", "spread", lambda p: p["lists"] == "nfl"),
    ("spreads-nhl", "Game spreads, NHL", "spread", lambda p: p["lists"] == "nhl"),
    ("spreads-mlb", "Game spreads, MLB", "spread", lambda p: p["lists"] == "mlb"),
    ("roi4", "4% return track's bets, live (graded flat 1 unit here; the 4% return tab shows them at their stakes)", "roi4", lambda p: True),
    ("roi4-posted", "4% return posted picks (from 11 AM ET at the Polymarket price, flat 1 unit here)", "roi4-posted", lambda p: True),
    ("roi4-limit", "4% return limit-order picks (the rule judged without fees, at the posted price, flat 1 unit here; every pick, filled or not)", "roi4-limit", lambda p: True),
]
# Private strategies (the unders rules and any the team adds) are not in this file: they live
# encrypted in rules.enc on the repo's team-data branch, written from the team dashboard's
# Private strategies panel and unlocked here with the team password (load_private).
PRIVATE_URL = "https://raw.githubusercontent.com/Brandon12344556677/FootballPropsFinal/team-data/rules.enc"


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def frac(x):
    if x is None:
        return None
    x = float(x)
    return x / 100 if x > 1 else x


def et_day(p):
    s = p.get("start")
    if s:
        try:
            t = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
            return (t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)).astimezone(ET).date().isoformat()
        except ValueError:
            pass
    return p.get("date")


def graded(sport, doc):
    """Live picks with a result and a believable price, as small dicts."""
    out = []
    cols = doc.get("cols") or []
    for row in doc.get("picks") or []:
        p = dict(zip(cols, row))
        if p.get("src") != "live" or p.get("res") not in ("hit", "miss"):
            continue
        if sport in ("nhl", "mlb") and depth.unchecked(p):
            continue      # launch-day picks the $25 rule never checked: left out of the boards' records too
        pr, p0 = frac(p.get("price")), frac(p.get("px0"))
        if pr is None or not 0.10 <= pr <= 0.99 or (p0 is not None and abs(pr - p0) > 0.35):
            continue
        day = et_day(p)
        if not day:
            continue
        pc = frac(p.get("pxc"))      # the last price before the game: what the market-move rows are bet at
        if pc is not None and (not 0.10 <= pc <= 0.99 or (p0 is not None and abs(pc - p0) > 0.35)):   # the same test as the price
            pc = None
        out.append({"sport": sport, "day": day, "pr": pr, "win": p["res"] == "hit", "side": p.get("side") or "over",
                    "stat": p.get("stat"), "line": p.get("line"), "lists": p.get("lists") or "",
                    "p0": p0, "prob": p.get("prob"), "pos": p.get("pos"), "tour": p.get("tour"),   # for the private rules' filters
                    "neff": p.get("neff"), "ks": p.get("ks"),
                    "pc": pc, "mv": None if pc is None or p0 is None else round((pc - p0) * 100)})   # whole cents
    return out


def parlay_rows(doc, sport="parlay"):
    """The daily model parlays (parlay.py's team/parlays.enc, decrypted) that won or lost, as rows
    for the "parlay" strategy: each one bet at the product of the legs' prices."""
    out = []
    for e in (doc or {}).get("days") or []:
        if e.get("res") not in ("hit", "miss"):
            continue
        pr = e.get("paid") if e["res"] == "hit" else e.get("price")
        if not pr:
            continue
        out.append({"sport": sport, "day": e["date"], "pr": float(pr), "win": e["res"] == "hit",
                    "side": "parlay", "stat": None, "line": None, "lists": ""})
    return out


def spread_rows(doc):
    """spreads.py's game-spread picks (team/spreads.enc, decrypted) that won or lost, as rows for the
    "spread" strategies: each a 1-unit bet at its recorded price, the sport in lists."""
    out = []
    for p in (doc or {}).get("picks") or []:
        if p.get("res") not in ("hit", "miss") or not p.get("price"):
            continue
        out.append({"sport": "spread", "day": p["date"], "pr": float(p["price"]), "win": p["res"] == "hit",
                    "side": "spread", "stat": None, "line": p.get("line"), "lists": p["sport"]})
    return out


def load_spreads(password):
    try:
        with open(SPREADS, encoding="ascii") as f:
            return spread_rows(json.loads(team_stats.decrypt(f.read().strip(), password)))
    except Exception as e:  # noqa: BLE001 - no spread picks yet (or unreadable) only empties those rows
        print(f"edge report: no spread picks loaded ({type(e).__name__})")
        return []


def botd_rows(doc):
    """The home page's Pick of the Day (botd.py's botd.json) that won or lost, as rows for the "botd"
    strategies: each one bet at the price it was frozen at, the slot ("value"/"lock") in lists.
    Voids and pushes are left out, as in botd.json's own record."""
    out = []
    for d in (doc or {}).get("days") or []:
        for slot in ("value", "lock"):
            p = d.get(slot)
            if not p or p.get("res") not in ("hit", "miss") or not p.get("price"):
                continue
            out.append({"sport": "botd", "day": d["date"], "pr": frac(p["price"]), "win": p["res"] == "hit",
                        "side": p.get("side") or "over", "stat": p.get("stat"), "line": p.get("line"), "lists": slot})
    return out


def roi4_rows(doc, field="bets", sport="roi4"):
    """roi4.py's live bets (team/roi4.enc, decrypted) that won or lost, as rows for the "roi4" strategy: each a
    flat 1-unit bet at its frozen price (the tab shows them at their own stakes). The backtest is never counted."""
    out = []
    for b in (doc or {}).get(field) or []:
        if b.get("res") not in ("hit", "miss") or not b.get("price") or b.get("thin"):   # thin: left out of the record (roi4.mark_thin)
            continue
        out.append({"sport": sport, "day": b["day"], "pr": float(b["price"]), "win": b["res"] == "hit",
                    "side": b.get("side") or "over", "stat": b.get("stat"), "line": b.get("line"), "lists": b.get("sport") or ""})
    return out


def load_roi4(password):
    try:
        with open(ROI4, encoding="ascii") as f:
            doc = json.loads(team_stats.decrypt(f.read().strip(), password))
        return roi4_rows(doc) + roi4_rows(doc, "posted", "roi4-posted") + roi4_rows(doc, "posted_lim", "roi4-limit")   # at-lock bets, posted picks, limit-order picks: each its own row
    except Exception as e:  # noqa: BLE001 - no 4% bets yet (or unreadable) only empties that row
        print(f"edge report: no 4% return bets loaded ({type(e).__name__})")
        return []


def load_parlays(password):
    out = []
    for path, sport in ((PARLAYS, "parlay"), (PARLAYS_NBA, "parlay-nba"), (PARLAYS_NFL, "parlay-nfl"),
                        (PARLAY_POTD, "parlay-potd")):
        try:
            with open(path, encoding="ascii") as f:
                out += parlay_rows(json.loads(team_stats.decrypt(f.read().strip(), password)), sport)
        except Exception as e:  # noqa: BLE001 - no parlays yet (or unreadable) only empties that row
            print(f"edge report: no {sport} parlays loaded ({type(e).__name__})")
    return out


def pnl(p):
    return (1 - p["pr"]) / p["pr"] if p["win"] else -1.0


def summary(rows, today, rng):
    n = len(rows)
    if not n:
        return None
    units = sum(pnl(p) for p in rows)
    byday = {}
    for p in rows:
        byday.setdefault(p["day"], []).append(pnl(p))
    days = list(byday.values())
    boots = []
    for _ in range(BOOT):
        s = c = 0
        for _ in days:
            d = rng.choice(days)
            s += sum(d)
            c += len(d)
        boots.append(s / c)
    boots.sort()
    week = (datetime.date.fromisoformat(today) - datetime.timedelta(days=7)).isoformat()
    recent = [p for p in rows if p["day"] > week]
    lo, hi = boots[int(BOOT * 0.025)], boots[int(BOOT * 0.975) - 1]
    roi = units / n
    mv = [p["mv"] for p in rows if p.get("mv") is not None]   # closing line value, where both prices were recorded
    verdict = ("Edge holding" if lo > 0 else "Promising" if roi >= 0.05 else
               "Losing" if hi < 0 or roi <= -0.05 else "No clear edge")
    return {"n": n, "days": len(days), "hit": round(sum(p["win"] for p in rows) / n, 3),
            "px": round(sum(p["pr"] for p in rows) / n, 3), "units": round(units, 1), "roi": round(roi, 4),
            "lo": round(lo, 4), "hi": round(hi, 4), "verdict": verdict,
            "n7": len(recent), "roi7": round(sum(pnl(p) for p in recent) / len(recent), 4) if recent else None,
            "first": min(byday), "last": max(byday),
            "clv": round(sum(mv) / len(mv), 1) if mv else None, "clvn": len(mv),   # avg cents the price moved toward the pick by the close
            "daily": [[d, round(sum(byday[d]), 2)] for d in sorted(byday)][-30:]}


def before(rows, day):
    """A strategy's headline numbers from the picks graded before `day` (its record as of the day
    before the latest results), for the dashboard's up/down arrows. No bootstrap: just the counts."""
    rows = [p for p in rows if p["day"] < day]
    if not rows:
        return None
    n = len(rows)
    last = max(p["day"] for p in rows)
    week = (datetime.date.fromisoformat(last) - datetime.timedelta(days=7)).isoformat()
    recent = [p for p in rows if p["day"] > week]
    return {"n": n, "hit": round(sum(p["win"] for p in rows) / n, 3),
            "units": round(sum(pnl(p) for p in rows), 1), "roi": round(sum(pnl(p) for p in rows) / n, 4),
            "roi7": round(sum(pnl(p) for p in recent) / len(recent), 4) if recent else None}


def current_season(rows):
    """This season's picks only: NHL preseason games are left out."""
    return [p for p in rows if not (p["sport"] == "nhl" and p["day"] < NHL_REGULAR)]


# Private rules with no sport skip these: tennis prices match markets, not props, the WNBA is under test, and both are kept off the
# private methods (and so off 3 Picks of the Day) as build_today.NOT_FEATURED keeps them off the feeds. Soccer counts since Dec 12, 2026.
PRIVATE_SKIP = {"tennis", "wnba"}


def rule_test(r):
    """A private rule as a pick test. Fields (any may be empty): sport, side, stat, line, pmin/pmax (the
    price), list ("V" Value spots, "T" Top 25), emin/emax (the model's chance minus the price, in points),
    xpos (positions left out, comma-separated), smax (cents: only picks whose Kalshi bid-ask spread was
    this or tighter; picks with no Kalshi spread recorded don't fit), drop (cents: a pick whose price fell this much or more
    from its first price is skipped, as the Secret methods tab flags it before the game) and since (a
    day: only picks from then on count, so a rule found on past picks is judged on new ones)."""
    def num(v):
        try:
            return None if v in (None, "") else float(v)
        except (TypeError, ValueError):
            return None
    sport, side, stat = r.get("sport") or None, r.get("side") or None, r.get("stat") or None
    line, lo, hi = num(r.get("line")), num(r.get("pmin")), num(r.get("pmax"))
    lst, emin, emax, drop = r.get("list") or None, num(r.get("emin")), num(r.get("emax")), num(r.get("drop"))
    xpos = {x.strip().upper() for x in str(r.get("xpos") or "").split(",") if x.strip()}
    since = r.get("since") or None
    smax = num(r.get("smax"))

    def test(p):
        if sport is None and p["sport"] in PRIVATE_SKIP:
            return False
        if not ((sport is None or p["sport"] == sport) and (side is None or p["side"] == side)
                and (stat is None or p["stat"] == stat) and (line is None or p.get("line") == line)
                and (lo is None or p["pr"] >= lo) and (hi is None or p["pr"] < hi)):
            return False
        if since and p.get("day", "") < since:
            return False
        if lst and lst not in (p.get("lists") or ""):
            return False
        if xpos and (p.get("pos") or "").upper() in xpos:
            return False
        if smax is not None and (p.get("ks") is None or p["ks"] > smax):
            return False
        if emin is not None or emax is not None:
            if p.get("prob") is None:
                return False
            edge = (float(p["prob"]) - p["pr"]) * 100
            if (emin is not None and edge < emin) or (emax is not None and edge >= emax):
                return False
        if drop is not None and p.get("p0") is not None and round((p["pr"] - p["p0"]) * 100) <= -drop:   # whole cents
            return False
        return True
    test.since = since
    test.past = rule_test(dict(r, since=None)) if since else None   # the same rule on the picks before it
    return test


def private_strategies(doc):
    """Strategy rows from the decrypted rules.enc document ({"items": [rule, ...]}), plus one row for
    all of them together when there are two or more."""
    items = [r for r in (doc or {}).get("items") or [] if r.get("label")]
    def key(r, i):
        k = r.get("key") or str(i)
        return k if k.startswith("private") else "private-" + k   # the dashboard's Secret methods tab shows "private..." rows
    def test(r):   # every past pick that fits counts; the day it was added ("since") only splits off its live record
        t = rule_test(dict(r, since=None))
        t.since, t.live = r.get("since") or None, rule_test(r) if r.get("since") else None
        return t
    out = [(key(r, i), r["label"], r.get("sport") or None, test(r)) for i, r in enumerate(items)]
    if len(out) > 1:
        tests = [t for _, _, _, t in out]
        out.insert(0, ("private-all", "Private strategies, all together", None, lambda p: any(t(p) for t in tests)))
    return out


def load_private(password):
    """The team's private strategies from rules.enc (team-data branch), or [] if it can't be read."""
    import urllib.request
    try:
        with urllib.request.urlopen(urllib.request.Request(PRIVATE_URL, headers={"Cache-Control": "no-cache"}), timeout=20) as r:
            blob = r.read().decode("ascii").strip()
        return private_strategies(json.loads(team_stats.decrypt(blob, password)))
    except Exception as e:  # noqa: BLE001 - a missing or unreadable file only drops the private rows
        print(f"edge report: private strategies not loaded ({type(e).__name__})")
        return []


def mark_private(out, private, rows, today, seed=2):
    """Flag the private rows, and give each rule with a day it was added ("since") its record on the
    picks from that day on ("live"): its main row counts every past pick that fits, including the ones
    it was found on, so the live record is the one that shows whether it really works."""
    rng = random.Random(seed)
    rows = [p for p in current_season(rows) if p["sport"] not in OWN_ROWS]
    tests = {k: (sport, t) for k, _, sport, t in private}
    for s in out:
        if s.get("key") not in tests:
            continue
        sport, t = tests[s["key"]]
        s["private"] = True
        if getattr(t, "since", None):
            s["since"] = t.since
            live = summary([p for p in rows if (not sport or p["sport"] == sport) and t.live(p)], today, rng)
            s["live"] = {k: live[k] for k in ("n", "hit", "roi", "lo", "hi", "units")} if live else {"n": 0}


def build(rows, today, seed=1, strategies=None, waiting=()):
    rng = random.Random(seed)
    rows = current_season(rows)
    latest = max((p["day"] for p in rows), default=None)   # the most recent day with graded picks
    out = []
    for key, label, sport, test in (STRATEGIES if strategies is None else strategies):
        mine = [p for p in rows if (p["sport"] == sport if sport else p["sport"] not in OWN_ROWS) and test(p)]
        stake = getattr(test, "stake", None)
        if stake:   # bet at another recorded price (the close); its own seeded draw, so the rows after it keep their ranges
            mine = [dict(p, pr=p[stake]) for p in mine]
        s = summary(mine, today, random.Random(f"{seed}:{key}") if stake else rng)
        if s:
            prev = before(mine, latest) if latest else None
            out.append(dict(s, key=key, label=label, sport=sport, prev=prev, prev_day=latest))
        elif sport in WAITING or key in WAITING_KEYS or key in waiting:   # not started yet: shown empty, fills in by itself
            out.append({"key": key, "label": label, "sport": sport, "n": 0, "verdict": "Waiting for games"})
    return out


def main():
    password = os.environ.get("TEAM_DASH_PASSWORD", "")
    if not password:
        print("edge report: TEAM_DASH_PASSWORD not set, skipping")
        return 0
    now = datetime.datetime.now(datetime.timezone.utc)
    today = now.astimezone(ET).date().isoformat()
    rows = []
    for sport, path in FILES:
        doc = load(path)
        if doc:
            rows += graded(sport, doc)
    private = load_private(password)
    report = {"generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "day": today, "picks": len(current_season(rows)),
              "strategies": build(rows + load_parlays(password) + load_spreads(password) + load_roi4(password) + botd_rows(load(BOTD)), today,
                                  strategies=STRATEGIES + private, waiting={k for k, _, _, _ in private})}
    mark_private(report["strategies"], private, rows, today)
    try:   # the same numbers as the last pass: leave the file alone (a new salt would change it every time)
        with open(OUT, encoding="ascii") as f:
            old = json.loads(team_stats.decrypt(f.read().strip(), password))
        if {k: v for k, v in old.items() if k != "generated_at"} == {k: v for k, v in report.items() if k != "generated_at"}:
            print(f"edge report: no change ({len(rows)} graded priced picks)")
            return 0
    except Exception:
        pass
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="ascii") as f:
        f.write(team_stats.encrypt(json.dumps(report, separators=(",", ":")), password) + "\n")
    print(f"edge report: wrote {OUT} ({len(rows)} graded priced picks, {len(report['strategies'])} strategies)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"edge report failed ({type(e).__name__}: {e})")
        sys.exit(0)
