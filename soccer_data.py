"""Prop Streak Lab: soccer match history, fixtures and lineups from ESPN's public site API (no key).

History lives in soccer_results/<YYYY-MM>.json, one file a month ({event id: match}), so an update rewrites only the
current month. A match keeps its league, date, teams, score, and every player who played with minutes, goals,
assists, shots and shots on target, and (since Dec 12, 2026, stats version "v": 2) saves, goals conceded, fouls committed
and suffered, yellow and red cards and offsides, for the page's Player tab (ESPN has no passes per player). Older matches
are re-read REFRESH_BUDGET a run, newest first, until every one has them (refresh_stats). ESPN's summary has no minutes stat, so minutes come from the substitution clocks
(and a red card); a match that went to extra time counts 120.

  load_results(today)       -> {event id: match}: every month on disk, plus newly finished matches (last DAYS_BACK days)
  backfill(today, budget)   -> the same, filling any missing history from HISTORY_START (a one-time job)
  fixtures(today)           -> upcoming and live matches in the next DAYS_AHEAD days, with lineups once ESPN has them

Standard library only. Never fatal: an unreadable league or match is skipped and retried next run.
"""
import datetime
import glob
import json
import os
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = {"Accept": "application/json", "User-Agent": "prop-streak-lab/2.0 (+https://propstreaklab.com)"}
BASE = "https://site.web.api.espn.com/apis/site/v2/sports/soccer/{lg}/"   # the host the tennis builder uses (site.api refuses our User-Agent)
LEAGUES = {                     # ESPN code -> our short name
    "uefa.champions": "UCL", "eng.1": "EPL", "esp.1": "LaLiga", "ita.1": "SerieA", "ger.1": "Bundesliga",
    "fra.1": "Ligue1", "usa.1": "MLS", "uefa.europa": "UEL",
}
LEAGUE_NAME = {"UCL": "Champions League", "EPL": "Premier League", "LaLiga": "La Liga", "SerieA": "Serie A",
               "Bundesliga": "Bundesliga", "Ligue1": "Ligue 1", "MLS": "MLS", "UEL": "Europa League"}
FOLDER = "soccer_results"
HISTORY_START = datetime.date(2025, 7, 1)   # last season's start: enough for every player's recent form
DAYS_BACK = 4                               # each run re-reads this many days for newly finished matches
DAYS_AHEAD = 2                              # fixtures this far ahead
LINEUP_MIN = 90                             # a match's summary is read for lineups from this long before kickoff
WORKERS = 8
STATS_V = 2                                 # a match's stats version: 2 adds saves, goals conceded, fouls, cards, offsides
REFRESH_BUDGET = 250                        # older matches re-read per run until all are at STATS_V
EXTRA = (("sv", "saves"), ("gc", "goalsConceded"), ("fc", "foulsCommitted"), ("fs", "foulsSuffered"),
         ("yc", "yellowCards"), ("rc", "redCards"), ("off", "offsides"))   # our key, ESPN's stat name


def get_json(url, timeout=30, tries=2):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(1 + i)
    raise err


def _minute(clock):
    m = re.match(r"(\d+)", clock or "")
    return int(m.group(1)) if m else None


def _teams(comp):
    out = {}
    for c in comp.get("competitors") or []:
        t = c.get("team") or {}
        sc = str(c.get("score") or "")
        out[c.get("homeAway")] = {"id": str(t.get("id")), "abbr": t.get("abbreviation"), "name": t.get("displayName"),
                                  "score": int(sc) if sc.isdigit() else None}
    return out


