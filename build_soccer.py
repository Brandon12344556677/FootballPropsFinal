#!/usr/bin/env python3
"""
Prop Streak Lab: soccer data builder (sibling of build_tennis.py). A sport under test since Dec 8, 2026.

Soccer's only player props on either exchange are goals: "Player: 1+ / 2+ / 3+ goals" on Kalshi (Champions League,
Premier League, La Liga, Serie A, Bundesliga, Ligue 1, MLS) and Polymarket US ("Will X record at least N goals").
Both list them about an hour before kickoff, once the lineups are out, and both settle a player who doesn't start
at the market's last fair price, so only starters are priced and a pick on a player who doesn't start is void.

Model (soccer_model.py, fit on 2025 and checked on 2026): P(1+) = 1 - exp(-lam), lam = the player's goals per 90
(blended with his shots on target x his position's conversion, shrunk toward the position) x his expected minutes
as a starter / 90 x his team's attack x the opponent's defence x home edge, then a logit calibration; N+ from the
Poisson tail. History: ESPN's match summaries since Jul 2025 in soccer_results/ (one file a month).

The backtest (Dec 8, 2026; soccer_backtest.py, Kalshi prices at kickoff on ~8,400 markets from Aug to Dec 2026):
the market beats the model (log loss 0.2295 vs 0.2336), every Yes rule lost, and the only rule that made money on
both halves of the dates was buying No on 3+ goals: +1.2% (90% range +0.7% to +1.7%; halves +1.1% and +1.3%, 494
bets), after Kalshi's fee. That is the Value list. Small and unproven on our own picks: the edge tracker keeps score.

  python build_soccer.py             one pass (the update job)

Standard library only. Never fails the deploy.
"""
import datetime
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import soccer_data
import soccer_model as M

UA = {"Accept": "application/json", "User-Agent": "prop-streak-lab/2.0 (+https://propstreaklab.com)"}
PM_EVENTS = ("https://gateway.polymarket.us/v1/events?tagSlug=soccer&active=true&closed=false"
             "&startDateMin={a}&startDateMax={b}&limit=200")
PM_EVENT = "https://gateway.polymarket.us/v1/events/slug/{slug}"
PM_BOOK = "https://gateway.polymarket.us/v1/markets/{slug}/book"
PM_Q = re.compile(r"^will\s+(.+?)\s+record\s+at\s+least\s+(\d+)\s+goals?\b", re.I)
KX_SERIES = {"KXUCLGOAL": "UCL", "KXEPLGOAL": "EPL", "KXLALIGAGOAL": "LaLiga", "KXSERIEAGOAL": "SerieA",
             "KXBUNDESLIGAGOAL": "Bundesliga", "KXLIGUE1GOAL": "Ligue1", "KXMLSGOAL": "MLS"}
LINES = (0.5, 1.5, 2.5)          # 1+, 2+, 3+ goals

PICK_COLS = ["src", "gid", "mid", "date", "lg", "pid", "player", "team", "opp", "ha", "pos", "stat", "line", "side",
             "prob", "price", "lists", "actual", "res", "start", "px0", "pxc", "lk", "pp", "kp", "pd", "kd", "vn",
             "th", "pj", "sp", "mv", "rate", "xm"]
PICKS_FILE = "soccer_picks.json"
DATA_FILE = "soccer.json"
TEMPLATE = "soccer_template.html"
PAGE = "soccer.html"
PLAYERS_FILE = "soccer_players.json"   # every recent player's match log, for the page's Player tab (loaded when opened)
PLAYER_DAYS = 365                      # matches this recent go in it
PSTATS = ["min", "g", "a", "sh", "sot", "sv", "gc", "fc", "fs", "yc", "rc", "off"]   # the first 5 are on every match


def pos_group(pos):
    """ESPN's position code (CD-L, CM-R, LM, CF, G...) -> GK / DEF / MID / FWD, or ''."""
    p = (pos or "").upper()
    if not p:
        return ""
    if p.startswith("G"):
        return "GK"
    if p.startswith(("CD", "LB", "RB", "D", "SW", "LWB", "RWB")):
        return "DEF"
    if p.startswith(("CF", "F", "ST", "LW", "RW", "SS")):
        return "FWD"
    return "MID"


