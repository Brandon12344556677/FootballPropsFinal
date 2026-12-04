#!/usr/bin/env python3
"""
The weight review behind the team dashboard's Rules tab (model_rules.py writes it into team/model_rules.enc).

For each sport it takes the graded live picks from the current model version (the "mv" column equal to the
builder's MODEL_V, so weights are judged on the model that runs today), each priced at the price it locked at
(depth.real_price, as build_record.py does: no real price, no units), and splits them by ET game day: the first
TRAIN_SHARE of the days fit, the later days test. A change is only recommended when the version fitted on the
earlier days also does better on the later days, by enough to matter (MIN_GAIN log loss, MIN_TEST picks).

What it can judge from the record alone (no game logs):
  - stretch: is the chance over- or under-confident? Fits p' = sigmoid(b * logit(p)) (b < 1 = overconfident).
  - blend:   the fair-chance weight w in  w * model + (1 - w) * price  (build_today.fair_weight, pooled across
             sports) fitted for this sport alone.
  - context: the game-context scale each pick recorded ("adj"). Adds c * side * log(adj) to the chance's log-odds:
             c < 0 means the context factors moved the chance too far, c > 0 not far enough.
  - sample:  how the chance did by effective games (neff), the shrink-to-50% and minimum-sample rules.
  - lists:   Value, Top 25 and every priced pick by edge (chance - price) and by price, flat 1-unit bets.
Standard library only. Run it to print the review:  python rules_review.py
"""
import datetime, json, math, os, sys

import build_record
import build_today
import depth

FILES = [("nfl", "picks.json"), ("nba", "nba_picks.json"), ("nhl", "nhl_picks.json"),
         ("mlb", "mlb_picks.json"), ("tennis", "tennis_picks.json")]
TRAIN_SHARE = 0.6      # the first 60% of game days fit; the later 40% test
MIN_GAIN = 0.001       # log loss a change must save on the later days to be recommended
MIN_TEST = 400         # graded picks the later days need before anything is recommended
MIN_RULE_N = 50        # priced picks a candidate list rule needs on the later days
RULE_PROOF_N = 300      # ...and this many before a winning candidate is called a change, not a lead
MIN_LIST_N = 50        # priced picks a list needs on each side of the split before it is called winning or losing
EDGE_BINS = [(-1.0, 0.0), (0.0, 0.05), (0.05, 0.10), (0.10, 0.15), (0.15, 0.20), (0.20, 1.0)]
PRICE_BINS = [(0.0, 0.30), (0.30, 0.45), (0.45, 0.60), (0.60, 0.75), (0.75, 0.90), (0.90, 1.0)]
NEFF_BINS = [(0, 10), (10, 20), (20, 40), (40, 10 ** 6)]
EPS = 1e-4


def model_v(sport):
    """The builder's current MODEL_V (read from the source, so the builders aren't imported here)."""
    path = {"nfl": "build.py", "nba": "build_nba.py", "nhl": "build_nhl.py", "mlb": "build_mlb.py",
            "tennis": "build_tennis.py"}[sport]
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("MODEL_V"):
                return int(line.split("=")[1].split("#")[0])
    return None


def rows(sport, doc, mv=None):
    """Graded live picks as small dicts: day (ET), y (1 hit / 0 miss), p (chance of the side picked),
    px (lock price as a fraction, None if not real), side, lists, adj, neff, stat, and v (fits today's Value rule)."""
    cols = doc.get("cols") or []
    cents = 100.0 if sport == "nfl" else 1.0
    out = []
    for r in doc.get("picks") or []:
        p = dict(zip(cols, r))
        if p.get("src") != "live" or p.get("res") not in ("hit", "miss") or p.get("prob") is None:
            continue
        if mv is not None and p.get("mv") != mv:
            continue
        if sport in build_record.UNCHECKED and depth.unchecked(p):
            continue
        t = build_today.parse_start(p.get("start"))
        day = t.astimezone(build_today.ET).date().isoformat() if t else str(p.get("date") or "")
        if not day:
            continue
        lists = p.get("lists") or ""
        px = p["price"] / cents if p.get("price") and depth.real_price(p) else None
        vp = dict(p, price=px) if sport == "nba" else p          # nba value_fits reads a fraction
        out.append({"day": day, "y": 1 if p["res"] == "hit" else 0,
                    "p": min(1 - EPS, max(EPS, float(p["prob"]))), "px": px, "side": p.get("side"),
                    "lists": lists, "v": "V" in lists and build_today.value_fits(sport, vp),
                    "adj": p.get("adj"), "neff": p.get("neff"), "stat": p.get("stat"),
                    "open": not p.get("th") and not p.get("hd")})
    return out