def parse_summary(lg, eid, d):
    """One finished match from ESPN's summary -> our trimmed row, or None when it isn't over or has no players."""
    comp = ((d.get("header") or {}).get("competitions") or [{}])[0]
    status = ((comp.get("status") or {}).get("type") or {})
    if not status.get("completed"):
        return None
    detail = (status.get("detail") or status.get("shortDetail") or "").upper()
    full = 120 if ("AET" in detail or "PEN" in detail) else 90
    teams = _teams(comp)
    if "home" not in teams or "away" not in teams:
        return None
    players = []
    for side in d.get("rosters") or []:
        ha = side.get("homeAway")
        for p in side.get("roster") or []:
            s = {x.get("name"): x.get("value") for x in p.get("stats") or []}
            if not s.get("appearances"):
                continue                      # an unused substitute
            subs = [_minute(pl["clock"]["displayValue"]) for pl in p.get("plays") or [] if pl.get("substitution") and pl.get("clock")]
            reds = [_minute(pl["clock"]["displayValue"]) for pl in p.get("plays") or [] if pl.get("redCard") and pl.get("clock")]
            on = 0 if p.get("starter") else (subs[0] if subs else None)
            off = full
            if p.get("subbedOut") and subs:
                off = subs[-1]
            if reds and reds[0] is not None:
                off = min(off, reds[0])
            mins = max(1, min(full, off) - on) if on is not None else None
            pos = (p.get("position") or {}).get("abbreviation") or ""
            players.append({"id": str((p.get("athlete") or {}).get("id")), "n": (p.get("athlete") or {}).get("displayName"),
                            "ha": ha, "pos": pos if pos != "SUB" else "", "st": 1 if p.get("starter") else 0, "min": mins,
                            "g": int(s.get("totalGoals") or 0), "a": int(s.get("goalAssists") or 0),
                            "sh": int(s.get("totalShots") or 0), "sot": int(s.get("shotsOnTarget") or 0),
                            **{k: int(s.get(name) or 0) for k, name in EXTRA}})
    if not players:
        return None
    return {"id": str(eid), "lg": LEAGUES.get(lg, lg), "date": (comp.get("date") or "")[:10], "full": full,
            "home": teams["home"], "away": teams["away"], "players": players, "v": STATS_V}


def scoreboard(lg, when):
    """[event] for a year ("2025"), a month ("202512") or a day ("20251208")."""
    return get_json(BASE.format(lg=lg) + f"scoreboard?dates={when}&limit=1000").get("events") or []


def boards(pairs):
    """{(lg, when): [event] or None (unreadable)} for many scoreboards at once."""
    def one(t):
        try:
            return t, scoreboard(*t)
        except Exception as e:  # noqa: BLE001
            print(f"  soccer {t[0]} {t[1]}: skipped ({e})")
            return t, None
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        return dict(ex.map(one, pairs))


# ---------------------------------------------------------------- history on disk
def read_months(folder=FOLDER):
    out = {}
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                out.update(json.load(f))
        except (OSError, ValueError) as e:
            print(f"  soccer history {path}: unreadable ({e}), skipped")
    return out


def write_months(matches, months, folder=FOLDER):
    """Rewrite only the given months' files (YYYY-MM)."""
    os.makedirs(folder, exist_ok=True)
    for mo in sorted(months):
        rows = {k: m for k, m in matches.items() if m["date"][:7] == mo}
        with open(os.path.join(folder, f"{mo}.json"), "w", encoding="utf-8") as f:
            json.dump(dict(sorted(rows.items())), f, separators=(",", ":"), ensure_ascii=False)


def _fetch(todo):
    def one(t):
        lg, eid = t
        try:
            return parse_summary(lg, eid, get_json(BASE.format(lg=lg) + f"summary?event={eid}"))
        except Exception:  # noqa: BLE001
            return None
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        return [r for r in ex.map(one, todo) if r]


def load_results(today, days_back=DAYS_BACK):
    """Every match on disk, plus any finished in the last days_back days that isn't yet (rewrites those months)."""
    matches = read_months()
    todo = []
    days = [(today - datetime.timedelta(days=i)).strftime("%Y%m%d") for i in range(days_back + 1)]
    for (lg, _), evs in boards([(lg, d) for lg in LEAGUES for d in days]).items():
        for e in evs or []:
            done = (((e.get("status") or {}).get("type") or {}).get("completed"))
            if done and str(e.get("id")) not in matches:
                todo.append((lg, str(e.get("id"))))
    new = _fetch(sorted(set(todo)))
    for r in new:
        matches[r["id"]] = r
    if new:
        write_months(matches, {r["date"][:7] for r in new})
    print(f"  soccer history: {len(matches)} matches (+{len(new)} finished this run)")
    refresh_stats(matches)
    return matches


ESPN_CODE = {short: code for code, short in LEAGUES.items()}


