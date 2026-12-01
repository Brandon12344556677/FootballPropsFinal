import datetime
import json
import unittest

import edge_report
import roi4

UTC = datetime.timezone.utc


def pick(**kw):
    p = {"src": "live", "gid": "G1", "pid": "P1", "player": "A Player", "stat": "rec", "line": 4.5, "side": "over",
         "prob": 0.70, "price": 0.55, "px0": 0.55, "lists": "", "vn": "P", "th": None, "hd": None, "pj": None,
         "pd": 5000, "kd": 5000,   # dollars offered within 2c: deep enough for any stake
         "date": "2026-11-15", "start": "2026-11-15T18:00Z", "lk": None, "res": None}
    p.update(kw)
    p.setdefault("pp", p["price"])    # Polymarket's price for the side: every candidate is priced there (Nov 30, 2026)
    return p


def cand(**kw):
    sport = kw.pop("sport", "nfl")
    c = roi4.candidate(sport, pick(**kw))
    assert c is not None, kw
    return c


def history(sport="nfl", days=12, per_day=30, win_every=2, price=0.55, prob=0.70, start="2026-11-01"):
    """Graded candidates: per_day picks a day, every win_every-th one a hit (price 0.55, 1 in 2 wins: +36%... per win)."""
    out, d0 = [], datetime.date.fromisoformat(start)
    for d in range(days):
        day = (d0 + datetime.timedelta(days=d)).isoformat()
        for i in range(per_day):
            out.append(cand(sport=sport, gid=f"G{d}-{i % 5}", pid=f"P{i}", date=day, start=day + "T18:00Z",
                            price=price, px0=price, prob=prob, res="hit" if i % win_every == 0 else "miss"))
    return out


class CandidateTest(unittest.TestCase):
    def test_only_buyable_picks(self):
        self.assertIsNotNone(roi4.candidate("nfl", pick()))
        for bad in ({"pp": None}, {"pd": 10}, {"hd": "X (day-to-day)"},     # no Polymarket price; under $25 offered there {"pj": 1}, {"prob": None}, {"src": "sim"},
                    {"price": 0.05, "px0": 0.05}, {"price": 0.80, "px0": 0.30}, {"price": None}):
            self.assertIsNone(roi4.candidate("nfl", pick(**bad)), bad)

    def test_nfl_cents_and_day(self):
        c = roi4.candidate("nfl", pick(price=55, px0=54, start=None, date="2026-11-16"))
        self.assertAlmostEqual(c["pr"], 0.55)    # the lock price, the stand-in for 11 AM (never px0, the first recorded price)
        self.assertAlmostEqual(c["pl"], 0.55)
        self.assertEqual(c["day"], "2026-11-16")

    def test_lock_price_not_the_first_price(self):
        # px0 was often far below anything buyable at 11 AM (Nov 30, 2026), so it never prices a candidate
        self.assertEqual(roi4.candidate("nfl", pick(price=0.60, px0=0.45))["pr"], 0.60)
        self.assertEqual(roi4.candidate("nfl", pick(price=0.60, px0=None))["pr"], 0.60)


class FeeTest(unittest.TestCase):
    """Taker fees in the whole 4% track (Nov 30, 2026): FEE x contracts x p x (1 - p), rounded up to the cent."""
    def setUp(self):
        self.saved = roi4.FEE
        roi4.FEE = {"P": 0.05, "K": 0.07}      # the math, with a nonzero Polymarket fee

    def tearDown(self):
        roi4.FEE = self.saved

    def test_paper_pays_the_app_taker_fee(self):
        self.assertEqual(self.saved, {"P": 0.11, "K": 0.07})  # bought at the posted price in the app, below $10k a month

    def test_fee_math(self):
        self.assertEqual(roi4.fee_units(1.0, 0.50, "P"), 0.025)        # $100 at 50c on Polymarket US: $2.50
        self.assertEqual(roi4.fee_units(1.0, 0.50, "K"), 0.035)        # on Kalshi: $3.50
        self.assertEqual(roi4.fee_units(0.33, 0.61, "P"), 0.0065)      # $0.6435 rounds up to $0.65

    def test_judged_after_fees(self):
        hit, miss = cand(price=0.50, px0=0.50, res="hit"), cand(price=0.50, px0=0.50, res="miss")
        self.assertAlmostEqual(roi4.ret(hit), 1.0 - 0.025)
        self.assertAlmostEqual(roi4.ret(miss), -1.025)

    def test_old_bets_get_their_fee_once(self):
        b = {"stake": 1.0, "price": 0.50, "vn": "P", "res": "hit", "pnl": 1.0}
        roi4.add_fees([b])
        roi4.add_fees([b])
        self.assertEqual((b["pnl"], b["fee"]), (0.975, 0.025))
        open_bet = {"stake": 1.0, "price": 0.50, "vn": "P", "res": None, "pnl": None}
        roi4.add_fees([open_bet])
        self.assertNotIn("fee", open_bet)                               # settle() charges it when graded