def split(rs):
    days = sorted({r["day"] for r in rs})
    if len(days) < 5:
        return None
    cut = days[int(len(days) * TRAIN_SHARE)]
    return ([r for r in rs if r["day"] < cut], [r for r in rs if r["day"] >= cut],
            {"train": [days[0], max(d for d in days if d < cut)], "test": [cut, days[-1]]})


def logit(p):
    p = min(1 - EPS, max(EPS, p))
    return math.log(p / (1 - p))


def sig(x):
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def ll(pairs):
    """Mean log loss of [(chance, outcome)]."""
    if not pairs:
        return None
    s = 0.0
    for q, y in pairs:
        q = min(1 - EPS, max(EPS, q))
        s -= math.log(q if y else 1 - q)
    return s / len(pairs)


def brier(pairs):
    return sum((q - y) ** 2 for q, y in pairs) / len(pairs) if pairs else None


def grid_fit(lo, hi, steps, score):
    """The value in [lo, hi] (steps+1 points, then refined once around the best) that minimizes score."""
    pts = [lo + (hi - lo) * i / steps for i in range(steps + 1)]
    best = min(pts, key=score)
    d = (hi - lo) / steps
    pts = [best - d + 2 * d * i / 20 for i in range(21)]
    return min((x for x in pts if lo <= x <= hi), key=score)


def r3(x, n=4):
    return None if x is None else round(x, n)


def verdict(before, after, n_test, gain=MIN_GAIN):
    if before is None or after is None or n_test < MIN_TEST:
        return "not enough"
    return "change" if before - after >= gain else "keep"


# ---------------------------------------------------------------------------
def check_stretch(tr, te):
    """Over/under-confidence: p' = sigmoid(b * logit p), b fitted on the earlier days."""
    def sc(rs, b):
        return ll([(sig(b * logit(r["p"])), r["y"]) for r in rs])
    b = grid_fit(0.3, 1.5, 24, lambda x: sc(tr, x))
    bt = grid_fit(0.3, 1.5, 24, lambda x: sc(te, x))
    before, after = sc(te, 1.0), sc(te, b)
    return {"key": "stretch", "fit": round(b, 2), "fitTest": round(bt, 2), "now": 1.0,
            "test": [r3(before), r3(after)], "n": [len(tr), len(te)],
            "said": r3(sum(r["p"] for r in te) / len(te)) if te else None,
            "hit": r3(sum(r["y"] for r in te) / len(te)) if te else None,
            "verdict": verdict(before, after, len(te))}


def check_blend(tr, te, w_now):
    """The fair-chance weight w * model + (1 - w) * lock price, fitted for this sport (Brier, as fair_weight)."""
    tr = [r for r in tr if r["px"]]
    te = [r for r in te if r["px"]]
    if not tr or not te:
        return {"key": "blend", "verdict": "not enough", "n": [len(tr), len(te)], "now": w_now}
    def pairs(rs, w):
        return [(w * r["p"] + (1 - w) * r["px"], r["y"]) for r in rs]
    w = grid_fit(0.0, 1.0, 20, lambda x: brier(pairs(tr, x)))
    wt = grid_fit(0.0, 1.0, 20, lambda x: brier(pairs(te, x)))
    before, after = ll(pairs(te, w_now)), ll(pairs(te, w))
    return {"key": "blend", "fit": round(w, 2), "fitTest": round(wt, 2), "now": w_now, "n": [len(tr), len(te)],
            "test": [r3(before), r3(after)], "model": r3(ll(pairs(te, 1.0))), "market": r3(ll(pairs(te, 0.0))),
            "verdict": verdict(before, after, len(te))}


def ctx_term(r):
    a = r.get("adj")
    if not a or a <= 0 or r.get("side") not in ("over", "under"):
        return None
    return (1.0 if r["side"] == "over" else -1.0) * math.log(a)