def players_doc(matches, today):
    """soccer_players.json: {"gen", "stats": PSTATS, "leagues", "m": [[date, league, home, away, home goals, away goals]],
    "p": [[id, name, team, position group, [[match index, home 1/0, started 1/0, *stats], ...]]]}. A match from before
    stats version 2 carries only the first 5 stats (minutes, goals, assists, shots, shots on target). Players sorted by
    name; each one's matches oldest first; his team is the one he last played for."""
    since = (today - datetime.timedelta(days=PLAYER_DAYS)).isoformat()
    ms = sorted((m for m in matches.values() if m.get("date", "") >= since), key=lambda m: (m["date"], m["id"]))
    rows, idx = [], {}
    per = {}
    for i, m in enumerate(ms):
        rows.append([m["date"], m["lg"], m["home"]["abbr"], m["away"]["abbr"], m["home"].get("score"), m["away"].get("score")])
        full = (m.get("v") or 1) >= 2
        for p in m["players"]:
            pid = str(p.get("id"))
            if not pid or pid == "None":
                continue
            st = [p.get(k) or 0 for k in (PSTATS if full else PSTATS[:5])]
            st[0] = p.get("min")      # minutes can be unknown (None)
            e = per.setdefault(pid, {"n": p.get("n"), "team": "", "pos": {}, "g": []})
            e["n"] = p.get("n") or e["n"]
            e["team"] = m[p["ha"]]["abbr"]
            grp = pos_group(p.get("pos"))
            if grp:
                e["pos"][grp] = e["pos"].get(grp, 0) + 1
            e["g"].append([i, 1 if p["ha"] == "home" else 0, p.get("st") or 0] + st)
    plist = [[pid, e["n"], e["team"], max(e["pos"], key=e["pos"].get) if e["pos"] else "", e["g"]]
             for pid, e in per.items() if e["n"]]
    plist.sort(key=lambda x: (unicodedata.normalize("NFD", x[1]).lower(), x[0]))
    return {"gen": today.isoformat(), "stats": PSTATS, "leagues": soccer_data.LEAGUE_NAME, "m": rows, "p": plist}