class LimitFillTest(unittest.TestCase):
    """Would a full-size limit order 1c under the posted price have filled? Watched on paper each pass (Nov 30, 2026)."""
    START = datetime.datetime(2026, 12, 6, 18, 0, tzinfo=UTC)

    def posted(self, **kw):
        b = {"key": "k", "day": "2026-12-06", "sport": "nfl", "stake": 0.85, "price": 0.45, "lim": 0.44, "wf": None,
             "start": "2026-12-06T18:00Z", "res": None, "pnl": None, "posted": "2026-12-06T16:00Z"}
        b.update(kw)
        return b

    def at(self, minutes_before):
        return self.START - datetime.timedelta(minutes=minutes_before)

    def test_fills_when_the_price_comes_down_with_the_whole_stake(self):
        b = self.posted()
        roi4.watch_fills([b], [{"key": "k", "pp": 0.45, "pd": 900}], self.at(120))
        self.assertIsNone(b["wf"])                                   # still at the posted price: waiting
        roi4.watch_fills([b], [{"key": "k", "pp": 0.44, "pd": 50}], self.at(100))
        self.assertIsNone(b["wf"])                                   # at the limit, but only $50 of the $85 offered
        roi4.watch_fills([b], [{"key": "k", "pp": 0.44, "pd": 85}], self.at(90))
        self.assertEqual((b["wf"], b["wf_px"]), (True, 0.44))       # $85 offered at 44c: filled
        roi4.watch_fills([b], [], self.at(10))
        self.assertTrue(b["wf"])                                     # decided once

    def test_cancelled_unfilled_and_old_picks_untouched(self):
        b, old = self.posted(), self.posted(key="old")
        del old["wf"]                                                # posted before the watch began
        roi4.watch_fills([b, old], [{"key": "k", "pp": 0.43, "pd": 900}], self.at(30))
        self.assertFalse(b["wf"])                                    # 30 minutes before the start: cancelled
        self.assertNotIn("wf", old)

    def test_the_limit_record(self):
        hit = self.posted(key="a", wf=True, res="hit", pnl=1.0, fee=0.05)
        miss = self.posted(key="b", wf=True, res="miss", pnl=-0.9)
        unfilled = self.posted(key="c", wf=False, res="hit", pnl=1.0)
        lb = roi4.limit_bets([hit, miss, unfilled])
        self.assertEqual([b["key"] for b in lb], ["a", "b"])
        self.assertEqual(lb[0]["pnl"], round(0.85 * 0.56 / 0.44, 4))  # bought at 44c, no fee
        self.assertEqual((lb[1]["pnl"], lb[0]["fee"], lb[0]["price"]), (-0.85, 0.0, 0.44))
        s = roi4.limit_summary([hit, miss, unfilled, self.posted(key="d")])
        self.assertEqual((s["watched"], s["filled"], s["unfilled"], s["open"]), (4, 2, 1, 1))


class DayCapTest(unittest.TestCase):
    def test_a_day_risks_at_most_1000_dollars(self):
        # Dec 1, 2026: 10 units a day ($1,000 at $100 a unit), so one bad NFL Sunday can't sink the $5,000 month
        self.assertEqual((roi4.DAY_CAP, roi4.DAY_CAP * roi4.UNIT_USD, roi4.GAME_CAP), (10.0, 1000.0, 5.0))


class LimitPicksTest(unittest.TestCase):
    """Two pick sets (Nov 30, 2026): buy-at-price picks judged with the fee, limit-order picks judged without it."""
    def test_a_group_can_qualify_without_the_fee_only(self):
        h = history(price=0.47, prob=0.70)        # half win at 47c: +6.4% before the fee, +0.6% after it
        with_fee = {x["key"]: x for x in roi4.plan(h, "2026-11-20")}["nfl-edge"]
        no_fee = {x["key"]: x for x in roi4.plan(h, "2026-11-20", fees=False)}["nfl-edge"]
        self.assertFalse(with_fee["ok"])
        self.assertTrue(no_fee["ok"])
        self.assertGreater(no_fee["roi"], with_fee["roi"])

    def test_update_posts_both_sets_and_the_limit_record_reads_its_own(self):
        past = history(price=0.47, prob=0.70)
        c = cand(date="2026-11-15", start="2026-11-15T18:00Z", price=0.47, pp=0.47, pd=900, prob=0.70)
        st = {}
        roi4.update(st, past + [c], PostTest.NOW, PostTest.META)
        self.assertEqual(st["posted"], [])                             # with the fee, nothing earns a bet
        self.assertEqual(len(st["posted_lim"]), 1)                     # without it, the limit-order set posts the pick
        self.assertEqual((st["posted_lim"][0]["lim"], st["posted_lim"][0]["wf"]), (0.46, None))
        self.assertEqual(st["limit"]["watched"], 1)
        rows = edge_report.roi4_rows(dict(st, posted_lim=[dict(st["posted_lim"][0], res="hit")]), "posted_lim", "roi4-limit")
        self.assertEqual([r["sport"] for r in rows], ["roi4-limit"])
        self.assertIn("roi4-limit", edge_report.OWN_ROWS)


