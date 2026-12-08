"""Prop Streak Lab: the soccer goals model and its backtest.

P(player scores 1+) = 1 - exp(-lam), lam = rate * minutes/90 * matchup, then a calibration on the logit:
  rate     the player's goals per 90, recency-weighted, blended with his shots-on-target rate times the league's
           conversion (goals are rarer and noisier than shots on target), shrunk toward his position's average
  minutes  expected minutes: once the lineup is out (the exchanges only list these markets then), his average as a
           starter (Starter); before it, his last few appearances
  matchup  his team's expected goals in this game over the league average: attack x opponent defence x home edge,
           from recency-weighted team goals for/against in that league
Everything a prediction uses comes from matches strictly before it (walk-forward), so the backtest is honest.

  python soccer_model.py backtest    calibration and log loss on soccer_results/ (every month on disk)
  python soccer_model.py fit         refit the weights (2025 to fit, 2026 to check)
"""
import bisect
import json
import math
import sys
from collections import defaultdict

# ---- the weights, fit by `python soccer_model.py fit` on 2025 and checked on 2026 (Dec 8, 2026: test log loss 0.2586 -> 0.2567) ----
CFG = {
    "half_life": 25.0,        # player form: an appearance this many appearances back counts half
    "prior_min": 600.0,       # minutes of position-average play mixed into every player's rate
    "sot_w": 0.75,             # share of the rate taken from shots on target x conversion (the rest from goals)
    "min_games": 8,           # recent appearances averaged for expected minutes
    "team_half_life": 10.0,   # team strength: a match this many matches back counts half
    "home": 1.10,             # home side's goals vs neutral
    "team_prior": 12.0,        # matches of league-average play mixed into every team's ratings
    "cal": 0.913,               # logit temperature after the Poisson step (1 = none)
    "cal_b": -0.244,             # logit shift
}
POS_GROUP = {"F": "F", "CF": "F", "ST": "F", "LW": "W", "RW": "W", "AM": "AM", "CM": "M", "DM": "M", "LM": "W", "RM": "W",
             "CD": "D", "LB": "D", "RB": "D", "D": "D", "WB": "D", "G": "G", "GK": "G"}
P_MAX = 0.95


def pos_group(pos):
    """ESPN's position ("CF-R", "CD-L", "AM", "G") -> F (forward), W (winger), AM, M (midfield), D, G."""
    head = (pos or "").split("-")[0].upper()
    return POS_GROUP.get(head) or POS_GROUP.get(head[:2]) or ""


def logit(p):
    p = min(1 - 1e-6, max(1e-6, p))
    return math.log(p / (1 - p))


def sigmoid(x):
    return 1 / (1 + math.exp(-x))