def write_players(matches, today):
    """Writes PLAYERS_FILE when its contents changed (it's large, so an unchanged file isn't re-committed)."""
    doc = players_doc(matches, today)
    body = json.dumps({k: v for k, v in doc.items() if k != "gen"}, separators=(",", ":"), ensure_ascii=False)
    try:
        with open(PLAYERS_FILE, encoding="utf-8") as f:
            old = json.load(f)
        if json.dumps({k: v for k, v in old.items() if k != "gen"}, separators=(",", ":"), ensure_ascii=False) == body:
            return False
    except (OSError, ValueError):
        pass
    with open(PLAYERS_FILE, "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
    print(f"  {PLAYERS_FILE}: {len(doc['p'])} players, {len(doc['m'])} matches")
    return True
MODEL_V = 1
LOCK_MIN = 30             # as every sport (markets open ~60 minutes before kickoff: two or three passes see them)
VOID_AFTER_HOURS = 36     # a match with no result this long after its start (postponed, abandoned) is void
HORIZON_DAYS = 2          # the page shows matches this far ahead
P_SIDE = (0.005, 0.995)
# Value: No on 3+ goals, the one rule that held on both halves of the backtest, with the exchange's bid-ask
# 5c or tighter (the backtest's filter) and $25+ offered within 2c (depth.choose, as every sport).
VALUE_LINE, VALUE_SIDE, VALUE_MAX_SPREAD = 2.5, "under", 0.05
# Top 25 Surest, the NHL / MLB / tennis rule: up to TOP_N sides the model gives T_MIN_PROB+ with a live price
# ($25+ offered), ranked by the model's chance, one per player per match.
TOP_N = 25
T_MIN_PROB = 0.90


# ---------------------------------------------------------------- helpers
def http_json(url, timeout=30, tries=2):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(1 + i)
    raise err


def pkey(name):
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


def short_key(name):
    """First initial + last name, for names an exchange spells differently."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    parts = re.findall(r"[a-z]+", s)
    return (parts[0][:1] + parts[-1]) if len(parts) >= 2 else "".join(parts)


def parse_utc(s):
    try:
        t = datetime.datetime.fromisoformat((s or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def _f(v):
    if isinstance(v, dict):
        v = v.get("value")
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


class Names:
    """Exchange names -> (match, player id) among the starters of the given matches; a name two starters share is
    dropped rather than guessed."""

    def __init__(self, matches):
        self.full, self.short = {}, {}
        for m in matches:
            for pid, (name, start, _pos) in m["starters"].items():
                for d, k in ((self.full, pkey(name)), (self.short, short_key(name))):
                    d[k] = None if k in d else (m, pid)

    def find(self, name):
        return self.full.get(pkey(name)) or self.short.get(short_key(name))


# ---------------------------------------------------------------- exchanges
def fetch_kalshi(dates):
    """{(mid, pid, line): {"over", "under", "od", "ud", "sp", "ticker"}} is built later; this returns every open
    Kalshi goal rung: [{"player", "line", "date", "over", "under", "od", "ud", "sp", "ticker", "lg"}]."""
    import kalshi
    out, failed = [], 0
    for series, lg in KX_SERIES.items():
        cursor = ""
        try:
            for _ in range(5):
                time.sleep(kalshi.PACE)
                d = kalshi._get(f"/markets?series_ticker={series}&status=open&limit=1000" + (f"&cursor={cursor}" if cursor else ""))
                ms = d.get("markets") or []
                for m in ms:
                    k = kalshi.parse(m, "g")
                    if not k or k["date"] not in dates or k["line"] not in LINES:
                        continue
                    ya, yb = _f(m.get("yes_ask_dollars")), _f(m.get("yes_bid_dollars"))
                    k["sp"] = round(ya - yb, 3) if ya is not None and yb is not None else None
                    k["lg"] = lg
                    out.append(k)
                cursor = d.get("cursor") or ""
                if not cursor or not ms:
                    break
        except Exception as e:  # noqa: BLE001
            print(f"    kalshi {series}: skipped ({e})")
            failed += 1
    if failed == len(KX_SERIES):
        print("  kalshi: skipped (every soccer series failed)")
        return None
    print(f"  kalshi: {len(out)} soccer goal rungs open")
    return out


def fetch_polymarket(now, until):
    """Polymarket US player-goal markets in games starting between now and `until`:
    [{"slug", "player", "line", "start"}] (Yes = the player scores line + 0.5 or more)."""
    import depth
    a = (now - datetime.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    b = until.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        events = (http_json(PM_EVENTS.format(a=a, b=b), timeout=60) or {}).get("events") or []
    except Exception as e:  # noqa: BLE001
        print(f"  polymarket US soccer: skipped ({e})")
        return []
    want = []
    for ev in events:
        t = parse_utc(ev.get("startTime"))
        if t and now < t <= until and any(m.get("sportsMarketType") == "soccer_team_full_time_winner" for m in ev.get("markets") or []):
            want.append(ev.get("slug"))

    def one(slug):
        time.sleep(0.2)
        try:
            d = http_json(PM_EVENT.format(slug=slug), timeout=60) or {}
            return (d.get("event") or d).get("markets") or []
        except Exception:  # noqa: BLE001
            return []
    out = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for ms in ex.map(one, want):
            for m in ms:
                if m.get("sportsMarketType") != "soccer_player_goals" or m.get("closed"):
                    continue
                q = PM_Q.match(m.get("question") or "")
                line = _f(m.get("line"))
                if not q or line is None or line - 0.5 not in LINES:
                    continue
                depth.note_sides(m)
                out.append({"slug": m.get("slug"), "player": q.group(1).strip(), "line": line - 0.5,
                            "start": m.get("gameStartTime")})
    print(f"  polymarket US: {len(out)} soccer goal markets in {len(want)} game(s)")
    return out


def pm_books(slugs):
    import depth

    def one(slug):
        time.sleep(0.15)
        try:
            return slug, depth.pmus_book((http_json(PM_BOOK.format(slug=slug)) or {}).get("marketData") or {})
        except Exception:  # noqa: BLE001
            return slug, None
    with ThreadPoolExecutor(max_workers=6) as ex:
        return dict(ex.map(one, slugs))


# ---------------------------------------------------------------- model
def build_history(matches):
    H, S = M.History(), M.Starter()
    for m in M.matches_in_order(matches):
        H.add(m)
        S.add(m)
    return H, S


def probable_xi(matches, team_id):
    """A team's starters in its latest match: {pid: (name, starter, pos)} (the page's guess before lineups are out)."""
    last = None
    for m in matches.values():
        if team_id in (m["home"]["id"], m["away"]["id"]) and (last is None or (m["date"], m["id"]) > (last["date"], last["id"])):
            last = m
    if not last:
        return {}
    ha = "home" if last["home"]["id"] == team_id else "away"
    return {p["id"]: (p["n"], True, p.get("pos") or "") for p in last["players"] if p["ha"] == ha and p["st"]}


def team_goals(H, lg, tid, oid, home):
    att, _ = H.team_rates(lg, tid)
    _, dfn = H.team_rates(lg, oid)
    return H.league_avg(lg) * att * dfn * (H.cfg["home"] if home else 1 / H.cfg["home"])


def price_player(H, S, m, pid, ha, confirmed):
    """{p1, p2, p3, xm, rate} for one starter, or None for a player with no appearances in the history."""
    home = ha == "home"
    tid, oid = (m["home"]["id"], m["away"]["id"]) if home else (m["away"]["id"], m["home"]["id"])
    xm = S.minutes(pid, True) if confirmed else H.exp_minutes(pid)
    q1 = H.predict(m["lg"], pid, tid, oid, home, minutes=xm)
    if q1 is None:
        return None
    rate, _ = H.player_rate(pid)
    return {"p1": round(q1, 4), "p2": round(M.at_least(q1, 2), 4), "p3": round(M.at_least(q1, 3), 4),
            "xm": round(xm or 0), "rate": round(rate, 3)}


# ---------------------------------------------------------------- picks
def pick_locked(p, now=None):
    t = parse_utc(p.get("start"))
    return bool(p.get("lk")) or (t is not None and t <= (now or now_utc()) + datetime.timedelta(minutes=LOCK_MIN))


def load_picks():
    try:
        with open(PICKS_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    cols = d.get("cols") or []
    return [dict(zip(cols, row)) for row in d.get("picks", [])]


def save_picks(picks):
    doc = {"gen": datetime.date.today().isoformat(), "model": M.CFG, "cols": PICK_COLS,
           "picks": [[p.get(c) for c in PICK_COLS] for p in picks]}
    with open(PICKS_FILE, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"), ensure_ascii=False)


def pick_key(p):
    return (str(p.get("mid")), str(p.get("pid")), float(p.get("line") or 0), p.get("side"))


def value_ok(p):
    pr = p.get("price")
    return (pr is not None and not p.get("th") and float(p.get("line") or 0) == VALUE_LINE and p.get("side") == VALUE_SIDE
            and p.get("sp") is not None and p["sp"] <= VALUE_MAX_SPREAD)


def top_ok(p):
    return p.get("price") is not None and not p.get("th") and (p.get("prob") or 0) >= T_MIN_PROB


def assign_lists(picks, now=None):
    """Value ("V": every No on 3+ goals that passes value_ok) and Top 25 Surest ("T": one side per player per match,
    the highest chance, up to TOP_N with the locked ones counted) on pending, unlocked picks. Locked picks keep theirs."""
    open_ = [p for p in picks if p.get("res") is None and not pick_locked(p, now)]
    held = sum(1 for p in picks if p.get("res") is None and pick_locked(p, now) and "T" in (p.get("lists") or ""))
    best_t = {}
    for p in open_:
        p["lists"] = "V" if value_ok(p) else ""
        k = (str(p["mid"]), str(p["pid"]))
        if top_ok(p) and (k not in best_t or p["prob"] > best_t[k]["prob"]):
            best_t[k] = p
    for p in sorted(best_t.values(), key=lambda p: -p["prob"])[:max(0, TOP_N - held)]:
        p["lists"] = "T" + p["lists"]


def grade(p, by_mid, now):
    """hit / miss from ESPN's final: his goals (extra time counts, a shootout doesn't: ESPN's totalGoals, as both
    exchanges settle). A player who didn't start is void ("dnp"): both exchanges settle him at the last fair price.
    A match with no result VOID_AFTER_HOURS after its start is void. Returns True when it changed."""
    m = by_mid.get(str(p.get("mid")))
    if m is None:
        t = parse_utc(p.get("start"))
        if t and now - t > datetime.timedelta(hours=VOID_AFTER_HOURS):
            p["res"], p["actual"] = "dnp", None
            return True
        return False
    row = next((x for x in m["players"] if str(x["id"]) == str(p["pid"])), None)
    if row is None or not row.get("st"):
        p["res"], p["actual"] = "dnp", None
        return True
    p["actual"] = row["g"]
    over = row["g"] > float(p["line"])
    p["res"] = "hit" if over == (p["side"] == "over") else "miss"
    return True


def record(picks):
    import depth
    out = {}
    for p in picks:
        if p.get("res") not in ("hit", "miss"):
            continue
        for tag in ("A" + (p.get("lists") or "")):     # "A": every graded pick (the edge tracker's all-soccer)
            r = out.setdefault(tag, {"n": 0, "hit": 0, "priced": 0, "units": 0.0})
            r["n"] += 1
            r["hit"] += p["res"] == "hit"
            if p.get("price") and depth.real_price(p):
                r["priced"] += 1
                r["units"] += (1.0 / p["price"] - 1) if p["res"] == "hit" else -1
    for r in out.values():
        r["units"] = round(r["units"], 2)
    return out


def sides_for(m, pid, pr, kx, pm):
    """Both sides of every rung (1+, 2+, 3+) the exchanges list for one starter: [{line, side, prob, pp, pd, kp, kd,
    sp_p, sp_k, _ps, _kt}]. kx: {line: Kalshi rung}; pm: {line: (Polymarket market, book)}."""
    out = []
    for line in LINES:
        k, pb = kx.get(line), pm.get(line)
        if not k and not pb:
            continue
        over = pr["p%d" % int(line + 0.5)]
        for side, prob in (("over", over), ("under", 1 - over)):
            s = {"line": line, "side": side, "prob": round(min(P_SIDE[1], max(P_SIDE[0], prob)), 4)}
            if k and k.get("tradeable"):
                px = k["over"] if side == "over" else k["under"]
                if px is not None:
                    s.update(kp=round(px, 3), kd=k["od"] if side == "over" else k["ud"], sp_k=k.get("sp"), _kt=k["ticker"])
            if pb and pb[1]:
                import depth
                bk, slug = pb[1], pb[0]["slug"]
                px = bk.get("ask") if side == "over" else (None if bk.get("bid") is None else 1 - bk["bid"])
                if depth.side_ok(slug, side) and px is not None and 0.02 < px < 0.98:
                    sp = round(bk["ask"] - bk["bid"], 3) if bk.get("ask") is not None and bk.get("bid") is not None else None
                    s.update(pp=round(px, 3), pd=bk.get(side), sp_p=sp, _ps=slug)
            if s.get("kp") is not None or s.get("pp") is not None:
                out.append(s)
    return out


def update_picks(picks, fixtures, H, S, now, by_mid, kx_all, pm_all, books, hold=False):
    """Grade, then record or refresh every priced side of every starter in every match that hasn't locked."""
    import depth
    today = (now - datetime.timedelta(hours=5)).date().isoformat()
    graded = sum(grade(p, by_mid, now) for p in picks if p.get("res") is None)
    have = {pick_key(p): p for p in picks}
    added, seen, read = 0, set(), set()
    ready = [m for m in fixtures if m["confirmed"] and not m["locked"]]
    names = Names(ready)
    kx = {}            # (mid, pid) -> {line: rung}
    for k in kx_all or []:
        hit = names.find(k["player"])
        if hit and abs((datetime.date.fromisoformat(k["date"]) - datetime.date.fromisoformat(hit[0]["et"])).days) <= 1:
            kx.setdefault((hit[0]["mid"], hit[1]), {})[k["line"]] = k
    pm = {}            # (mid, pid) -> {line: (market, book)}
    for x in pm_all or []:
        hit = names.find(x["player"])
        t = parse_utc(x.get("start"))
        if hit and t and abs((t - parse_utc(hit[0]["start"])).total_seconds()) <= 1800:
            pm.setdefault((hit[0]["mid"], hit[1]), {})[x["line"]] = (x, books.get(x["slug"]))
    if hold:
        ready = []
    for m in ready:
        read.add(m["mid"])
        for pid, (name, _st, pos) in m["starters"].items():
            ha = m["side_of"][pid]
            pr = m["priced"].get(pid)
            if not pr:
                continue
            for s in sides_for(m, pid, pr, kx.get((m["mid"], pid), {}), pm.get((m["mid"], pid), {})):
                key = (m["mid"], pid, float(s["line"]), s["side"])
                seen.add(key)
                p = have.get(key)
                if p is None:
                    me, opp = (m["home"], m["away"]) if ha == "home" else (m["away"], m["home"])
                    p = {"src": "live", "gid": f"{m['lg']}-{m['mid']}", "mid": m["mid"], "date": today, "lg": m["lg"],
                         "pid": pid, "player": name, "team": me["abbr"], "opp": opp["abbr"], "ha": ha, "pos": pos,
                         "stat": "g", "line": s["line"], "side": s["side"], "res": None, "mv": MODEL_V, "lists": ""}
                    picks.append(p)
                    have[key] = p
                    added += 1
                elif p.get("res") is not None or pick_locked(p, now):
                    continue
                p.update(prob=s["prob"], start=m["start"], rate=pr["rate"], xm=pr["xm"],
                         pp=s.get("pp"), pd=s.get("pd"), kp=s.get("kp"), kd=s.get("kd"))
                p["_ps"], p["_kt"] = s.get("_ps"), s.get("_kt")
                depth.choose(p)
                p["sp"] = s.get("sp_p") if p.get("vn") == "P" else s.get("sp_k") if p.get("vn") == "K" else None
                if p.get("price") is not None:
                    if p.get("px0") is None:
                        p["px0"] = p["price"]
                    p["pxc"] = p["price"]
    # a pending side no exchange lists any more loses its prices (it can't be bought at the last one seen)
    for p in picks:
        if p.get("res") is None and str(p["mid"]) in read and not pick_locked(p, now) and pick_key(p) not in seen:
            p.update(pp=None, pd=None, kp=None, kd=None, sp=None)
            depth.choose(p)
    assign_lists(picks, now)
    locked = 0
    for p in picks:
        t = parse_utc(p.get("start"))
        if p.get("res") is None and not p.get("lk") and t and t <= now + datetime.timedelta(minutes=LOCK_MIN):
            p["lk"] = now.strftime("%Y-%m-%dT%H:%MZ")
            locked += 1
    return graded, added, locked