class MenuTest(unittest.TestCase):
    def test_no_nhl_or_tennis(self):
        # Nov 30, 2026: the owner took NHL and tennis out of the rule (they lost at every price and fee tested)
        self.assertEqual(roi4.RULE_SPORTS, ["nfl", "nba", "mlb"])
        self.assertEqual({s for _, _, s, _ in roi4.SEGMENTS}, {"nfl", "nba", "mlb"})
        hot = [c for c in history(sport="nhl", win_every=1)]               # an NHL group winning every pick
        self.assertFalse(any(s["sport"] == "nhl" for s in roi4.plan(hot, "2026-11-20")))


class P11Test(unittest.TestCase):
    """The owner buys at 11 AM ET: the price at the first pass from 11 AM is recorded and used where it exists."""
    def at(self, h, m=0):
        return datetime.datetime(2026, 11, 15, h, m, tzinfo=roi4.ET)

    def test_recorded_from_11_frozen_and_used(self):
        st = {}
        c = cand(date="2026-11-15", price=0.50, px0=0.50, prob=0.70)            # 20 points over: kept
        far = cand(date="2026-11-15", pid="P9", price=0.68, px0=0.68, prob=0.70)   # 2 points over, no list: not kept
        roi4.record_p11(st, [c, far], self.at(10, 50))
        self.assertEqual(st["p11"], {})                                         # before 11 AM: nothing
        roi4.record_p11(st, [c, far], self.at(11, 5))
        self.assertEqual(st["p11"]["2026-11-15"], {c["key"]: 0.50})
        roi4.record_p11(st, [dict(c, pl=0.58)], self.at(13, 0))                 # later moves don't change it
        self.assertEqual(st["p11"]["2026-11-15"][c["key"]], 0.50)
        graded = dict(c, pl=0.58, pr=0.58, res="hit")                           # it locked at 58c
        self.assertEqual(roi4.apply_p11(st, [graded])[0]["pr"], 0.50)          # judged at what 11 AM paid
        self.assertEqual(roi4.apply_p11(st, [dict(far, res="hit")])[0]["pr"], 0.68)   # no 11 AM price: the lock price

    def test_locked_or_graded_picks_and_old_days(self):
        st = {"p11": {"2026-09-01": {"x": 0.5}}}
        locked = cand(date="2026-11-15", price=0.50, px0=0.50, prob=0.70, lk="2026-11-15T15:00Z")
        roi4.record_p11(st, [locked], self.at(11, 5))
        self.assertEqual(st["p11"], {"2026-11-15": {}})                         # locked: no 11 AM price; Sep 1 is past the 49 days kept

    def test_dedupe_keeps_best_line(self):
        a = cand(line=3.5, price=0.70, px0=0.70, prob=0.80)
        b = cand(line=4.5, price=0.55, px0=0.55, prob=0.72)
        other = cand(pid="P2")
        kept = roi4.dedupe([a, b, other])
        self.assertEqual(len(kept), 2)
        self.assertIn(b, kept)


class PlanTest(unittest.TestCase):
    def test_qualifies_on_past_only(self):
        h = history()   # 55c, half of them win: -9%
        p = {s["key"]: s for s in roi4.plan(h, "2026-11-20")}
        self.assertFalse(p["nfl-edge"]["ok"])            # losing: never bet
        good = [dict(c, res="hit" if i % 5 < 3 else "miss") for i, c in enumerate(history())]
        p = {s["key"]: s for s in roi4.plan(good, "2026-11-20")}
        self.assertTrue(p["nfl-edge"]["ok"])             # 60% at 55c: +9%
        self.assertGreater(p["nfl-edge"]["r"], 0)
        self.assertLess(p["nfl-edge"]["r"], p["nfl-edge"]["roi"])   # shrunk toward zero
        early = {s["key"]: s for s in roi4.plan(good, "2026-11-04")}   # only 3 days (90 picks) before then
        self.assertFalse(early["nfl-edge"]["ok"])
        self.assertNotIn("nba-edge", p)                  # no NBA history: not in the plan

    def test_below_target_does_not_qualify(self):
        # 56% at 55c: about +1.8%, profitable but under the 4% target
        h = [dict(c, res="hit" if i % 25 < 14 else "miss") for i, c in enumerate(history(per_day=25))]
        p = {s["key"]: s for s in roi4.plan(h, "2026-11-20")}
        self.assertLess(p["nfl-edge"]["roi"], roi4.TARGET)
        self.assertFalse(p["nfl-edge"]["ok"])


class StakeTest(unittest.TestCase):
    def test_quarter_kelly_capped(self):
        self.assertEqual(roi4.stake_for(0.55, 0), 0.0)
        self.assertEqual(roi4.stake_for(0.55, None), 0.0)
        s = roi4.stake_for(0.55, 0.03)                   # 100 * 0.25 * 0.55*0.03/0.45 = 0.92 -> 0.90
        self.assertAlmostEqual(s, 0.90)
        self.assertEqual(roi4.stake_for(0.95, 0.10), roi4.MAX_BET)
        self.assertEqual(roi4.stake_for(0.15, 0.001), roi4.MIN_BET)
        self.assertGreater(roi4.stake_for(0.75, 0.03), roi4.stake_for(0.40, 0.03))   # surer bets carry more


