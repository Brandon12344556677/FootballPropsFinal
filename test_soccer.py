"""Tests for the soccer builder: ESPN parsing, the monthly history files, the goals model, matching exchange
markets to starters, the list rules (Value = No on 3+ goals), locking and grading."""
import datetime
import json
import os
import shutil
import tempfile
import unittest

import build_soccer as B
import soccer_data as D
import soccer_model as M

UTC = datetime.timezone.utc


def summary(completed=True, detail="FT"):
    """A trimmed ESPN soccer summary: a starter subbed off at 64', his replacement on at 64', a starter sent off at
    70', an unused sub, and a starter who played it all."""
    def pl(pid, name, starter, stats, plays=(), out=False, sub_in=False, pos="F"):
        return {"athlete": {"id": pid, "displayName": name}, "starter": starter, "subbedOut": out, "subbedIn": sub_in,
                "position": {"abbreviation": pos}, "plays": list(plays),
                "stats": [{"name": k, "value": v} for k, v in stats.items()]}
    clock = lambda m: {"displayValue": f"{m}'"}
    home = [pl("1", "Nico Striker", True, {"appearances": 1, "totalGoals": 2, "goalAssists": 0, "totalShots": 4, "shotsOnTarget": 3},
               plays=[{"substitution": True, "clock": clock(64)}], out=True),
            pl("2", "Sub Forward", False, {"appearances": 1, "totalGoals": 0, "totalShots": 1, "shotsOnTarget": 0},
               plays=[{"substitution": True, "clock": clock(64)}], sub_in=True, pos="SUB"),
            pl("3", "Red Card", True, {"appearances": 1, "totalGoals": 0}, plays=[{"redCard": True, "clock": clock(70)}], pos="CD-L"),
            pl("4", "Bench Only", False, {"appearances": 0})]
    away = [pl("5", "Full Ninety", True, {"appearances": 1, "totalGoals": 1, "shotsOnTarget": 1}, pos="AM")]
    return {"header": {"competitions": [{"date": "2026-12-05T15:00Z", "status": {"type": {"completed": completed, "detail": detail}},
                                         "competitors": [{"homeAway": "home", "score": "2", "team": {"id": "10", "abbreviation": "HOM", "displayName": "Home FC"}},
                                                         {"homeAway": "away", "score": "1", "team": {"id": "20", "abbreviation": "AWY", "displayName": "Away FC"}}]}]},
            "rosters": [{"homeAway": "home", "roster": home}, {"homeAway": "away", "roster": away}]}


class DataTest(unittest.TestCase):
    def test_minutes_from_substitutions_and_red_cards(self):
        m = D.parse_summary("eng.1", "77", summary())
        by = {p["id"]: p for p in m["players"]}
        self.assertEqual(m["lg"], "EPL")
        self.assertEqual(m["full"], 90)
        self.assertNotIn("4", by)                      # an unused sub isn't an appearance
        self.assertEqual(by["1"]["min"], 64)
        self.assertEqual(by["1"]["g"], 2)
        self.assertEqual(by["2"]["min"], 26)
        self.assertEqual(by["2"]["pos"], "")           # "SUB" isn't a position
        self.assertEqual(by["3"]["min"], 70)
        self.assertEqual(by["5"]["min"], 90)
        self.assertEqual((m["home"]["score"], m["away"]["score"]), (2, 1))

    def test_extra_time_and_unfinished(self):
        self.assertEqual(D.parse_summary("uefa.champions", "1", summary(detail="FT-Pens"))["full"], 120)
        self.assertEqual(D.parse_summary("uefa.champions", "1", summary(detail="AET"))["players"][-1]["min"], 120)
        self.assertIsNone(D.parse_summary("eng.1", "1", summary(completed=False)))

    def test_months_round_trip_and_only_named_months_rewritten(self):
        d = tempfile.mkdtemp()
        try:
            ms = {"1": {"id": "1", "date": "2026-11-30"}, "2": {"id": "2", "date": "2026-12-01"}}
            D.write_months(ms, {"2026-11", "2026-12"}, folder=d)
            self.assertEqual(sorted(os.listdir(d)), ["2026-11.json", "2026-12.json"])
            ms["3"] = {"id": "3", "date": "2026-12-02"}
            ms["1"]["date"] = "2026-11-30"
            before = os.path.getmtime(os.path.join(d, "2026-11.json"))
            D.write_months(ms, {"2026-12"}, folder=d)
            self.assertEqual(os.path.getmtime(os.path.join(d, "2026-11.json")), before)
            self.assertEqual(sorted(D.read_months(d)), ["1", "2", "3"])
        finally:
            shutil.rmtree(d)