def check_context(tr, te):
    """c in logit p' = logit p + c * side * log(adj): c < 0 = the context factors pushed the chance too far."""
    tr = [r for r in tr if ctx_term(r) is not None]
    te = [r for r in te if ctx_term(r) is not None]
    if len(tr) < 200 or not te:
        return {"key": "context", "verdict": "not enough", "n": [len(tr), len(te)]}
    def sc(rs, c):
        return ll([(sig(logit(r["p"]) + c * ctx_term(r)), r["y"]) for r in rs])
    c = grid_fit(-6.0, 6.0, 24, lambda x: sc(tr, x))
    ct = grid_fit(-6.0, 6.0, 24, lambda x: sc(te, x))
    before, after = sc(te, 0.0), sc(te, c)
    buckets = []
    for name, f in (("raised the chance", lambda t: t > 0.03), ("about no change", lambda t: abs(t) <= 0.03),
                    ("cut the chance", lambda t: t < -0.03)):
        b = [r for r in te if f(ctx_term(r))]
        if b:
            buckets.append({"name": name, "n": len(b), "said": r3(sum(r["p"] for r in b) / len(b)),
                            "hit": r3(sum(r["y"] for r in b) / len(b))})
    return {"key": "context", "fit": round(c, 2), "fitTest": round(ct, 2), "now": 0.0, "n": [len(tr), len(te)],
            "test": [r3(before), r3(after)], "buckets": buckets,
            "verdict": verdict(before, after, len(te)) if (c < 0) == (ct < 0) else "keep"}


def check_sample(te):
    out = []
    for lo, hi in NEFF_BINS:
        b = [r for r in te if r.get("neff") is not None and lo <= r["neff"] < hi]
        if len(b) >= 30:
            out.append({"name": f"{lo}+" if hi > 10 ** 5 else f"{lo}-{hi}", "n": len(b),
                        "said": r3(sum(r["p"] for r in b) / len(b)), "hit": r3(sum(r["y"] for r in b) / len(b)),
                        "ll": r3(ll([(r["p"], r["y"]) for r in b]))})
    return out


def roi(rs):
    """Flat 1-unit bets at the lock price: {n, hit, roi, lo, hi}; the range is +-2 standard errors over game days
    (picks on the same day share news and games, so days are the independent units)."""
    bets = [(r["day"], (1.0 / r["px"] - 1) if r["y"] else -1.0) for r in rs if r["px"]]
    if not bets:
        return {"n": 0}
    n = len(bets)
    m = sum(u for _, u in bets) / n
    per = {}
    for d, u in bets:
        per.setdefault(d, []).append(u)
    k = len(per)
    se = None
    if k >= 3:
        v = sum((sum(us) - m * len(us)) ** 2 for us in per.values()) * k / (k - 1)
        se = math.sqrt(v) / n
    return {"n": n, "hit": r3(sum(1 for r in rs if r["px"] and r["y"]) / n, 3), "roi": r3(m),
            "lo": r3(m - 2 * se) if se is not None else None, "hi": r3(m + 2 * se) if se is not None else None}


def bins(rs, f, edges):
    out = []
    for lo, hi in edges:
        b = [r for r in rs if r["px"] and lo <= f(r) < hi]
        if b:
            out.append(dict(roi(b), name=f"{round(lo * 100)} to {round(hi * 100)}"))
    return out


def check_lists(tr, te):
    def blk(rs):
        return {"value": roi([r for r in rs if r["v"]]), "top": roi([r for r in rs if "T" in r["lists"]]),
                "all": roi(rs)}
    return {"train": blk(tr), "test": blk(te),
            "edge": {"train": bins(tr, lambda r: r["p"] - r["px"], EDGE_BINS),
                     "test": bins(te, lambda r: r["p"] - r["px"], EDGE_BINS)},
            "price": {"train": bins(tr, lambda r: r["px"], PRICE_BINS),
                      "test": bins(te, lambda r: r["px"], PRICE_BINS)}}


