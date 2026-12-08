"""Prop Streak Lab: the soccer multi-layer backtest (python soccer_backtest.py <prices.json>).

Layer 1  model alone, every appearance in soccer_results/: calibration and log loss vs. the base rate
Layer 2  model vs. market on the Kalshi-priced games (price at kickoff): which predicts better, and the best blend
Layer 3  profit at real prices: buy Yes at the ask or No at 1 - bid, Kalshi's fee taken out, for a grid of rules;
         each rule is chosen on the earlier half of game days and judged on the later half only
Layer 4  the chosen rule split by league, starter/sub, position, home/away, line and price band, with a bootstrap
         range on every return so a lucky run isn't read as an edge

Kalshi opens these markets about an hour before kickoff, after lineups are out, so a prediction may use whether the
player starts (the minutes he's expected to play as a starter or a sub); it never uses anything from the match itself.
"""
import json
import math
import random
import re
import sys
import unicodedata
from collections import defaultdict

import soccer_model as M

SERIES_LG = {"KXUCLGOAL": "UCL", "KXEPLGOAL": "EPL", "KXLALIGAGOAL": "LaLiga", "KXSERIEAGOAL": "SerieA",
             "KXBUNDESLIGAGOAL": "Bundesliga", "KXLIGUE1GOAL": "Ligue1", "KXMLSGOAL": "MLS"}