# ---------------------------------------------------------------- the page's data
def player_form(H, pid, n=5):
    """[[minutes, goals], ...] for his last n appearances, oldest first."""
    return [[r[0], r[1]] for r in (H.player.get(pid) or [])[-n:]]


def match_card(m, H):
    xi = []
    for pid, (name, _st, pos) in m["starters"].items():
        pr = m["priced"].get(pid)
        if not pr:
            continue
        xi.append(dict(pr, id=pid, n=name, t=m["side_of"][pid], pos=pos, f=player_form(H, pid)))
    xi.sort(key=lambda x: -x["p1"])
    return {"mid": m["mid"], "lg": m["lg"], "lgn": soccer_data.LEAGUE_NAME.get(m["lg"], m["lg"]), "start": m["start"],
            "state": m["state"], "locked": m["locked"], "confirmed": m["confirmed"],
            "home": {k: m["home"].get(k) for k in ("id", "abbr", "name")}, "away": {k: m["away"].get(k) for k in ("id", "abbr", "name")},
            "xg": [round(m["xg"][0], 2), round(m["xg"][1], 2)], "players": xi}


def main():
    import depth
    import kalshi
    now = now_utc()
    today = (now - datetime.timedelta(hours=5)).date()
    matches = soccer_data.load_results(today)
    if not matches:
        print("  soccer history: empty (run `python soccer_data.py backfill` once) — skipped")
        return
    try:
        write_players(matches, today)
    except Exception as e:  # noqa: BLE001 — the Player tab's file never stops the board
        print(f"  {PLAYERS_FILE}: skipped ({e})")
    H, S = build_history(matches)
    print(f"  soccer model: {len(matches)} matches, {len(H.player)} players")
    horizon = now + datetime.timedelta(days=HORIZON_DAYS)
    fixtures = []
    for f in soccer_data.fixtures(today, now):
        t = parse_utc(f["start"])
        if not t or t > horizon or t < now - datetime.timedelta(hours=3):
            continue
        f["start"] = t.strftime("%Y-%m-%dT%H:%MZ")
        f["et"] = kalshi.et_date(f["start"])
        f["locked"] = f["state"] != "pre" or t <= now + datetime.timedelta(minutes=LOCK_MIN)
        lu = f["lineup"]
        f["confirmed"] = f["home"]["id"] in lu and f["away"]["id"] in lu
        f["starters"], f["side_of"] = {}, {}
        for ha in ("home", "away"):
            tid = f[ha]["id"]
            xi = {pid: v for pid, v in lu[tid].items() if v[1]} if f["confirmed"] else probable_xi(matches, tid)
            for pid, v in xi.items():
                f["starters"][pid] = v
                f["side_of"][pid] = ha
        f["priced"] = {pid: pr for pid in f["starters"]
                       if (pr := price_player(H, S, f, pid, f["side_of"][pid], f["confirmed"]))}
        f["xg"] = (team_goals(H, f["lg"], f["home"]["id"], f["away"]["id"], True),
                   team_goals(H, f["lg"], f["away"]["id"], f["home"]["id"], False))
        fixtures.append(f)
    ready = [f for f in fixtures if f["confirmed"] and not f["locked"]]
    print(f"  fixtures: {len(fixtures)} in the next {HORIZON_DAYS} days, {len(ready)} with lineups out and not locked")
    kx_all, pm_all, books = None, [], {}
    if ready:
        dates = {d for f in ready for d in (f["et"], (datetime.date.fromisoformat(f["et"]) + datetime.timedelta(days=1)).isoformat())}
        kx_all = fetch_kalshi(dates)
        pm_all = fetch_polymarket(now, max(parse_utc(f["start"]) for f in ready) + datetime.timedelta(minutes=5))
        books = pm_books([x["slug"] for x in pm_all]) if pm_all else {}
    picks = load_picks()
    by_mid = {m["id"]: m for m in matches.values()}
    graded, added, locked = update_picks(picks, fixtures, H, S, now, by_mid, kx_all, pm_all, books)
    save_picks(picks)
    print(f"  {PICKS_FILE}: {len(picks)} pick(s), graded {graded}, added {added}, locked {locked}, "
          f"{sum(1 for p in picks if p.get('res') is None and 'V' in (p.get('lists') or ''))} value spot(s) pending")
    db = {"gen": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "sport": "soccer", "thru": max(m["date"] for m in matches.values()),
          "model": dict(M.CFG, pMax=M.P_MAX, lockMin=LOCK_MIN),
          "leagues": soccer_data.LEAGUE_NAME,
          "matches": [match_card(f, H) for f in sorted(fixtures, key=lambda f: f["start"])],
          "record": record(picks),
          "links": depth.exchange_links(picks, pick_locked),
          "players": []}
    payload = json.dumps(db, separators=(",", ":"), ensure_ascii=False)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        f.write(payload)
    print(f"  {DATA_FILE}: {len(db['matches'])} matches, {len(payload)} bytes")
    if os.path.exists(TEMPLATE):
        with open(TEMPLATE, encoding="utf-8") as f:
            template = f.read()
        if "__SOCCERDATA__" not in template:
            print(f"  WARNING: {TEMPLATE} missing __SOCCERDATA__ placeholder — not writing {PAGE}")
        else:
            with open(PAGE, "w", encoding="utf-8") as f:
                f.write(template.replace("__SOCCERDATA__", payload))
            print(f"  {PAGE}: written")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 — never fails the deploy (update_pass.sh)
        import traceback
        traceback.print_exc()
        print(f"Soccer build failed: {type(e).__name__}: {e}")
    sys.exit(0)