class History:
    """Walk-forward state: feed matches in date order with add(); predict() only sees what was added before."""

    def __init__(self, cfg=CFG):
        self.cfg = cfg
        self.player = defaultdict(list)    # id -> [(min, g, sot, pos group)]
        self.pos_of = {}                   # id -> last known position group
        self.team = defaultdict(list)      # (lg, team id) -> [(goals for, goals against)]
        self.lg_goals = defaultdict(list)  # lg -> [team goals per match]
        self.pos_rate = defaultdict(lambda: [0.0, 0.0, 0.0])   # group -> [goals, sot, minutes]

    def add(self, m):
        lg = m["lg"]
        for side, other in (("home", "away"), ("away", "home")):
            gf, ga = m[side].get("score"), m[other].get("score")
            if gf is not None and ga is not None:
                self.team[(lg, m[side]["id"])].append((gf, ga))
                self.lg_goals[lg].append(gf)
        for p in m["players"]:
            if not p.get("min"):
                continue
            g = pos_group(p.get("pos")) or self.pos_of.get(p["id"], "")
            if g:
                self.pos_of[p["id"]] = g
            self.player[p["id"]].append((p["min"], p["g"], p["sot"], g))
            pr = self.pos_rate[g or "M"]
            pr[0] += p["g"]
            pr[1] += p["sot"]
            pr[2] += p["min"]

    def _decay(self, n, hl):
        return [0.5 ** ((n - 1 - i) / hl) for i in range(n)]

    def league_avg(self, lg):
        xs = self.lg_goals[lg][-760:] or [1.35]
        return sum(xs) / len(xs)

    def team_rates(self, lg, tid):
        """(attack, defence) relative to the league: 1 = average."""
        c = self.cfg
        rows = self.team[(lg, tid)][-40:]
        avg = self.league_avg(lg)
        w = self._decay(len(rows), c["team_half_life"])
        k = c["team_prior"]
        gf = (sum(wi * r[0] for wi, r in zip(w, rows)) + k * avg) / (sum(w) + k)
        ga = (sum(wi * r[1] for wi, r in zip(w, rows)) + k * avg) / (sum(w) + k)
        return gf / avg, ga / avg

    def conversion(self, g="M"):
        pr = self.pos_rate[g]
        return pr[0] / pr[1] if pr[1] > 50 else 0.33

    def player_rate(self, pid):
        """Goals per 90, blended with shots on target x conversion, shrunk to the position average."""
        c = self.cfg
        rows = self.player.get(pid) or []
        g = self.pos_of.get(pid, "") or "M"
        pr = self.pos_rate[g]
        prior = (pr[0] / pr[2] * 90) if pr[2] > 900 else 0.15
        if not rows:
            return prior, 0.0
        rows = rows[-60:]
        w = self._decay(len(rows), c["half_life"])
        mins = sum(wi * r[0] for wi, r in zip(w, rows))
        goals = sum(wi * r[1] for wi, r in zip(w, rows))
        sot = sum(wi * r[2] for wi, r in zip(w, rows))
        raw = (1 - c["sot_w"]) * goals + c["sot_w"] * sot * self.conversion(g)
        k = c["prior_min"]
        return (raw * 90 + prior * k) / (mins + k) if mins + k else prior, mins

    def exp_minutes(self, pid):
        rows = (self.player.get(pid) or [])[-self.cfg["min_games"]:]
        return sum(r[0] for r in rows) / len(rows) if rows else None

    def predict(self, lg, pid, team_id, opp_id, home, minutes=None):
        """P(scores 1+) before the match, or None for a player with no appearances yet."""
        c = self.cfg
        m = minutes if minutes is not None else self.exp_minutes(pid)
        if not m:
            return None
        rate, _ = self.player_rate(pid)
        att, _ = self.team_rates(lg, team_id)
        _, dfn = self.team_rates(lg, opp_id)
        matchup = att * dfn * (c["home"] if home else 1 / c["home"])
        lam = rate * m / 90 * matchup
        p = 1 - math.exp(-lam)
        p = sigmoid(c["cal"] * logit(p) + c["cal_b"])
        return min(P_MAX, max(0.005, p))


class Starter:
    """Expected minutes once the lineup is known: his average as a starter (or as a sub) before this match,
    with 3 matches of a typical starter (80) or sub (22) mixed in."""

    def __init__(self):
        self.s = defaultdict(lambda: [0, 0, 0, 0])   # id -> [start mins, starts, sub mins, subs]

    def add(self, m):
        for p in m["players"]:
            if not p.get("min"):
                continue
            x = self.s[p["id"]]
            if p["st"]:
                x[0] += p["min"]
                x[1] += 1
            else:
                x[2] += p["min"]
                x[3] += 1

    def minutes(self, pid, start):
        x = self.s.get(pid)
        if start:
            return (x[0] + 80 * 3) / (x[1] + 3) if x else 80.0
        return (x[2] + 22 * 3) / (x[3] + 3) if x else 22.0


def at_least(p1, n):
    """P(N+ goals) from P(1+), the goals being Poisson."""
    lam = -math.log(max(1e-9, 1 - p1))
    return 1 - sum(math.exp(-lam) * lam ** k / math.factorial(k) for k in range(n))


def matches_in_order(matches=None):
    """Every match (soccer_data.read_months() when not given), oldest first."""
    if matches is None:
        import soccer_data
        matches = soccer_data.read_months()
    return sorted(matches.values(), key=lambda m: (m["date"], m["id"]))


