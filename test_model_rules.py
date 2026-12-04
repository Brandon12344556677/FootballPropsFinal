"""The team dashboard's Rules tab: model_rules.py (numbers read from the builders) and rules_review.py (the weight review)."""
import json
import math
import random
import unittest

import build as nfl
import build_mlb as mlb
import build_nba as nba
import build_nhl as nhl
import build_tennis as tennis
import model_rules
import rules_review


def weights(step):
    return dict(step["w"])


def find(steps, title):
    return next(s for s in steps if s["t"].startswith(title))


class RulesDoc(unittest.TestCase):
    def setUp(self):
        self.doc = model_rules.rules_doc({"w": 0.1, "n": 1000, "brierModel": 0.18, "brierMarket": 0.17},
                                         {"nfl": 1.16, "nba": 1.02})
        self.sp = {s["key"]: s for s in self.doc["sports"]}

    def test_every_sport_and_the_shared_rules(self):
        self.assertEqual(list(self.sp), ["nfl", "nba", "nhl", "mlb", "tennis"])
        for s in self.doc["sports"]:
            self.assertTrue(s["steps"] and s["lists"], s["key"])
        self.assertTrue(self.doc["shared"])
        json.dumps(self.doc)   # serializable

    def test_numbers_come_from_the_builders(self):
        w = weights(find(self.sp["nfl"]["steps"], "1."))
        self.assertEqual(w["Every stat: games used"], f"{nfl.MODEL['maxGames']:g}")
        self.assertEqual(w["Every stat: half-life"], f"{nfl.MODEL['halfLife']:g} games")
        w = weights(find(self.sp["nfl"]["lists"], "Value"))
        self.assertEqual(w["Gap"], f"{nfl.VALUE_MIN_EDGE * 100:g} points to {nfl.VALUE_MAX_EDGE * 100:g} points")
        w = weights(find(self.sp["nba"]["steps"], "2."))
        self.assertTrue(w["Opponent defense strength"].startswith(f"{nba.CTX['gamma']:g} "))
        self.assertTrue(w["Minutes strength"].startswith(f"{nba.CTX['minutes']:g} "))
        w = weights(find(self.sp["nhl"]["steps"], "2."))
        self.assertEqual(w["Back-to-back"], f"{nhl.CTX['b2b'] * 100:+g}%")
        w = weights(find(self.sp["mlb"]["lists"], "Value"))
        self.assertEqual(w["Sides"], ", ".join(mlb.VALUE_SIDES))
        w = weights(find(self.sp["tennis"]["steps"], "2."))
        self.assertEqual(w["Surface share"], f"{tennis.ELO['surfW'] * 100:.0f}%")
        w = weights(find(self.sp["nfl"]["steps"], "4."))
        self.assertEqual(len(w), len(nfl.TRADE_LAMBDA))

    def test_calibration_rows_cover_every_cal_stat(self):
        for key, mod in (("nfl", nfl), ("nba", nba), ("nhl", nhl), ("mlb", mlb)):
            w = find(self.sp[key]["steps"], "Per-stat calibration")["w"]
            self.assertEqual(len(w), len(mod.CAL), key)

    def test_page_temperature_only_where_known(self):
        self.assertTrue(any(s["t"].startswith("Temperature") for s in self.sp["nfl"]["steps"]))
        self.assertFalse(any(s["t"].startswith("Temperature") for s in self.sp["mlb"]["steps"]))   # no calT given

    def test_nothing_private(self):
        text = json.dumps(self.doc).lower()
        for word in ("rules.enc", "private-", "roi4", "4% return"):
            self.assertNotIn(word, text)

    def test_move_and_recent_share(self):
        self.assertEqual(model_rules.move(1.1, 0.0), "+0.0%")
        self.assertEqual(model_rules.move(1.1, 1.0), "+10.0%")
        self.assertAlmostEqual(model_rules.recent_share(1e9, 20), 0.5, places=6)