def refresh_stats(matches, budget=REFRESH_BUDGET):
    """Re-read up to `budget` stored matches older than STATS_V (newest first) so they carry every stat the Player tab
    shows; a match that can't be read keeps its old row and is tried again next run. Returns how many were updated."""
    old = sorted((m for m in matches.values() if (m.get("v") or 1) < STATS_V and m.get("lg") in ESPN_CODE),
                 key=lambda m: m["date"], reverse=True)
    if not old:
        return 0
    new = _fetch([(ESPN_CODE[m["lg"]], m["id"]) for m in old[:budget]])
    months = set()
    for r in new:
        if r["id"] in matches:
            months |= {matches[r["id"]]["date"][:7], r["date"][:7]}   # both, should the date have moved
            matches[r["id"]] = r
    if months:
        write_months(matches, months)
    print(f"  soccer stats refresh: {len(new)} match(es) updated, {len(old) - len(new)} still to re-read")
    return len(new)


def backfill(today, budget=1500):
    """Fill missing history from HISTORY_START (newest first, at most `budget` summaries). A one-time job:
    `python soccer_data.py backfill`."""
    matches = read_months()
    todo = []
    for lg in LEAGUES:
        for y in range(HISTORY_START.year, today.year + 1):
            try:
                evs = scoreboard(lg, str(y))
            except Exception as e:  # noqa: BLE001
                print(f"  soccer {lg} {y}: skipped ({e})")
                continue
            for e in evs:
                day = (e.get("date") or "")[:10]
                done = (((e.get("status") or {}).get("type") or {}).get("completed"))
                if done and HISTORY_START.isoformat() <= day <= today.isoformat() and str(e.get("id")) not in matches:
                    todo.append((day, lg, str(e.get("id"))))
    todo.sort(reverse=True)
    new = _fetch([(lg, eid) for _, lg, eid in todo[:budget]])
    for r in new:
        matches[r["id"]] = r
    write_months(matches, {r["date"][:7] for r in new})
    print(f"  soccer backfill: {len(matches)} matches (+{len(new)}, {max(0, len(todo) - budget)} still to fetch)")
    return matches


# ---------------------------------------------------------------- fixtures and lineups
def lineup(lg, eid):
    """{team id: {player id: (name, starter, position)}} from a match's summary, or {} before ESPN has the lineups."""
    try:
        d = get_json(BASE.format(lg=lg) + f"summary?event={eid}")
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for side in d.get("rosters") or []:
        tid = str((side.get("team") or {}).get("id"))
        rows = {str((p.get("athlete") or {}).get("id")): ((p.get("athlete") or {}).get("displayName"), bool(p.get("starter")),
                                                         ((p.get("position") or {}).get("abbreviation") or ""))
                for p in side.get("roster") or []}
        if sum(1 for _, s, _ in rows.values() if s) >= 11:
            out[tid] = rows
    return out


def fixtures(today, now):
    """Matches from yesterday to DAYS_AHEAD days out that haven't finished: {mid, lg, start, home, away, state,
    lineup} where lineup is lineup() for matches within LINEUP_MIN minutes of kickoff (or under way)."""
    out = []
    days = [(today + datetime.timedelta(days=i)).strftime("%Y%m%d") for i in range(-1, DAYS_AHEAD + 1)]
    for (lg, _), evs in boards([(lg, d) for lg in LEAGUES for d in days]).items():
        for e in evs or []:
            st = ((e.get("status") or {}).get("type") or {})
            if st.get("completed"):
                continue
            comp = (e.get("competitions") or [{}])[0]
            teams = _teams(comp)
            if "home" not in teams or "away" not in teams:
                continue
            out.append({"mid": str(e.get("id")), "lg": LEAGUES[lg], "espn": lg, "start": e.get("date"),
                        "home": teams["home"], "away": teams["away"], "state": st.get("state") or "pre", "lineup": {}})
    seen, uniq = set(), []
    for m in out:
        if m["mid"] not in seen:
            seen.add(m["mid"])
            uniq.append(m)
    soon = [m for m in uniq if _mins_to(m["start"], now) is not None and _mins_to(m["start"], now) <= LINEUP_MIN]
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for m, lu in zip(soon, ex.map(lambda m: lineup(m["espn"], m["mid"]), soon)):
            m["lineup"] = lu
    return sorted(uniq, key=lambda m: m["start"] or "")


def _mins_to(start, now):
    try:
        t = datetime.datetime.fromisoformat(str(start).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t - now).total_seconds() / 60


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["backfill"]:
        backfill(datetime.date.today(), int(sys.argv[2]) if len(sys.argv) > 2 else 1500)
    else:
        load_results(datetime.date.today())