def match(mid, date, home="10", away="20", hs=1, as_=1, players=()):
    return {"id": mid, "lg": "EPL", "date": date, "full": 90, "home": {"id": home, "abbr": "HOM", "score": hs},
            "away": {"id": away, "abbr": "AWY", "score": as_}, "players": list(players)}


def app(pid, g=0, mins=90, st=1, ha="home", pos="F", sot=None, name=None):
    return {"id": pid, "n": name or f"Player {pid}", "ha": ha, "pos": pos, "st": st, "min": mins, "g": g, "a": 0,
            "sh": 0, "sot": g if sot is None else sot}


class ModelTest(unittest.TestCase):
    def test_tail_is_poisson(self):
        self.assertAlmostEqual(M.at_least(0.4, 1), 0.4, places=6)
        self.assertTrue(0 < M.at_least(0.4, 3) < M.at_least(0.4, 2) < 0.4)

    def test_scorer_beats_defender_and_minutes_matter(self):
        H, S = M.History(), M.Starter()
        for i in range(20):
            m = match(str(i), f"2026-01-{i + 1:02d}", players=[app("9", g=1 if i % 2 else 0), app("4", pos="CD", mins=90),
                                                                app("12", st=0, mins=20, ha="away")])
            H.add(m)
            S.add(m)
        fw = H.predict("EPL", "9", "10", "20", True, minutes=S.minutes("9", True))
        cb = H.predict("EPL", "4", "10", "20", True, minutes=S.minutes("4", True))
        self.assertGreater(fw, cb)
        self.assertLess(H.predict("EPL", "9", "10", "20", True, minutes=20), fw)
        self.assertIsNone(H.predict("EPL", "nobody", "10", "20", True))
        self.assertLess(S.minutes("12", False), S.minutes("9", True))


def fixture(start, starters, confirmed=True, mid="500"):
    f = {"mid": mid, "lg": "EPL", "start": start, "state": "pre", "home": {"id": "10", "abbr": "HOM", "name": "Home FC"},
         "away": {"id": "20", "abbr": "AWY", "name": "Away FC"}, "confirmed": confirmed, "locked": False,
         "starters": {pid: (n, True, "F") for pid, n in starters.items()}, "side_of": {pid: "home" for pid in starters},
         "priced": {pid: {"p1": 0.40, "p2": 0.10, "p3": 0.02, "xm": 85, "rate": 0.5} for pid in starters}}
    f["et"] = start[:10]
    return f


def rung(name, line, yes, no, sp=0.02, od=500.0, ud=500.0, date="2026-12-09"):
    return {"player": name, "line": line, "date": date, "over": yes, "under": no, "od": od, "ud": ud, "tradeable": True,
            "sp": sp, "ticker": f"KXEPLGOAL-26DEC09HOMAWY-X{int(line + .5)}", "lg": "EPL"}


