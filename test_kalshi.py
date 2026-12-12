"""Tests for kalshi.py (Kalshi prices, side by side with Polymarket) and the builders' use of it.
Markets are shaped like Kalshi's /markets responses.

Run:  python -m unittest test_kalshi -v
"""
import unittest

import depth
import kalshi
import build as NFL
import build_mlb as MLB


def market(event="KXMLBHIT-26OCT072000TBNYY", sub="Trent Grisham: 2+", strike=1.5, yb="0.1800", ya="0.2000", na="0.8200",
           **kw):
    m = {"event_ticker": event, "ticker": event + "-NYYTGRISHAM12-2", "yes_sub_title": sub, "floor_strike": strike,
         "strike_type": "greater", "yes_bid_dollars": yb, "yes_ask_dollars": ya, "no_ask_dollars": na, "status": "active"}
    m.update(kw)
    return m


def pick(**kw):
    p = {"res": None, "player": "Trent Grisham", "stat": "h", "line": 1.5, "side": "over", "price": 0.22,
         "pp": 0.22, "vn": "P", "start": "2026-10-08T00:05Z", "date": "2026-10-08"}
    p.update(kw)
    return p


class Parse(unittest.TestCase):
    def test_rung(self):
        k = kalshi.parse(market(yes_ask_size_fp="300.00", yes_bid_size_fp="20.00"), "h")
        self.assertEqual(k, {"player": "Trent Grisham", "sk": "h", "line": 1.5, "date": "2026-10-07",
                             "over": 0.2, "under": 0.82, "tradeable": True,
                             "ticker": "KXMLBHIT-26OCT072000TBNYY-NYYTGRISHAM12-2",
                             "sp": 0.02, "od": 60.0, "ud": 16.4})      # 300 x 20c offered to buy the over, 20 x 82c the under

    def test_nfl_event_has_no_time(self):
        k = kalshi.parse(market(event="KXNFLRECYDS-26OCT11HOUTEN", sub="Calvin Ridley: 50+", strike=49.5), "rec_yds")
        self.assertEqual((k["line"], k["date"]), (49.5, "2026-10-11"))

    def test_structured_rung(self):
        # Kalshi listed most of the 2026 WNBA season as "structured" markets: the same "Player: N+" rung
        k = kalshi.parse(market(event="KXWNBAPTS-26AUG21MINWSH", sub="Georgia Amoore: 15+", strike=14.5,
                                strike_type="structured"), "pts")
        self.assertEqual((k["player"], k["line"], k["date"]), ("Georgia Amoore", 14.5, "2026-08-21"))
        self.assertIsNone(kalshi.parse(market(strike_type="between"), "h"))

    def test_no_bid_means_no_under(self):
        k = kalshi.parse(market(yb="0.0000", ya="0.0500", na="1.0000"), "h")
        self.assertEqual((k["over"], k["under"], k["tradeable"]), (0.05, None, True))

    def test_wide_spread_not_tradeable(self):
        self.assertFalse(kalshi.parse(market(yb="0.2000", ya="0.4000", na="0.8000"), "h")["tradeable"])

    def test_not_a_rung(self):
        self.assertIsNone(kalshi.parse(market(sub="Trent Grisham: 2+", strike=2.5), "h"))   # strike disagrees with N+
        self.assertIsNone(kalshi.parse(market(sub="Both teams 14+ points"), "h"))
        self.assertIsNone(kalshi.parse(market(strike_type="custom"), "h"))
        self.assertIsNone(kalshi.parse(market(status="settled"), "h"))


