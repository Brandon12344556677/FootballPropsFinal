"""The soccer Player tab's data: the extra ESPN stats (saves, goals conceded, fouls, cards, offsides), the gradual
re-read of older matches (soccer_data.refresh_stats) and the compact player-log file (build_soccer.players_doc)."""
import datetime
import unittest
from unittest import mock

import build_soccer as B
import soccer_data as D
from test_soccer import summary


def gk_summary():
    s = summary()
    s["rosters"][1]["roster"].append({"athlete": {"id": "9", "displayName": "Keeper Kay"}, "starter": True, "subbedOut": False,
                                      "position": {"abbreviation": "G"}, "plays": [],
                                      "stats": [{"name": k, "value": v} for k, v in
                                                {"appearances": 1, "saves": 5, "goalsConceded": 2, "yellowCards": 1}.items()]})
    return s


class ExtraStats(unittest.TestCase):
    def test_saves_and_cards_parsed_and_version_set(self):
        m = D.parse_summary("eng.1", "77", gk_summary())
        self.assertEqual(m["v"], D.STATS_V)
        k = next(p for p in m["players"] if p["id"] == "9")
        self.assertEqual((k["sv"], k["gc"], k["yc"], k["rc"], k["fc"], k["off"]), (5, 2, 1, 0, 0, 0))

    def test_refresh_rereads_old_matches_newest_first(self):
        old = {"1": {"id": "1", "lg": "EPL", "date": "2026-11-01", "players": []},
               "2": {"id": "2", "lg": "EPL", "date": "2026-11-20", "players": []},
               "3": {"id": "3", "lg": "EPL", "date": "2026-11-25", "players": [], "v": D.STATS_V}}
        asked = []

        def fake_fetch(todo):
            asked.extend(todo)
            return [dict(old[eid], v=D.STATS_V, players=[{"id": "x"}]) for _, eid in todo]
        with mock.patch.object(D, "_fetch", fake_fetch), mock.patch.object(D, "write_months") as wm:
            self.assertEqual(D.refresh_stats(old, budget=1), 1)
        self.assertEqual(asked, [("eng.1", "2")])          # the newest old match; "3" is already current
        self.assertEqual(old["2"]["v"], D.STATS_V)
        self.assertEqual(wm.call_args[0][1], {"2026-11"})


class PlayersDoc(unittest.TestCase):
    def test_rows_and_old_matches_carry_five_stats(self):
        new = D.parse_summary("eng.1", "77", gk_summary())
        old = dict(new, id="70", date="2026-11-01", v=1)
        older_than_a_year = dict(new, id="1", date="2025-01-01")
        doc = B.players_doc({"77": new, "70": old, "1": older_than_a_year}, datetime.date(2026, 12, 12))
        self.assertEqual(doc["stats"], B.PSTATS)
        self.assertEqual([m[0] for m in doc["m"]], ["2026-11-01", "2026-12-05"])   # oldest first, last year only
        kay = next(p for p in doc["p"] if p[1] == "Keeper Kay")
        self.assertEqual((kay[2], kay[3]), ("AWY", "GK"))
        self.assertEqual(len(kay[4][0]), 3 + 5)            # the version-1 match: minutes, goals, assists, shots, on target
        row = kay[4][1]
        self.assertEqual(len(row), 3 + len(B.PSTATS))
        self.assertEqual(row[3 + B.PSTATS.index("sv")], 5)
        self.assertEqual(row[1], 0)                          # away

    def test_position_groups(self):
        self.assertEqual([B.pos_group(p) for p in ("G", "CD-L", "LB", "CM-R", "AM", "CF", "F", "")],
                         ["GK", "DEF", "DEF", "MID", "MID", "FWD", "FWD", ""])


if __name__ == "__main__":
    unittest.main()