class PicksTest(unittest.TestCase):
    NOW = datetime.datetime(2026, 12, 9, 19, 0, tzinfo=UTC)

    def run_update(self, picks, fixtures, kx, pm=(), books=None, by_mid=None, now=None):
        return B.update_picks(picks, fixtures, None, None, now or self.NOW, by_mid or {}, kx, list(pm), books or {})

    def test_records_starters_and_value_is_no_on_three_plus(self):
        f = fixture("2026-12-09T20:00Z", {"9": "Erling Haaland", "7": "Phil Foden"})
        kx = [rung("Erling Haaland", 0.5, 0.45, 0.57), rung("Erling Haaland", 2.5, 0.03, 0.98),
              rung("Phil Foden", 2.5, 0.03, 0.98, sp=0.06), rung("Someone Else", 2.5, 0.03, 0.98)]
        picks = []
        graded, added, locked = self.run_update(picks, [f], kx)
        self.assertEqual(added, 6)            # 3 rungs x 2 sides; the player not in the lineup isn't matched
        by = {(p["player"], p["line"], p["side"]): p for p in picks}
        no3 = by[("Erling Haaland", 2.5, "under")]
        self.assertEqual((no3["price"], no3["vn"], no3["sp"]), (0.98, "K", 0.02))
        self.assertIn("V", no3["lists"])
        self.assertNotIn("V", by[("Phil Foden", 2.5, "under")]["lists"])        # bid-ask over 5c
        self.assertNotIn("V", by[("Erling Haaland", 0.5, "under")]["lists"])    # only the 3+ rung
        self.assertAlmostEqual(by[("Erling Haaland", 0.5, "over")]["prob"], 0.40)
        self.assertAlmostEqual(by[("Erling Haaland", 0.5, "under")]["prob"], 0.60)
        self.assertEqual(no3["gid"], "EPL-500")
        self.assertEqual(locked, 0)

    def test_thin_is_never_value(self):
        f = fixture("2026-12-09T20:00Z", {"9": "Erling Haaland"})
        picks = []
        self.run_update(picks, [f], [rung("Erling Haaland", 2.5, 0.03, 0.98, ud=10.0)])
        no3 = next(p for p in picks if p["side"] == "under")
        self.assertEqual(no3["th"], 1)
        self.assertEqual(no3["lists"], "")

    def test_polymarket_matched_by_kickoff_and_cheaper_wins(self):
        f = fixture("2026-12-09T20:00Z", {"9": "Erling Haaland"})
        pm = [{"slug": "astatc-epl-hom-awy-2026-12-09-g-erlhaa-gte3", "player": "Erling Haaland", "line": 2.5, "start": "2026-12-09T20:00:00Z"}]
        books = {pm[0]["slug"]: {"ask": 0.04, "bid": 0.03, "over": 200.0, "under": 300.0}}
        picks = []
        self.run_update(picks, [f], [rung("Erling Haaland", 2.5, 0.04, 0.98)], pm, books)
        no3 = next(p for p in picks if p["side"] == "under")
        self.assertEqual((no3["pp"], no3["kp"], no3["price"], no3["vn"], no3["sp"]), (0.97, 0.98, 0.97, "P", 0.01))
        self.assertIn("V", no3["lists"])
        import depth
        links = depth.exchange_links(picks, lambda p: False)
        self.assertEqual(links["EPL-500"]["p"], "epl-hom-awy-2026-12-09")

    def test_a_name_two_starters_share_is_not_guessed(self):
        f = fixture("2026-12-09T20:00Z", {"9": "Danny Silva", "8": "Daniel Silva"})
        picks = []
        self.run_update(picks, [f], [rung("D. Silva", 0.5, 0.3, 0.72)])
        self.assertEqual(picks, [])

    def test_unconfirmed_lineups_record_nothing(self):
        picks = []
        self.run_update(picks, [fixture("2026-12-09T20:00Z", {"9": "Erling Haaland"}, confirmed=False)],
                        [rung("Erling Haaland", 0.5, 0.45, 0.57)])
        self.assertEqual(picks, [])

    def test_locks_thirty_minutes_before_and_then_freezes(self):
        f = fixture("2026-12-09T20:00Z", {"9": "Erling Haaland"})
        picks = []
        self.run_update(picks, [f], [rung("Erling Haaland", 2.5, 0.03, 0.98)])
        later = datetime.datetime(2026, 12, 9, 19, 35, tzinfo=UTC)
        _, _, locked = self.run_update(picks, [f], [rung("Erling Haaland", 2.5, 0.10, 0.91)], now=later)
        self.assertEqual(locked, 2)
        no3 = next(p for p in picks if p["side"] == "under")
        self.assertTrue(no3["lk"])
        f["locked"] = True
        self.run_update(picks, [f], [rung("Erling Haaland", 2.5, 0.20, 0.81)],
                        now=datetime.datetime(2026, 12, 9, 19, 45, tzinfo=UTC))
        self.assertEqual(no3["price"], 0.98)
        self.assertIn("V", no3["lists"])

    def test_top25_one_side_per_player(self):
        f = fixture("2026-12-09T20:00Z", {"4": "Centre Back"})
        f["priced"]["4"] = {"p1": 0.03, "p2": 0.0005, "p3": 0.00001, "xm": 90, "rate": 0.03}
        picks = []
        self.run_update(picks, [f], [rung("Centre Back", 0.5, 0.04, 0.97), rung("Centre Back", 1.5, 0.01, 0.99)])
        tops = [p for p in picks if "T" in p["lists"]]
        self.assertEqual(len(tops), 1)
        self.assertEqual((tops[0]["line"], tops[0]["side"]), (1.5, "under"))