class Pricing(unittest.TestCase):
    def test_best(self):
        self.assertEqual(kalshi.best(0.50, 0.48), (0.48, "K"))
        self.assertEqual(kalshi.best(0.48, 0.50), (0.48, "P"))
        self.assertEqual(kalshi.best(0.50, 0.50), (0.50, "P"))      # a tie stays on Polymarket
        self.assertEqual(kalshi.best(None, 0.40), (0.40, "K"))
        self.assertEqual(kalshi.best(None, None), (None, None))

    def test_et_date(self):
        self.assertEqual(kalshi.et_date("2026-10-08T02:05Z"), "2026-10-07")     # 10:05 PM EDT
        self.assertEqual(kalshi.et_date("2026-10-07T17:05Z"), "2026-10-07")
        self.assertIsNone(kalshi.et_date(None))

    def test_apply_cheaper_wins_each_side(self):
        mk = [kalshi.parse(market(), "h")]
        over, under = pick(), pick(side="under", price=0.80, pp=0.80)
        n = kalshi.apply([over, under], mk, MLB.pkey, lambda p: True)
        self.assertEqual(n, 2)
        self.assertEqual((over["price"], over["vn"], over["kp"]), (0.2, "K", 0.2))       # Kalshi 20c < Polymarket 22c
        self.assertEqual((under["price"], under["vn"], under["kp"]), (0.8, "P", 0.82))   # Polymarket 80c < Kalshi 82c
        self.assertEqual((over["ks"], under["ks"]), (2, 2))                              # Kalshi's 18-20c spread, in cents

    def test_apply_needs_same_line_and_game_day(self):
        mk = [kalshi.parse(market(), "h")]
        other_line = pick(line=0.5)
        other_day = pick(start="2026-10-09T00:05Z")
        kalshi.apply([other_line, other_day], mk, MLB.pkey, lambda p: True)
        self.assertEqual([p["kp"] for p in (other_line, other_day)], [None, None])
        self.assertEqual([p["vn"] for p in (other_line, other_day)], ["P", "P"])

    def test_apply_name_spelling(self):
        mk = [kalshi.parse(market(sub="Ángel Martínez Jr.: 2+"), "h")]
        p = pick(player="Angel Martinez")
        kalshi.apply([p], mk, MLB.pkey, lambda p: True)
        self.assertEqual(p["kp"], 0.2)

    def test_apply_kalshi_only(self):
        p = pick(price=None, pp=None, vn=None)
        kalshi.apply([p], [kalshi.parse(market(), "h")], MLB.pkey, lambda p: True)
        self.assertEqual((p["price"], p["vn"]), (0.2, "K"))

    def test_apply_skips_locked_and_graded(self):
        mk = [kalshi.parse(market(), "h")]
        locked, graded = pick(lk="2026-10-07T23:50Z"), pick(res="hit")
        kalshi.apply([locked, graded], mk, MLB.pkey, lambda p: not p.get("lk"))
        self.assertEqual([p.get("kp") for p in (locked, graded)], [None, None])
        self.assertEqual([p["price"] for p in (locked, graded)], [0.22, 0.22])

    def test_apply_unreachable_keeps_last_kalshi_price(self):
        p = pick(kp=0.19, price=0.19, vn="K")
        kalshi.apply([p], None, MLB.pkey, lambda p: True)
        self.assertEqual((p["kp"], p["price"], p["vn"]), (0.19, 0.19, "K"))

    def test_apply_delisted_clears_kalshi_price(self):
        p = pick(kp=0.19, price=0.19, vn="K")
        kalshi.apply([p], [], MLB.pkey, lambda p: True)
        self.assertEqual((p["kp"], p["price"], p["vn"]), (None, 0.22, "P"))

    def test_apply_legacy_pick_price_is_polymarket(self):
        p = pick(pp=None, vn=None, price=0.30, line=3.5)        # recorded before Kalshi; no Kalshi rung at 3.5
        kalshi.apply([p], [kalshi.parse(market(), "h")], MLB.pkey, lambda p: True)
        self.assertEqual((p["pp"], p["price"], p["vn"]), (0.30, 0.30, "P"))

    def test_mlb_refresh_keeps_kalshi_when_cheaper(self):
        p = pick(kp=0.19, price=0.19, vn="K", start="2099-10-08T00:05Z")   # a game still ahead (not locked)
        MLB.refresh_price(p, {"over": 0.25, "under": 0.77, "tradeable": True})
        self.assertEqual((p["pp"], p["price"], p["vn"]), (0.25, 0.19, "K"))


class NFLBoard(unittest.TestCase):
    def test_kalshi_board_only_this_weeks_game(self):
        mk = [kalshi.parse(market(event="KXNFLRECYDS-26OCT11HOUTEN", sub="Calvin Ridley: 50+", strike=49.5,
                                  yb="0.4500", ya="0.4700", na="0.5500"), "rec_yds"),
              kalshi.parse(market(event="KXNFLRECYDS-26OCT18HOUTEN", sub="Calvin Ridley: 60+", strike=59.5), "rec_yds")]
        names = {"calvin ridley": "nfl-hou-ten-2026-10-11"}
        sgs = {"nfl-hou-ten-2026-10-11": {"date": "2026-10-11"}}
        self.assertEqual(NFL.kalshi_board(mk, names, sgs), {"calvin ridley|rec_yds|49.5": [47, 55, 0, 0]})

    def test_make_pick_records_venue(self):
        mp = {"over": 0.6, "under": 0.4, "lo": 0.5, "hi": 0.7, "neff": 8.0}
        pl = {"id": "1", "n": "Calvin Ridley", "p": "WR", "t": "TEN"}
        p = NFL.make_pick("live", "g", 2026, 6, "2026-10-11", pl, "HOU", "rec_yds", 49.5, mp, 47, "r", pp=49, kp=47)
        self.assertEqual((p["price"], p["pp"], p["kp"], p["vn"]), (47, 49, 47, "K"))