PLAN = [{"key": "nfl-edge", "sport": "nfl", "ok": True, "r": 0.05, "n": 500, "days": 10, "roi": 0.06, "lo": 0.0, "label": ""},
        {"key": "nba-edge", "sport": "nba", "ok": False, "r": None, "n": 500, "days": 10, "roi": -0.05, "lo": -0.1, "label": ""}]


class ChooseTest(unittest.TestCase):
    def test_only_qualified_segments(self):
        cs = [cand(), cand(sport="nba", pid="N1"), cand(pid="P3", prob=0.58)]   # P3: edge 3 points, no segment
        bets = roi4.choose(cs, PLAN, [])
        self.assertEqual([b["pid"] for b in bets], ["P1"])
        self.assertEqual(bets[0]["seg"], "nfl-edge")
        self.assertEqual(bets[0]["price"], 0.55)
        self.assertIsNone(bets[0]["res"])
        self.assertTrue({"start", "team", "opp"} <= set(bets[0]))   # the tab's live tracker finds the game from these

    def test_no_bets_without_a_plan(self):
        self.assertEqual(roi4.choose([cand()], [dict(PLAN[0], ok=False, r=None)], []), [])
        self.assertEqual(roi4.choose([cand()], [], []), [])

    def test_never_twice_and_caps(self):
        first = roi4.choose([cand()], PLAN, [])
        self.assertEqual(roi4.choose([cand(), cand(line=5.5, price=0.50, prob=0.65)], PLAN, first), [])   # same prop, other line
        many = [cand(pid=f"P{i}", price=0.80, px0=0.80, prob=0.95) for i in range(20)]   # 1u each, one game
        bets = roi4.choose(many, PLAN, [])
        self.assertAlmostEqual(sum(b["stake"] for b in bets), roi4.GAME_CAP)
        games = [cand(pid=f"P{i}", gid=f"G{i // 5}", price=0.80, px0=0.80, prob=0.95) for i in range(60)]
        bets = roi4.choose(games, PLAN, [])
        self.assertLessEqual(sum(b["stake"] for b in bets), roi4.DAY_CAP + 1e-9)
        self.assertAlmostEqual(sum(b["stake"] for b in bets), roi4.DAY_CAP)


class GradeTest(unittest.TestCase):
    def bet(self, **kw):
        b = roi4.choose([cand()], PLAN, [])[0]
        b.update(kw)
        return b

    def test_settle(self):
        b = self.bet(stake=1.0)
        self.assertTrue(roi4.grade([b], {b["key"]: "hit"}, "2026-11-16"))
        self.assertAlmostEqual(b["pnl"], 0.45 / 0.55 - 0.0495, places=3)   # Polymarket's app taker fee: 0.11 x (1 - 0.55)
        self.assertEqual(b["fee"], 0.0495)
        self.assertFalse(roi4.grade([b], {b["key"]: "miss"}, "2026-11-16"))   # graded once, never rewritten
        m = self.bet(stake=0.6)
        roi4.grade([m], {m["key"]: "miss"}, "2026-11-16")
        self.assertEqual((m["res"], m["pnl"]), ("miss", -0.6297))          # the stake and its $2.97 fee
        v = self.bet()
        roi4.grade([v], {v["key"]: "push"}, "2026-11-16")
        self.assertEqual((v["res"], v["pnl"]), ("void", -0.0495))          # the stake comes back, the fee doesn't

    def test_old_ungraded_void(self):
        b = self.bet()
        self.assertFalse(roi4.grade([b], {}, "2026-11-18"))
        self.assertIsNone(b["res"])
        roi4.grade([b], {}, "2026-11-25")
        self.assertEqual(b["res"], "void")


class ThinAfterBetTest(unittest.TestCase):
    def test_a_pick_that_goes_thin_still_grades(self):
        # the Nov 26, 2026 case: posted at 44c, then thin at the lock (th 1, no depth), graded hit in the picks file
        b = roi4.choose([cand()], PLAN, [])[0]
        thin = pick(pd=None, res="hit")                                # no depth recorded at the lock
        self.assertIsNone(roi4.candidate("nfl", thin))                 # no longer a candidate...
        doc = {"cols": list(thin), "picks": [list(thin.values())]}
        results = roi4.all_results({"nfl": doc})
        self.assertEqual(results[b["key"]], "hit")                    # ...but its result is still read
        roi4.grade([b], results, "2026-11-16")
        self.assertEqual(b["res"], "hit")

    def test_wrongly_voided_bets_are_regraded_once(self):
        b = roi4.choose([cand()], PLAN, [])[0]
        roi4.grade([b], {}, "2026-11-25")                              # no result for 5+ days: voided
        self.assertEqual(b["res"], "void")
        self.assertTrue(roi4.grade([b], {b["key"]: "miss"}, "2026-11-26"))
        self.assertEqual((b["res"], b["pnl"], b["regraded"]), ("miss", round(-b["stake"] - b["fee"], 4), True))
        push = roi4.choose([cand(pid="P7")], PLAN, [])[0]
        roi4.grade([push], {push["key"]: "push"}, "2026-11-16")         # a real push stays void
        self.assertFalse(roi4.grade([push], {push["key"]: "push"}, "2026-11-26"))
        self.assertEqual(push["res"], "void")

    def test_update_uses_every_result(self):
        past = [dict(x, res="hit" if i % 5 < 3 else "miss") for i, x in enumerate(history(start="2026-11-01"))]
        now = datetime.datetime(2026, 11, 15, 17, 40, tzinfo=UTC)
        c = cand(date="2026-11-15", lk="2026-11-15T17:35Z")
        st = {}
        roi4.update(st, past + [c], now)
        self.assertEqual(len(st["bets"]), 1)
        roi4.update(st, past, now + datetime.timedelta(hours=5), results={c["key"]: "hit"})   # the pick is no longer a candidate
        self.assertEqual(st["bets"][0]["res"], "hit")