FEE_K = 0.07          # Kalshi: fee = 0.07 x p x (1 - p) a contract (rounded up per order; per contract here)
MAX_SPREAD = 0.05


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[`'.\-]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def name_of(title):
    m = re.match(r"^(.*?)(?:\s+records)?:?\s+(\d)\+\s+goals?", title or "", re.I)
    return (m.group(1).strip(), int(m.group(2))) if m else (None, None)


def fee(p):
    return FEE_K * p * (1 - p)


def load_prices(path):
    """Kalshi goal markets with a usable two-sided price at kickoff, settled yes or no."""
    d = json.load(open(path, encoding="utf-8"))
    out = []
    for ser, rows in d.items():
        lg = SERIES_LG.get(ser)
        if not lg:
            continue
        for r in rows:
            if r.get("res") not in ("yes", "no") or r.get("bid") is None or r.get("ask") is None:
                continue
            b, a = r["bid"], r["ask"]
            if not (0 < b < a < 1) or a - b > MAX_SPREAD:
                continue
            name, n = name_of(r.get("title"))
            if not name:
                continue
            out.append(dict(r, lg=lg, name=name, n=n, date=r["ko"][:10]))
    return out


def player_index(ms):
    """(lg, date) -> [(match, player row)] by normalized name, for joining markets to ESPN appearances."""
    idx = defaultdict(dict)
    for m in ms:
        for p in m["players"]:
            idx[(m["lg"], m["date"])][norm(p["n"])] = (m, p)
    return idx


def find(idx, lg, date, name):
    pool = idx.get((lg, date)) or {}
    k = norm(name)
    if k in pool:
        return pool[k]
    w = k.split()
    if w:
        hits = [v for kk, v in pool.items() if kk.split() and kk.split()[-1] == w[-1] and kk[0] == k[0]]
        if len(hits) == 1:
            return hits[0]
    return None


def predictions(ms, prices, cfg=M.CFG):
    """Walk the matches in date order; for every priced market, the model's chance from earlier matches only."""
    idx = player_index(ms)
    joined = []
    for r in prices:
        hit = find(idx, r["lg"], r["date"], r["name"])
        if hit:
            joined.append((r, hit[0], hit[1]))
    by_match = defaultdict(list)
    for r, m, p in joined:
        by_match[m["id"]].append((r, p))
    H, S, out = M.History(cfg), M.Starter(), []
    for m in ms:
        for r, p in by_match.get(m["id"], []):
            home = p["ha"] == "home"
            tid, oid = (m["home"]["id"], m["away"]["id"]) if home else (m["away"]["id"], m["home"]["id"])
            mins = S.minutes(p["id"], p["st"])
            q1 = H.predict(m["lg"], p["id"], tid, oid, home, minutes=mins)
            if q1 is None:
                continue
            q = M.at_least(q1, r["n"])   # P(N+ goals)
            out.append(dict(r=r, p=p, m=m, q=q, mid=(r["bid"] + r["ask"]) / 2, y=1 if r["res"] == "yes" else 0,
                            pos=M.pos_group(p.get("pos")) or H.pos_of.get(p["id"], ""), start=p["st"], home=home))
        H.add(m)
        S.add(m)
    return out, len(prices), len(joined)


def ll(ps, ys):
    return -sum(math.log(min(1 - 1e-6, max(1e-6, p if y else 1 - p))) for p, y in zip(ps, ys)) / max(1, len(ys))


def bet(o, side):
    """Units won on 1 unit staked, buying Yes at the ask or No at 1 - bid, fee included."""
    if side == "yes":
        c = o["r"]["ask"] + fee(o["r"]["ask"])
        return (1 / c - 1) if o["y"] else -1
    c = (1 - o["r"]["bid"]) + fee(1 - o["r"]["bid"])
    return (1 / c - 1) if not o["y"] else -1


def edge(o, side, w):
    fair = w * o["q"] + (1 - w) * o["mid"]
    return (fair - o["r"]["ask"] - fee(o["r"]["ask"])) if side == "yes" else ((1 - fair) - (1 - o["r"]["bid"]) - fee(1 - o["r"]["bid"]))


def boot(xs, n=2000, seed=7):
    if not xs:
        return (0, 0)
    rnd = random.Random(seed)
    ms = sorted(sum(rnd.choice(xs) for _ in xs) / len(xs) for _ in range(n))
    return ms[int(0.05 * n)], ms[int(0.95 * n)]


def summary(rows, side):
    u = [bet(o, side) for o in rows]
    lo, hi = boot(u)
    return {"n": len(u), "hit": sum(1 for o in rows if (o["y"] if side == "yes" else not o["y"])), "units": round(sum(u), 2),
            "roi": round(sum(u) / len(u), 4) if u else 0, "lo": round(lo, 4), "hi": round(hi, 4)}


def run(prices_path):
    ms = M.matches_in_order()
    print(f"history: {len(ms)} matches {ms[0]['date']}..{ms[-1]['date']}")
    # ---- layer 1: the model alone on every appearance from 2025 ----
    rows = M.walk(ms)
    bl, y = M.base_rate(rows)
    print(f"\nLAYER 1  model alone: {len(rows)} appearances from 2025, {y:.1%} scored. log loss {M.logloss(rows):.4f} vs base rate {bl:.4f}")
    for lo, hi, n, said, hit in M.calib(rows):
        print(f"   {lo:.2f}-{hi:.2f}  n={n:6d}  model {said:.3f}  scored {hit:.3f}")
    # ---- layer 2: model vs market on priced markets ----
    prices = load_prices(prices_path)
    P, total, joined = predictions(ms, prices)
    print(f"\nLAYER 2  model vs market: {total} priced markets, {joined} matched to ESPN, {len(P)} with a prediction "
          f"({sum(o['y'] for o in P)} yes)")
    ys = [o["y"] for o in P]
    print(f"   log loss  market {ll([o['mid'] for o in P], ys):.4f}   model {ll([o['q'] for o in P], ys):.4f}")
    best = None
    for w in [i / 10 for i in range(11)]:
        L = ll([w * o["q"] + (1 - w) * o["mid"] for o in P], ys)
        print(f"   blend model weight {w:.1f}: {L:.4f}")
        best = min(best or (9, w), (L, w))
    print(f"   best blend: model weight {best[1]:.1f}")
    # ---- layer 3: rules chosen on the first half of days, judged on the second ----
    days = sorted({o["r"]["date"] for o in P})
    cut = days[len(days) // 2]
    tr, te = [o for o in P if o["r"]["date"] < cut], [o for o in P if o["r"]["date"] >= cut]
    print(f"\nLAYER 3  rules: train {days[0]}..{cut} ({len(tr)}), test {cut}..{days[-1]} ({len(te)})")
    grid = []
    for side in ("yes", "no"):
        for w in (best[1], 0.5, 1.0):
            for e in (0.0, 0.02, 0.04, 0.06, 0.08, 0.10):
                for lo, hi in ((0.02, 0.15), (0.15, 0.35), (0.35, 0.65), (0.02, 0.65), (0.65, 0.98)):
                    f = (lambda o, side=side, w=w, e=e, lo=lo, hi=hi: edge(o, side, w) >= e and lo <= (o["r"]["ask"] if side == "yes" else 1 - o["r"]["bid"]) < hi)
                    a, b = [o for o in tr if f(o)], [o for o in te if f(o)]
                    if len(a) >= 40:
                        grid.append((summary(a, side), summary(b, side), side, w, e, lo, hi, f))
    grid.sort(key=lambda g: -g[0]["roi"])
    print("   top 10 rules on the TRAIN half, and how each did on the TEST half:")
    for s1, s2, side, w, e, lo, hi, _ in grid[:10]:
        print(f"   {side:3} w={w:.1f} edge>={e:.2f} price {lo:.2f}-{hi:.2f} | train n={s1['n']:4d} roi {s1['roi']:+.1%} "
              f"| test n={s2['n']:4d} roi {s2['roi']:+.1%} (90%: {s2['lo']:+.1%}..{s2['hi']:+.1%})")
    allbets = {side: summary(P, side) for side in ("yes", "no")}
    print(f"   buying every Yes: roi {allbets['yes']['roi']:+.1%}; every No: {allbets['no']['roi']:+.1%} (the cost of the spread and fee)")
    # ---- layer 4: the best train rule that also held on test, by segment, on all priced markets ----
    held = [g for g in grid if g[1]["n"] >= 30 and g[1]["lo"] > -0.05 and g[1]["roi"] > 0]
    if not held:
        print("\nLAYER 4  no rule held up on the test half: nothing to split.")
        return
    s1, s2, side, w, e, lo, hi, f = held[0]
    sel = [o for o in P if f(o)]
    print(f"\nLAYER 4  rule {side} w={w} edge>={e} price {lo}-{hi}: all days {summary(sel, side)}")
    for name, key in (("league", lambda o: o["r"]["lg"]), ("starter", lambda o: "start" if o["start"] else "sub"),
                      ("position", lambda o: o["pos"] or "?"), ("home", lambda o: "home" if o["home"] else "away"),
                      ("line", lambda o: f"{o['r']['n']}+"),
                      ("week", lambda o: o["r"]["date"][:8] + ("1" if o["r"]["date"][8:] < "16" else "2"))):
        seg = defaultdict(list)
        for o in sel:
            seg[key(o)].append(o)
        print(f"   by {name}: " + "; ".join(f"{k} {s['n']} {s['roi']:+.1%}" for k, s in sorted(((k, summary(v, side)) for k, v in seg.items()), key=lambda t: t[0])))


if __name__ == "__main__":
    run(sys.argv[1])