def walk(ms, cfg=CFG, start="2025-01-01", actual_minutes=False):
    """[(match, player row, p)] for every appearance from `start` on, each predicted only from earlier matches.
    actual_minutes uses the minutes he really played (the 'lineup known' upper bound) instead of the expected."""
    H, out = History(cfg), []
    for m in ms:
        if m["date"] >= start:
            for p in m["players"]:
                if not p.get("min"):
                    continue
                home = p["ha"] == "home"
                tid, oid = (m["home"]["id"], m["away"]["id"]) if home else (m["away"]["id"], m["home"]["id"])
                q = H.predict(m["lg"], p["id"], tid, oid, home, minutes=p["min"] if actual_minutes else None)
                if q is not None:
                    out.append((m, p, q))
        H.add(m)
    return out


def logloss(rows):
    return -sum(math.log(q if p["g"] > 0 else 1 - q) for _, p, q in rows) / max(1, len(rows))


def calib(rows, bins=(0, .05, .1, .15, .2, .3, .4, .5, .6, 1)):
    out = []
    for lo, hi in zip(bins, bins[1:]):
        b = [(p, q) for _, p, q in rows if lo <= q < hi]
        if b:
            out.append((lo, hi, len(b), sum(q for _, q in b) / len(b), sum(1 for p, _ in b if p["g"] > 0) / len(b)))
    return out


def base_rate(rows):
    y = sum(1 for _, p, _ in rows if p["g"] > 0) / max(1, len(rows))
    return -sum(math.log(y if p["g"] > 0 else 1 - y) for _, p, _ in rows) / max(1, len(rows)), y


if __name__ == "__main__":
    ms = matches_in_order()
    print(f"{len(ms)} matches, {ms[0]['date']} to {ms[-1]['date']}")
    if len(sys.argv) > 1 and sys.argv[1] == "backtest":
        rows = walk(ms)
        bl, y = base_rate(rows)
        print(f"appearances from 2025: {len(rows)}, scored {y:.1%}; log loss model {logloss(rows):.4f} vs base rate {bl:.4f}")
        for lo, hi, n, said, hit in calib(rows):
            print(f"  {lo:.2f}-{hi:.2f}: n={n:6d} said {said:.3f} hit {hit:.3f}")


def fit(ms, train=("2025-01-01", "2026-01-01"), test=("2026-01-01", "9999")):
    """Coordinate search over the weights on the train dates' log loss, then a logit calibration fit on train;
    reports train and test log loss before and after. Returns the fitted cfg (CFG is left as is)."""
    def rows_for(cfg, lo, hi):
        return [r for r in walk(ms, cfg, start=lo) if r[0]["date"] < hi]
    base = dict(CFG, cal=1.0, cal_b=0.0)
    cur = dict(base)
    tr = rows_for(cur, *train)
    best = logloss(tr)
    print(f"  start: train {best:.4f}")
    steps = {"half_life": [6, 9, 12, 18, 25], "prior_min": [300, 600, 900, 1500, 2500], "sot_w": [0, .25, .5, .75, 1],
             "min_games": [3, 5, 8], "team_half_life": [5, 10, 20], "home": [1.0, 1.05, 1.1, 1.2], "team_prior": [3, 6, 12]}
    for _ in range(2):
        for k, vals in steps.items():
            for v in vals:
                if v == cur[k]:
                    continue
                c = dict(cur, **{k: v})
                L = logloss(rows_for(c, *train))
                if L < best - 1e-5:
                    best, cur = L, c
                    print(f"  {k}={v}: train {L:.4f}")
    # calibration: a, b minimizing log loss of sigmoid(a*logit(q)+b) on train
    tr = rows_for(cur, *train)
    pts = [(logit(q), 1 if p["g"] > 0 else 0) for _, p, q in tr]
    a, b = 1.0, 0.0
    for _ in range(300):
        ga = gb = 0.0
        for x, y in pts:
            s = sigmoid(a * x + b)
            ga += (s - y) * x
            gb += s - y
        a -= 0.5 * ga / len(pts)
        b -= 0.5 * gb / len(pts)
    cur.update(cal=round(a, 3), cal_b=round(b, 3))
    te0 = logloss(rows_for(base, *test))
    te1 = logloss(rows_for(cur, *test))
    print(f"  calibration a={a:.3f} b={b:.3f}; TEST log loss {te0:.4f} (start) -> {te1:.4f} (fitted)")
    return cur


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "fit":
    print(json.dumps(fit(matches_in_order()), indent=1))