class DepthTest(unittest.TestCase):
    def test_whole_stake_offered_within_2c(self):
        self.assertEqual(roi4.UNIT_USD, 100.0)
        ok = roi4.choose([cand(pd=100)], PLAN, [])                  # 1u stake, $100 offered: fits
        self.assertEqual(len(ok), 1)
        self.assertEqual(ok[0]["depth"], 100.0)
        self.assertEqual(roi4.choose([cand(pd=99)], PLAN, []), [])   # a dollar short: no bet
        self.assertEqual(roi4.choose([dict(cand(), pd=None)], PLAN, []), [])   # depth not recorded: no bet
        self.assertEqual(cand(vn="K", kp=0.50)["pr"], 0.55)              # priced on Polymarket even when Kalshi was cheaper
        self.assertEqual(cand(vn="K")["vn"], "P")

    def test_old_thin_bets_are_left_out_of_the_record(self):
        deep, thin = roi4.choose([cand()], PLAN, [])[0], roi4.choose([cand(pid="P2")], PLAN, [])[0]
        for b in (deep, thin):
            b.pop("depth")                                            # made before the rule: no depth stored
            roi4.settle(b, "hit" if b is thin else "miss")
        n = roi4.mark_thin([deep, thin], {deep["key"]: {"pd": 900}, thin["key"]: {"pd": 30}})
        self.assertEqual(n, 1)
        self.assertTrue(thin["thin"])
        self.assertNotIn("thin", deep)
        self.assertEqual(roi4.mark_thin([deep, thin], {}), 0)        # judged once
        s = roi4.stats([deep, thin])
        self.assertEqual((s["n"], s["thin"], s["pnl"]), (1, 1, round(-deep["stake"] - deep["fee"], 2)))   # the thin win doesn't count
        self.assertEqual(edge_report.roi4_rows({"bets": [deep, thin]})[0]["win"], False)
        self.assertEqual(len(edge_report.roi4_rows({"bets": [deep, thin]})), 1)

    def test_backtest_replayed_once_when_the_rule_changes(self):
        past = [dict(x, res="hit" if i % 5 < 3 else "miss") for i, x in enumerate(history(start="2026-11-01"))]
        now = datetime.datetime(2026, 11, 15, 17, 40, tzinfo=UTC)
        st = {"live_from": "2026-11-15", "backtest": {"bets": [{"stale": True}], "stats": roi4.stats([]), "qualified": {}}}
        roi4.update(st, past, now)
        self.assertEqual(st["backtest"]["v"], roi4.BACKTEST_V)
        self.assertNotIn({"stale": True}, st["backtest"]["bets"])
        frozen = json.dumps(st["backtest"], sort_keys=True)
        roi4.update(st, past, now + datetime.timedelta(minutes=10))
        self.assertEqual(json.dumps(st["backtest"], sort_keys=True), frozen)