class GradeTest(unittest.TestCase):
    NOW = datetime.datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

    def pick(self, line=2.5, side="under", pid="9"):
        return {"mid": "500", "pid": pid, "line": line, "side": side, "res": None, "start": "2026-12-09T20:00Z"}

    def test_hit_miss_and_void(self):
        by_mid = {"500": match("500", "2026-12-09", players=[app("9", g=3), app("7", g=0, st=0, mins=20), app("4", g=1)])}
        p = self.pick()
        self.assertTrue(B.grade(p, by_mid, self.NOW))
        self.assertEqual((p["res"], p["actual"]), ("miss", 3))
        p = self.pick(line=0.5, side="over", pid="4")
        B.grade(p, by_mid, self.NOW)
        self.assertEqual(p["res"], "hit")
        p = self.pick(pid="7")                       # came off the bench: both exchanges void him
        B.grade(p, by_mid, self.NOW)
        self.assertEqual(p["res"], "dnp")
        p = self.pick(pid="99")                      # not in the match at all
        B.grade(p, by_mid, self.NOW)
        self.assertEqual(p["res"], "dnp")

    def test_no_result_waits_then_voids(self):
        p = self.pick()
        self.assertFalse(B.grade(p, {}, self.NOW))
        self.assertTrue(B.grade(p, {}, self.NOW + datetime.timedelta(days=1)))
        self.assertEqual(p["res"], "dnp")

    def test_record_units(self):
        picks = [{"res": "hit", "lists": "V", "price": 0.98, "px0": 0.98}, {"res": "miss", "lists": "V", "price": 0.97, "px0": 0.97},
                 {"res": "dnp", "lists": "V", "price": 0.97}]
        r = B.record(picks)
        self.assertEqual((r["V"]["n"], r["V"]["hit"]), (2, 1))
        self.assertAlmostEqual(r["V"]["units"], round(1 / 0.98 - 1 - 1, 2))
        self.assertEqual(r["A"]["n"], 2)


class WiringTest(unittest.TestCase):
    def test_soccer_is_featured_and_on_the_tracker(self):
        import build_today
        import edge_report
        import watchdog
        self.assertNotIn("soccer", build_today.NOT_FEATURED)      # featured like the other sports since Dec 12, 2026
        self.assertIn("soccer", [s[0] for s in build_today.SPORTS])
        keys = {s[0] for s in edge_report.STRATEGIES}
        self.assertTrue({"soccer-value", "soccer-top", "all-soccer"} <= keys)
        self.assertIn("/soccer.html", watchdog.BOARDS)
        self.assertTrue(watchdog.PLACEHOLDER_RE.search("__SOCCERDATA__"))

    def test_value_rule_is_the_backtested_one(self):
        self.assertEqual((B.VALUE_LINE, B.VALUE_SIDE, B.VALUE_MAX_SPREAD), (2.5, "under", 0.05))
        self.assertEqual(B.LOCK_MIN, 30)


if __name__ == "__main__":
    unittest.main()
