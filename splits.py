"""Research splits for the sport pages (display only: nothing here feeds the model or any list).

teammate_out: for each team, its key players this season and the team games each one missed
while on the team, so a page can show a player's hit rate with and without a teammate.
defense_by_pos: each team's per-game stats allowed to one position group, ranked,
so a page can show how a defense does against guards, forwards, centers (NBA) or forwards,
defensemen (NHL). The model's own defense factor still reads the whole-team numbers.
"""

import functools

PRIOR = 12.0   # games of last season blended into this one, as the builders' team defense


def _safe(fn):
    """A bug here costs the page these splits, never the build."""
    @functools.wraps(fn)
    def run(*a, **k):
        try:
            return fn(*a, **k)
        except Exception as e:  # noqa: BLE001
            print(f"  splits.{fn.__name__}: skipped ({e})")
            return {}
    return run


@_safe
def teammate_out(rows, cur_season, minutes="min", min_avg=20.0, min_games=5, top=8, rank_by=None, skip_pos=()):
    """{team: [{"id", "n", "m": avg minutes, "miss": [dates]}]} for this season.

    A key player is still on the team and has 5+ games for it this season averaging
    `min_avg`+ minutes (`skip_pos`, e.g. NHL goalies, left out); the `top` of them by
    minutes, or by per-game `rank_by` (e.g. NHL points), are kept.
    A game counts as missed when the team played and he had no row (or 0 minutes),
    from his first game for the team through his last, or through the team's latest
    game while the team is still his latest team (so a current injury shows up).
    """
    cur = [r for r in rows if r.get("season") == cur_season and r.get("team")]
    skip = {p.upper() for p in skip_pos}
    team_dates, played, latest = {}, {}, {}
    for r in cur:
        team_dates.setdefault(r["team"], set()).add(r["date"])
        if (r.get(minutes) or 0) > 0:
            played.setdefault((r["team"], r["pid"]), []).append(r)
        if r["pid"] not in latest or r["date"] >= latest[r["pid"]]["date"]:
            latest[r["pid"]] = r
    out = {}
    for (team, pid), games in played.items():
        if len(games) < min_games or (latest[pid].get("pos") or "").upper() in skip:
            continue
        avg = sum(g.get(minutes) or 0 for g in games) / len(games)
        if avg < min_avg:
            continue
        if latest[pid]["team"] != team:
            continue
        dates = sorted(g["date"] for g in games)
        have = set(dates)
        miss = sorted(d for d in team_dates[team] if d >= dates[0] and d not in have)
        key = sum(g.get(rank_by) or 0 for g in games) / len(games) if rank_by else avg
        out.setdefault(team, []).append({"id": pid, "n": latest[pid]["name"], "m": round(avg, 1),
                                         "miss": miss, "_k": key})
    for team in out:
        out[team].sort(key=lambda x: -x.pop("_k"))
        out[team] = out[team][:top]
    return out


@_safe
def defense_by_pos(rows, cur_season, stats, bucket):
    """{team: {group: {stat: {"a": allowed per game, "r": rank (1 = allows the most), "n"}}}}.

    `bucket(pos)` maps a player's position to its group (None = left out, e.g. goalies).
    Per game allowed = what that group scored against the team, over the team's games,
    blended toward last season by PRIOR games.
    """
    per = {}
    for r in rows:
        opp, g = r.get("opp"), bucket(r.get("pos"))
        if not opp or r.get("season") not in (cur_season, cur_season - 1):
            continue
        e = per.setdefault(opp, {}).setdefault(r["season"], {"games": set(), "sums": {}})
        e["games"].add(r.get("gid") or r["date"])
        if g:
            s = e["sums"].setdefault(g, {})
            for sk in stats:
                s[sk] = s.get(sk, 0) + (r.get(sk) or 0)
    allowed = {}
    for team, seasons in per.items():
        cur = seasons.get(cur_season, {"games": set(), "sums": {}})
        prev = seasons.get(cur_season - 1, {"games": set(), "sums": {}})
        gc, gp = len(cur["games"]), len(prev["games"])
        groups = set(cur["sums"]) | set(prev["sums"])
        for g in groups:
            for sk in stats:
                pa = prev["sums"].get(g, {}).get(sk, 0) / gp if gp else None
                if gc == 0 and pa is None:
                    continue
                ca = cur["sums"].get(g, {}).get(sk, 0)
                a = ca / gc if pa is None else pa if gc == 0 else (ca + PRIOR * pa) / (gc + PRIOR)
                allowed.setdefault(g, {}).setdefault(sk, []).append((team, a))
    out = {}
    for g, by in allowed.items():
        for sk, vals in by.items():
            vals.sort(key=lambda x: x[1], reverse=True)
            for i, (t, a) in enumerate(vals):
                out.setdefault(t, {}).setdefault(g, {})[sk] = {"a": round(a, 1), "r": i + 1, "n": len(vals)}
    return out


def nba_group(pos):
    p = (pos or "").upper()
    return "G" if p in ("G", "PG", "SG") else "F" if p in ("F", "SF", "PF") else "C" if p == "C" else None


def nhl_group(pos):
    p = (pos or "").upper()
    return "F" if p in ("C", "LW", "RW", "F") else "D" if p == "D" else None