class StatsTest(unittest.TestCase):
    def test_numbers(self):
        def b(day, res, stake=1.0, price=0.5, sport="nfl", k="x"):
            return {"day": day, "res": res, "stake": stake, "price": price, "sport": sport, "key": day + k,
                    "pnl": stake if res == "hit" else -stake if res == "miss" else 0.0}
        bets = [b("2026-11-01", "hit"), b("2026-11-01", "hit", k="y"), b("2026-11-02", "miss"), b("2026-11-03", "miss"),
                b("2026-11-04", "hit", sport="nhl"), b("2026-11-04", "void", k="v")]
        s = roi4.stats(bets, ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"])
        self.assertEqual((s["n"], s["staked"], s["pnl"]), (5, 5.0, 1.0))
        self.assertAlmostEqual(s["roi"], 0.2)
        self.assertEqual((s["days"], s["days_hit"], s["days_down"], s["no_bet_days"]), (4, 2, 2, 1))
        self.assertEqual((s["max_dd"], s["losing_days_run"], s["losing_bets_run"], s["voids"]), (2.0, 2, 2, 1))
        self.assertEqual(s["by_sport"]["nhl"]["pnl"], 1.0)
        self.assertEqual([d["cum"] for d in s["daily"]], [2.0, 1.0, 0.0, 1.0])
        self.assertEqual(s["worst_day"], -1.0)


class MonthTest(unittest.TestCase):
    def test_monthly_against_the_bank(self):
        def b(day, res, stake=1.0, k="x"):
            return {"day": day, "res": res, "stake": stake, "price": 0.5, "sport": "nfl", "key": day + k,
                    "pnl": stake if res == "hit" else -stake}
        bets = [b("2026-10-30", "hit", 3), b("2026-10-31", "hit", 2), b("2026-11-02", "miss", 2), b("2026-11-08", "hit", 1),
                b("2026-12-01", "hit", 1), b("2026-12-02", "miss", 0.9)]
        s = roi4.stats(bets)
        self.assertEqual([m["month"] for m in s["monthly"]], ["2026-10", "2026-11", "2026-12"])
        oct_, nov, dec = s["monthly"]
        self.assertEqual((oct_["pnl"], oct_["bank"], oct_["days"], oct_["roi"]), (5.0, 0.05, 2, 1.0))   # 5u of a 100u bank
        self.assertEqual((nov["pnl"], nov["bank"]), (-1.0, -0.01))
        self.assertEqual((dec["bank"], round(dec["roi"], 4)), (0.001, 0.0526))   # the bank barely moved, but 5.3% on the 1.9u staked
        self.assertEqual((s["months_hit"], s["months_down"]), (2, 1))           # judged on the return on stakes (Nov 23, 2026)
        self.assertEqual(roi4.stats([])["monthly"], [])

    def test_outlook(self):
        daily = [{"day": f"2026-10-{d:02d}", "pnl": p, "staked": 10.0} for d, p in zip(range(1, 11), [3, -2, 1, 2, -1, 4, -3, 2, 1, 0])]
        o = roi4.outlook(daily, 20, sims=2000)
        self.assertEqual(o["bet_days"], 15)                  # 10 betting days in 20 calendar days -> 15 a month
        self.assertEqual(o["staked"], 150.0)
        real, half, none = o["rows"]
        self.assertAlmostEqual(real["roi"], 0.07)
        self.assertAlmostEqual(half["roi"], 0.035)
        self.assertGreater(real["median"], half["median"])
        self.assertGreater(half["median"], none["median"])
        self.assertLess(none["median"], 0)
        self.assertGreater(none["p_down"], real["p_down"])
        self.assertTrue(-1 <= none["bad"] <= real["median"] <= real["good"] <= 1)   # returns on stakes, not shares of the bank
        self.assertIsNone(roi4.outlook([], 20))
        self.assertEqual(roi4.outlook(daily, 20, sims=2000), o)   # seeded: the frozen numbers never drift


class PostTest(unittest.TestCase):
    NOW = datetime.datetime(2026, 11, 15, 16, 5, tzinfo=UTC)          # 11:05 AM ET
    META = {"links": {("nfl", "G1"): "nfl-aaa-bbb-2026-11-15"}, "nfl_starts": {"G1": "2026-11-15T18:00Z"}}

    def state(self):
        return {"posted": [], "plans": {"2026-11-15": PLAN}}

    def test_posts_at_the_polymarket_price_from_11(self):
        c = cand(date="2026-11-15", start=None, price=0.50, pp=0.55, pd=400, kp=0.50, prob=0.70)
        st = self.state()
        self.assertEqual(roi4.post(st, [c], self.NOW - datetime.timedelta(hours=1), self.META), [])   # 10:05 AM: not yet
        new = roi4.post(st, [c], self.NOW, self.META)
        self.assertEqual(len(new), 1)
        b = new[0]
        self.assertEqual((b["price"], b["vn"]), (0.55, "P"))            # Polymarket's price, not the cheaper Kalshi one
        self.assertEqual(b["url"], "https://polymarket.us/event/nfl-aaa-bbb-2026-11-15")
        self.assertEqual(b["start"], "2026-11-15T18:00Z")                 # NFL kickoff from slate.json
        self.assertEqual(b["max"], 0.60)                                  # model 70%: still 10 points over at 60c
        self.assertEqual((b["lim"], b["wf"]), (0.54, None))                # the paper limit order, 1c under, watched
        self.assertEqual(roi4.post(st, [dict(c, pp=0.40)], self.NOW + datetime.timedelta(minutes=10), self.META), [])   # frozen, never twice
        self.assertEqual(st["posted"][0]["price"], 0.55)

    def test_only_buyable_on_polymarket_and_not_too_late(self):
        st = self.state()
        base = dict(date="2026-11-15", start="2026-11-15T18:00Z", prob=0.70)
        for bad in ({"pp": 0.55, "pd": 400, "lk": "2026-11-15T17:35Z"},
                    {"pp": 0.55, "pd": 400, "start": "2026-11-15T16:20Z"}, {"pp": 0.65, "pd": 400},     # 15 minutes away; 5 points over only
                    {"pp": 0.55, "pd": 400, "date": "2026-11-16", "start": "2026-11-16T18:00Z"}):
            self.assertEqual(roi4.post(st, [cand(**dict(base, **bad))], self.NOW, self.META), [], bad)
        for bad in ({"pp": None}, {"pd": 10}):                            # no Polymarket price, or under $25 there: not even a candidate
            self.assertIsNone(roi4.candidate("nfl", pick(**dict(base, **bad))), bad)

    def test_graded_and_counted_apart(self):
        c = cand(date="2026-11-15", start="2026-11-15T18:00Z", pp=0.55, pd=400, prob=0.70)
        past = [dict(x, res="hit" if i % 5 < 3 else "miss") for i, x in enumerate(history(start="2026-11-01"))]
        st = {}
        roi4.update(st, past + [c], self.NOW, self.META)
        self.assertEqual(len(st["posted"]), 1)
        self.assertEqual(st["bets"], [])                                  # not locked: no at-lock bet yet
        roi4.update(st, past + [dict(c, res="hit")], self.NOW + datetime.timedelta(hours=6), self.META)
        self.assertEqual(st["posted"][0]["res"], "hit")
        self.assertEqual(st["posted_stats"]["n"], 1)
        self.assertEqual(st["season"]["n"], st["backtest"]["stats"]["n"] + 1)   # season = backtest + the posted picks (Nov 30, 2026)
        rows = edge_report.roi4_rows(st, "posted", "roi4-posted")
        self.assertEqual([r["sport"] for r in rows], ["roi4-posted"])


class LiveTest(unittest.TestCase):
    def test_bettable(self):
        now = datetime.datetime(2026, 11, 15, 17, 40, tzinfo=UTC)
        c = cand(lk="2026-11-15T17:35Z")
        self.assertTrue(roi4.bettable(c, now))
        self.assertFalse(roi4.bettable(cand(), now))                                   # not locked: price can still move
        self.assertFalse(roi4.bettable(c, datetime.datetime(2026, 11, 15, 18, 1, tzinfo=UTC)))   # started
        nfl = cand(start=None, lk="2026-11-15T17:35Z")
        self.assertTrue(roi4.bettable(nfl, now))
        self.assertFalse(roi4.bettable(nfl, datetime.datetime(2026, 11, 15, 17, 55, tzinfo=UTC)))

    def test_update_freezes_and_grades(self):
        past = [dict(c, res="hit" if i % 5 < 3 else "miss") for i, c in enumerate(history(start="2026-11-01"))]
        now = datetime.datetime(2026, 11, 15, 17, 40, tzinfo=UTC)
        today = [cand(date="2026-11-15", lk="2026-11-15T17:35Z"), cand(pid="P9", date="2026-11-15", lk="2026-11-15T17:35Z")]
        state = {}
        self.assertTrue(roi4.update(state, past + today, now))
        self.assertEqual(state["live_from"], "2026-11-15")
        self.assertIn("backtest", state)
        self.assertIn("outlook", state["backtest"])
        self.assertEqual(state["rules"]["month_target"], 0.04)
        self.assertTrue(all(b["day"] < "2026-11-15" for b in state["backtest"]["bets"]))
        self.assertEqual(len(state["bets"]), 2)
        plan_before, bets_before = state["plans"]["2026-11-15"], [dict(b) for b in state["bets"]]
        # a later pass: the price moved and the history changed, but what was bet stays as it was
        later = [dict(c, pr=0.40) for c in today]
        roi4.update(state, [dict(c, res="miss") for c in past] + later, now + datetime.timedelta(minutes=10))
        self.assertEqual(state["plans"]["2026-11-15"], plan_before)
        self.assertEqual(state["bets"], bets_before)
        self.assertEqual(state["backtest"]["bets"][0]["day"] >= "2026-11-01", True)
        done = [dict(c, res="hit") for c in today]
        self.assertTrue(roi4.update(state, past + done, now + datetime.timedelta(hours=5)))
        self.assertTrue(all(b["res"] == "hit" for b in state["bets"]))
        self.assertFalse(roi4.update(state, past + done, now + datetime.timedelta(hours=5)))   # nothing new: no rewrite

    def test_backtest_has_no_lookahead(self):
        # one great day only: the plan for that day can't have seen it, so nothing is bet
        h = [dict(c, res="hit") for c in history(days=1, per_day=200, start="2026-11-10")]
        bets, plans = roi4.backtest(h, "2026-11-20")
        self.assertEqual(bets, [])
        self.assertFalse(any(s["ok"] for s in plans["2026-11-10"]))


class StudyTest(unittest.TestCase):
    def test_every_method_runs_walk_forward(self):
        import roi4_study
        h = [dict(c, res="hit" if i % 5 < 3 else "miss", nw={"om": 30, "p2": 0.8, "roof": "dome", "wx": [60, 12, 0]})
             for i, c in enumerate(history(days=20, per_day=20, start="2026-10-01"))]
        res = roi4_study.study(h, "2026-11-01", test_from="2026-10-10")
        self.assertEqual(res["days"], 11)              # Oct 10-20
        names = [r["name"] for r in res["rows"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(any(r["family"] == "Injury news" for r in res["rows"]))
        self.assertTrue(any(r["family"] == "Past performance" and r["n"] for r in res["rows"]))
        few = [r["n"] < roi4_study.FEW for r in res["rows"]]
        self.assertEqual(few, sorted(few))                 # too-few-to-judge methods come last


class EdgeReportTest(unittest.TestCase):
    def test_rows(self):
        doc = {"bets": [{"day": "2026-11-15", "price": 0.55, "res": "hit", "stake": 0.9, "sport": "nfl", "side": "over",
                         "stat": "rec", "line": 4.5},
                        {"day": "2026-11-15", "price": 0.60, "res": "void", "stake": 1, "sport": "nfl"},
                        {"day": "2026-11-16", "price": 0.60, "res": None, "stake": 1, "sport": "nfl"}],
               "backtest": {"bets": [{"day": "2026-11-01", "price": 0.5, "res": "hit", "stake": 1, "sport": "nfl"}]}}
        rows = edge_report.roi4_rows(doc)
        self.assertEqual(len(rows), 1)                     # live bets only, graded, never the backtest
        self.assertEqual((rows[0]["sport"], rows[0]["pr"], rows[0]["win"]), ("roi4", 0.55, True))
        self.assertIn("roi4", edge_report.OWN_ROWS)
        self.assertIn("roi4", [k for k, _, _, _ in edge_report.STRATEGIES])
        self.assertIn("roi4", edge_report.WAITING_KEYS)
        self.assertIn("roi4-posted", [k for k, _, _, _ in edge_report.STRATEGIES])
        self.assertIn("roi4-posted", edge_report.OWN_ROWS)


class DadBankTest(unittest.TestCase):
    """$5,000 at the start of each month, $100 a unit, no more money: a bet is skipped when the cash isn't free."""

    def b(self, day, stake, res, price=0.5, posted="16:00", k="", thin=False):
        pnl = None if res is None else stake * (1 - price) / price if res == "hit" else -stake if res == "miss" else 0.0
        return {"day": day, "key": day + posted + k, "stake": stake, "price": price, "res": res, "pnl": pnl,
                "posted": f"{day}T{posted}Z", "thin": thin}

    def test_month_starts_at_5000_and_keeps_the_profit(self):
        out = roi4.dad_bank([self.b("2026-12-01", 1.0, "hit"), self.b("2026-12-02", 1.0, "miss"), self.b("2026-12-02", 2.0, "hit", k="b")])
        self.assertEqual((out["start"], out["unit"]), (5000.0, 100.0))
        m = out["months"][0]
        self.assertEqual((m["start"], m["end"], m["profit"], m["bets"], m["skipped"]), (5000.0, 5200.0, 200.0, 3, 0))
        self.assertEqual(m["roi"], 0.04)
        self.assertEqual([d["bal"] for d in m["days"]], [5100.0, 5200.0])

    def test_no_unlimited_money(self):
        # $4,000 lost on day 1 leaves $1,000: day 2's $1,500 bet is skipped, the $500 one after it fits
        bets = [self.b("2026-12-01", 40.0, "miss"), self.b("2026-12-02", 15.0, "hit", posted="16:00"),
                self.b("2026-12-02", 5.0, "hit", posted="17:00")]
        m = roi4.dad_bank(bets)["months"][0]
        self.assertEqual((m["bets"], m["skipped"], m["low"], m["end"]), (2, 1, 1000.0, 1500.0))
        self.assertEqual(m["skip"], [bets[1]["key"]])                     # the skipped bet, by key (Past picks marks it)
        self.assertEqual(m["on_staked"], round(-3500 / 4500, 4))           # ROI on the $4,500 that won or lost

    def test_open_bets_tie_up_cash_and_each_day_spends_in_posted_order(self):
        bets = [self.b("2026-12-01", 30.0, None), self.b("2026-12-02", 15.0, "hit", posted="16:00"),
                self.b("2026-12-02", 10.0, "hit", posted="18:00"), self.b("2026-12-02", 10.0, "hit", posted="17:00")]
        m = roi4.dad_bank(bets)["months"][0]
        # $3,000 riding leaves $2,000 free: the 16:00 $1,500 fits, then neither $1,000 bet (17:00, 18:00) does
        self.assertEqual((m["bets"], m["skipped"], m["riding"]), (2, 2, 3000.0))
        self.assertEqual(m["end"], 6500.0)

    def test_each_month_starts_over_and_thin_bets_dont_count(self):
        bets = [self.b("2026-11-30", 40.0, "miss"), self.b("2026-12-01", 40.0, "hit"), self.b("2026-12-01", 1.0, "hit", k="t", thin=True)]
        nov, dec = roi4.dad_bank(bets)["months"]
        self.assertEqual((nov["end"], dec["start"], dec["end"], dec["bets"]), (1000.0, 5000.0, 9000.0, 1))
        self.assertEqual(roi4.dad_bank([])["months"], [])

    def test_backtest_banks(self):
        # the backtest alone, and the backtest up to the first posted day then the posted picks (no day counted twice)
        state = {"backtest": {"bets": [self.b("2026-11-10", 1.0, "hit"), self.b("2026-11-19", 1.0, "miss")]},
                 "posted": [self.b("2026-11-19", 2.0, "hit", k="p"), self.b("2026-12-01", 1.0, "miss", k="p")]}
        bt, joined = roi4.dad_banks_backtest(state)
        self.assertEqual([m["end"] for m in bt["months"]], [5000.0])
        self.assertEqual([(m["month"], m["end"], m["bets"]) for m in joined["months"]], [("2026-11", 5300.0, 2), ("2026-12", 4900.0, 1)])
        self.assertEqual(roi4.dad_banks_backtest({})[0]["months"], [])


if __name__ == "__main__":
    unittest.main()