def rule_tests(tr, te, b):
    """Candidate list rules against today's, on the same graded picks (flat 1 unit at the lock price). A candidate
    'holds' only if it beat today's rule on the earlier days AND on the later days, made money on the later days,
    and had MIN_RULE_N+ priced picks there. b: the stretch fitted on the earlier days (for the tempered-chance test).
    Candidates are drawn from the recorded picks only (a rule that would have listed a side nobody recorded can't be
    judged), so they are a guide to what to test next, not a replay."""
    T = lambda r: "T" in r["lists"]
    V = lambda r: r["v"]
    tempered = lambda r: sig(b * logit(r["p"])) - r["px"] if r["px"] else -1
    open_ = lambda r: r["open"] and r["px"] and r["px"] >= 0.30 and (r.get("neff") or 0) >= 6
    tests = [
        ("Top 25 without prices over 90c", T, lambda r: T(r) and r["px"] and r["px"] <= 0.90),
        ("Top 25: only prices over 90c", T, lambda r: T(r) and r["px"] and r["px"] > 0.90),
        ("Value: overs only", V, lambda r: V(r) and r["side"] == "over"),
        ("Value: unders only", V, lambda r: V(r) and r["side"] == "under"),
        ("Value: 15-20 points over only", V, lambda r: V(r) and r["px"] and 0.15 <= r["p"] - r["px"] < 0.20),
        (f"Value from the tempered chance (log-odds x {b:.2f}): 10-20 points over, 30c+, 6+ games", V,
         lambda r: open_(r) and 0.10 <= tempered(r) < 0.20),
    ]
    out = []
    for name, now, cand in tests:
        a = {"train": roi([r for r in tr if now(r)]), "test": roi([r for r in te if now(r)])}
        c = {"train": roi([r for r in tr if cand(r)]), "test": roi([r for r in te if cand(r)])}
        if not c["train"].get("n") or not c["test"].get("n"):
            continue
        same = all(c[h]["n"] == a[h].get("n") for h in ("train", "test"))
        ok = (not same and a["train"].get("n") and a["test"].get("n") and c["test"]["n"] >= MIN_RULE_N
              and c["train"]["roi"] > a["train"]["roi"] and c["test"]["roi"] > a["test"]["roi"] and c["test"]["roi"] > 0)
        if not same:
            out.append({"name": name, "now": a, "cand": c, "holds": bool(ok)})
    return out


def pp(x):
    return f"{x * 100:.1f}%"


def signed(x):
    return ("+" if x >= 0 else "-") + f"{abs(x) * 100:.1f}%"