class Depth(unittest.TestCase):
    def test_usd_within_two_cents(self):
        # 26 @ 85c and 51 @ 87c count; 545 @ 88c is 3c worse than the best and doesn't
        self.assertEqual(depth.usd_within([(0.85, 26), (0.87, 51), (0.88, 545)]), round(0.85 * 26 + 0.87 * 51, 2))
        self.assertEqual(depth.usd_within([]), 0.0)

    def test_pmus_book_sides(self):
        md = {"offers": [{"px": {"value": "0.8500"}, "qty": "26"}, {"px": {"value": "0.8700"}, "qty": "51"}],
              "bids": [{"px": {"value": "0.8100"}, "qty": "26"}, {"px": {"value": "0.0100"}, "qty": "8206"}]}
        b = depth.pmus_book(md)
        self.assertEqual((b["ask"], b["bid"]), (0.85, 0.81))
        self.assertEqual(b["over"], round(0.85 * 26 + 0.87 * 51, 2))
        self.assertEqual(b["under"], round(0.19 * 26, 2))        # buy the under at 1 - 81c; the 1c bid is far off

    def test_kalshi_book_sides(self):
        ob = {"orderbook_fp": {"no_dollars": [["0.9400", "100"], ["0.9500", "10"]], "yes_dollars": [["0.0400", "500"]]}}
        b = depth.kalshi_book(ob)
        self.assertEqual(b["over"], round(0.05 * 10 + 0.06 * 100, 2))   # over at 1 - No bid: 5c x 10, 6c x 100
        self.assertEqual(b["under"], round(0.96 * 500, 2))

    def test_choose_cheaper_with_enough_money(self):
        p = {"pp": 0.50, "pd": 100.0, "kp": 0.47, "kd": 10.0}
        depth.choose(p)                                    # Kalshi is cheaper but thin: Polymarket
        self.assertEqual((p["price"], p["vn"], p["th"]), (0.50, "P", None))
        p = {"pp": 0.50, "pd": 100.0, "kp": 0.47, "kd": 30.0}
        depth.choose(p)
        self.assertEqual((p["price"], p["vn"], p["th"]), (0.47, "K", None))
        p = {"pp": 0.50, "pd": 5.0, "kp": 0.47, "kd": None}
        depth.choose(p)                                    # neither known to be deep: cheaper, marked thin
        self.assertEqual((p["price"], p["vn"], p["th"]), (0.47, "K", 1))
        p = {"pp": None, "kp": None}
        depth.choose(p)
        self.assertEqual((p["price"], p["vn"], p["th"]), (None, None, None))

    def test_launch_day_unchecked_picks(self):
        base = {"lists": "TV", "date": "2026-10-07", "vn": None, "th": None}
        self.assertTrue(depth.unchecked(base))                                   # recommended before the rule ran
        self.assertFalse(depth.unchecked(dict(base, vn="P")))                    # checked by the rule
        self.assertFalse(depth.unchecked(dict(base, lists="")))                  # never recommended
        self.assertFalse(depth.unchecked(dict(base, date="2026-10-06")))         # earlier history stays

    def test_verify_reads_books_only_for_candidates(self):
        real = depth.fetch_kalshi
        calls = []
        depth.fetch_kalshi = lambda t: calls.append(t) or {"over": 80.0, "under": 0.0}
        try:
            want, skip = {"kp": 0.4, "kd": 3.0, "_kt": "T1", "side": "over", "th": 1}, \
                         {"kp": 0.4, "kd": 3.0, "_kt": "T2", "side": "over", "th": 1}
            n = depth.verify([want, skip], lambda p: p is want)
        finally:
            depth.fetch_kalshi = real
        self.assertEqual((n, calls), (1, ["T1"]))
        self.assertEqual((want["kd"], want["price"], want["th"]), (80.0, 0.4, None))
        self.assertEqual(skip["kd"], 3.0)


class NeverCertain(unittest.TestCase):
    """No chance above 99% (or below 1%) is ever produced or shown."""
    def test_models_cap_at_99(self):
        import build_nhl as NHL, build_nba as NBA
        sure, boost = [80.0] * 30, (2.0, 2.0)              # 30 games far over the line, calibrated up
        for mp in (NFL.model_prob(sure, 0.5, "yards", cal=boost), MLB.model_prob(sure, 0.5, 1.0, cal=boost),
                   NHL.model_prob(sure, 0.5, 1.0, cal=boost), NBA.model_prob(sure, 0.5, 1.0, cal=boost)):
            self.assertEqual((mp["over"], round(mp["under"], 6)), (0.99, 0.01))
            self.assertLessEqual(mp["hi"], 0.99)
            self.assertLessEqual(mp["lo"], 0.99)

    def test_recorded_picks_are_capped_for_display(self):
        import build_today as T
        self.assertEqual((T.cap(0.997), T.cap(0.002), T.cap(0.6), T.cap(None)), (0.99, 0.01, 0.6, None))


if __name__ == "__main__":
    unittest.main()


class MLBValueUndersOnly(unittest.TestCase):
    def test_record_counts_unders_and_shows_old_overs_beside_it(self):
        def p(side, res, price):
            return {"src": "live", "res": res, "lists": "V", "side": side, "price": price, "date": "2026-10-10",
                    "rec": "2026-10-10T12:00:00Z"}
        r = MLB.live_record([p("under", "hit", 0.5), p("under", "miss", 0.5), p("over", "hit", 0.4), p("over", "miss", 0.4)])
        self.assertEqual((r["V"]["n"], r["V"]["hit"], r["V"]["units"]), (2, 1, 0.0))
        self.assertEqual((r["Vpre"]["n"], r["Vpre"]["hit"], r["Vpre"]["units"]), (2, 1, 0.5))

    def test_only_unders_can_be_value(self):
        self.assertEqual(MLB.VALUE_SIDES, ("under",))