def doc_of(rows, cols=("src", "date", "start", "prob", "price", "px0", "res", "side", "lists", "adj", "neff", "mv", "stat")):
    return {"cols": list(cols), "picks": [[r.get(c) for c in cols] for r in rows]}


def fake_rows(n_days=20, per_day=60, said=0.75, true=0.65, seed=1, price=None, mv=2):
    rnd = random.Random(seed)
    out = []
    for d in range(n_days):
        day = f"2026-11-{d + 1:02d}"
        for _ in range(per_day):
            out.append({"src": "live", "date": day, "start": f"{day}T23:00Z", "prob": said,
                        "price": price if price is not None else true, "px0": price if price is not None else true,
                        "res": "hit" if rnd.random() < true else "miss", "side": "over", "lists": "",
                        "adj": 1.0, "neff": 25.0, "mv": mv, "stat": "pts"})
    return out


class Review(unittest.TestCase):
    def test_split_keeps_later_days_apart(self):
        rs = rules_review.rows("nba", doc_of(fake_rows()), 2)
        tr, te, span = rules_review.split(rs)
        self.assertTrue(max(r["day"] for r in tr) < min(r["day"] for r in te))
        self.assertEqual(span["test"][0], min(r["day"] for r in te))

    def test_only_this_model_version_and_live_graded(self):
        rows = fake_rows(n_days=6, per_day=5) + fake_rows(n_days=6, per_day=5, mv=1)
        rows[0]["src"] = "bt"
        rows[1]["res"] = "push"
        rs = rules_review.rows("nba", doc_of(rows), 2)
        self.assertEqual(len(rs), 28)

    def test_unreal_price_has_no_units(self):
        rows = fake_rows(n_days=1, per_day=2)
        rows[0]["price"], rows[0]["px0"] = 0.05, 0.05      # under depth.REAL_MIN
        rs = rules_review.rows("nhl", doc_of(rows), 2)
        self.assertIsNone(rs[0]["px"])
        self.assertIsNotNone(rs[1]["px"])

    def test_nfl_prices_in_cents(self):
        rows = fake_rows(n_days=1, per_day=1, price=55)
        rs = rules_review.rows("nfl", doc_of(rows), 2)
        self.assertAlmostEqual(rs[0]["px"], 0.55)

    def test_overconfident_chance_is_caught(self):
        rs = rules_review.rows("nba", doc_of(fake_rows(said=0.80, true=0.62)), 2)
        tr, te, _ = rules_review.split(rs)
        st = rules_review.check_stretch(tr, te)
        self.assertLess(st["fit"], 1.0)
        self.assertEqual(st["verdict"], "change")

    def test_calibrated_chance_is_kept(self):
        rs = rules_review.rows("nba", doc_of(fake_rows(said=0.70, true=0.70, seed=3)), 2)
        tr, te, _ = rules_review.split(rs)
        self.assertEqual(rules_review.check_stretch(tr, te)["verdict"], "keep")

    def test_roi_flat_units_at_lock_price(self):
        rs = [{"day": "d1", "px": 0.5, "y": 1}, {"day": "d2", "px": 0.5, "y": 0}, {"day": "d3", "px": None, "y": 1}]
        r = rules_review.roi(rs)
        self.assertEqual(r["n"], 2)
        self.assertAlmostEqual(r["roi"], 0.0)

    def test_review_and_findings_run(self):
        docs = [("nba", doc_of(fake_rows(said=0.80, true=0.62))), ("tennis", doc_of(fake_rows(n_days=2)))]
        rev = rules_review.review(docs)
        nba_r = next(s for s in rev["sports"] if s["key"] == "nba")
        self.assertTrue(any(f["k"] == "change" for f in nba_r["findings"]))
        json.dumps(rev)

    def test_logit_sig_round_trip(self):
        for p in (0.1, 0.5, 0.93):
            self.assertAlmostEqual(rules_review.sig(rules_review.logit(p)), p)
        self.assertTrue(math.isfinite(rules_review.logit(1.0)))


if __name__ == "__main__":
    unittest.main()