def findings(sp):
    """Plain-words findings for one sport's review: [{"k": "good" | "bad" | "change" | "info", "t": text}]."""
    out = []
    by = {c["key"]: c for c in sp.get("checks") or []}
    st = by.get("stretch")
    if st and st.get("said") is not None:
        gap = st["said"] - st["hit"]
        if st["verdict"] == "change":
            out.append({"k": "change", "t": f"The chance is {'over' if st['fit'] < 1 else 'under'}confident: on the later days "
                        f"it said {pp(st['said'])} and {pp(st['hit'])} hit. Multiplying its log-odds by {st['fit']:.2f} (fitted on "
                        f"the earlier days) cut the later days' log loss from {st['test'][0]:.4f} to {st['test'][1]:.4f}."})
        elif st["verdict"] == "keep":
            out.append({"k": "good", "t": f"{'The chance is well calibrated' if abs(gap) < 0.02 else 'Calibration'}: on the later "
                        f"days it said {pp(st['said'])} and {pp(st['hit'])} hit; stretching or tempering it by the earlier days' "
                        "fit didn't help there, so leave it."})
        else:
            out.append({"k": "info", "t": f"Only {st['n'][1]:,} graded picks on the later days (needs {MIN_TEST}): the chance's "
                        "calibration and blend aren't judged yet."})
    bl = by.get("blend")
    if bl and bl.get("verdict") != "not enough":
        txt = (f"Market blend: on the later days the model alone scored {bl['model']:.4f} log loss, the price alone "
               f"{bl['market']:.4f}, the site's blend ({bl['now']:g} model) {bl['test'][0]:.4f}.")
        if bl["verdict"] == "change":
            out.append({"k": "change", "t": txt + f" This sport's own weight, {bl['fit']:g}, did better: {bl['test'][1]:.4f}."})
        else:
            out.append({"k": "good", "t": txt + f" This sport's own fit ({bl['fit']:g}) did no better, so keep {bl['now']:g}."})
    cx = by.get("context")
    if cx and cx.get("verdict") != "not enough":
        if cx["verdict"] == "change":
            out.append({"k": "change", "t": f"Game context: the factors moved the chance {'too far' if cx['fit'] < 0 else 'not far enough'} "
                        f"(fitted extra {cx['fit']:+g} on the log-odds per unit of log scale); later-day log loss "
                        f"{cx['test'][0]:.4f} to {cx['test'][1]:.4f}."})
        else:
            out.append({"k": "good", "t": "Game context (opponent, team total, minutes or snaps): more or less of it didn't "
                        f"help on the later days (fitted {cx['fit']:+g} earlier, {cx['fitTest']:+g} later), so its strengths hold."})
    for b in sp.get("sample") or []:
        if b["n"] >= 200 and b["said"] - b["hit"] >= 0.03:
            out.append({"k": "bad", "t": f"Picks with {b['name']} effective games said {pp(b['said'])} and {pp(b['hit'])} hit "
                        f"({b['n']:,} picks, later days): overconfident there."})
    L = sp.get("lists") or {}
    for key, name in (("value", "Value"), ("top", "Top 25")):
        a, c = (L.get("train") or {}).get(key) or {}, (L.get("test") or {}).get(key) or {}
        if not a.get("n") or not c.get("n"):
            continue
        txt = f"{name}: {signed(a['roi'])} on {a['n']:,} picks on the earlier days, {signed(c['roi'])} on {c['n']:,} on the later days"
        if min(a["n"], c["n"]) < MIN_LIST_N:
            out.append({"k": "info", "t": txt + ": too few picks to say."})
        elif a["roi"] < 0 and c["roi"] < 0:
            out.append({"k": "bad", "t": txt + ": losing on both."})
        elif a["roi"] > 0 and c["roi"] > 0:
            out.append({"k": "good", "t": txt + ": making money on both" +
                        (" (the likely range still includes a loss)." if (c.get("lo") or 0) < 0 else ".")})
        else:
            out.append({"k": "bad" if c["roi"] < 0 else "info", "t": txt + (": losing lately." if c["roi"] < 0 else ".")})
    for t in sp.get("rules") or []:
        if t["holds"]:
            big = t["cand"]["test"]["n"] >= RULE_PROOF_N
            out.append({"k": "change" if big else "info", "t": f"Rule test: {t['name']} beat today's rule on both halves "
                        f"({signed(t['cand']['train']['roi'])} vs {signed(t['now']['train']['roi'])} earlier, "
                        f"{signed(t['cand']['test']['roi'])} vs {signed(t['now']['test']['roi'])} later, "
                        f"{t['cand']['test']['n']:,} picks later)" +
                        ("." if big else ": too few picks to act on yet, a lead to watch (several rules were tried, so one can win by luck).")})
    return out


def review_sport(sport, doc, w_now, mv):
    rs = rows(sport, doc, mv)
    sp = split(rs)
    if not sp:
        return {"key": sport, "n": len(rs), "mv": mv, "checks": [], "note": "fewer than 5 game days graded"}
    tr, te, span = sp
    checks = [check_stretch(tr, te), check_blend(tr, te, w_now)]
    if sport != "tennis":
        checks.append(check_context(tr, te))
    out = {"key": sport, "n": len(rs), "mv": mv, "span": span, "checks": checks,
           "sample": check_sample(te) if sport != "tennis" else [], "lists": check_lists(tr, te),
           "rules": rule_tests(tr, te, checks[0]["fit"]) if sport != "tennis" else []}
    out["findings"] = findings(out)
    return out


def review(docs):
    """docs: [(sport, picks doc)]. The pooled fair weight is build_today.fair_weight's, on the same files and sports
    (tennis isn't featured, so it isn't pooled)."""
    w = build_today.fair_weight([(s, d) for s, d in docs if s not in build_today.NOT_FEATURED])
    return {"fair": w, "trainShare": TRAIN_SHARE, "minGain": MIN_GAIN, "minTest": MIN_TEST,
            "sports": [review_sport(s, d, w["w"], model_v(s)) for s, d in docs]}


def load_docs():
    out = []
    for sport, path in FILES:
        try:
            with open(path, encoding="utf-8") as f:
                out.append((sport, json.load(f)))
        except (OSError, ValueError):
            pass
    return out


if __name__ == "__main__":
    json.dump(review(load_docs()), sys.stdout, indent=1)
