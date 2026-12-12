"""build_wnba.py: the WNBA board (a copy of the NBA builder, priced on Kalshi only)."""
import datetime
import unittest

import build_wnba as W
import build_today
import kalshi


def player(pid, name, team, n=10):
    g = [[2026, f"2026-07-{d:02d}", "SEA", "REG", 15, 5, 3, 2, 1, 0, 2, 30, 6, 12, 1, 2, 1, 1, None, None]
         for d in range(1, n + 1)]
    return {"id": pid, "n": name, "p": "G", "t": team, "g": g}


class WnbaBoard(unittest.TestCase):
    def test_season_is_the_calendar_year(self):
        self.assertEqual(W.season_year(datetime.date(2026, 5, 16)), 2026)
        self.assertEqual(W.season_year(datetime.date(2026, 10, 30)), 2026)
        self.assertEqual(W.pick_season("2027-06-01"), 2027)

    def test_scan_window(self):
        d = W.scan_dates(2025)
        self.assertEqual(d[0], "2025-11-10")            # newest first, through the Finals
        self.assertEqual(d[-1], "2025-04-25")

    def test_files_and_teams(self):
        self.assertEqual((W.STATS_FILE, W.PICKS_FILE, W.DATA_FILE, W.PAGE, W.TEMPLATE),
                         ("wnba_stats.json", "wnba_picks.json", "wnba.json", "wnba.html", "wnba_template.html"))
        self.assertTrue(W.nba_game("LV", "NY"))
        self.assertFalse(W.nba_game("LAL", "BOS"))      # NBA teams are not WNBA games
        self.assertIn("wnba", build_today.NOT_FEATURED)

    def test_no_polymarket(self):
        self.assertEqual(W.fetch_markets(), [])
        self.assertEqual(W.fetch_markets_us({}), [])

    def test_kalshi_series(self):
        self.assertEqual(set(kalshi.SERIES["wnba"].values()), {"pts", "reb", "ast", "tpm"})

    def test_kalshi_rungs_become_games(self):
        a = player("1", "A'ja Wilson", "LV")
        by_key = {W.pkey(a["n"]): a}
        slate = [{"away": "NY", "home": "LV", "date": "2027-06-01", "start": "2027-06-02T02:00Z"}]
        mk = [{"player": "A'ja Wilson", "sk": "pts", "line": 19.5, "date": "2027-06-01", "over": 0.6, "under": 0.42},
              {"player": "A'ja Wilson", "sk": "reb", "line": 8.5, "date": "2027-06-01", "over": 0.5, "under": 0.52},
              {"player": "Nobody Known", "sk": "pts", "line": 9.5, "date": "2027-06-01"},
              {"player": "A'ja Wilson", "sk": "stl", "line": 1.5, "date": "2027-06-01"}]       # no WNBA steals series
        g = W.kalshi_games(mk, by_key, slate)
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]["away"], g[0]["home"], g[0]["date"]), ("NY", "LV", "2027-06-01"))
        pms = [m["pm"] for m in g[0]["markets"]]
        self.assertEqual([(p["statText"], p["line"]) for p in pms], [("points", 19.5), ("rebounds", 8.5)])
        self.assertTrue(all(p["over"] is None and p["under"] is None and not p["tradeable"] for p in pms))
        self.assertEqual([W.mkt_stat_key(p["statText"]) for p in pms], ["pts", "reb"])

    def test_no_game_no_pick(self):
        a = player("1", "Napheesa Collier", "MIN")
        g = W.kalshi_games([{"player": "Napheesa Collier", "sk": "pts", "line": 20.5, "date": "2027-06-01"}],
                           {W.pkey(a["n"]): a}, [{"away": "NY", "home": "LV", "date": "2027-06-01"}])
        self.assertEqual(g, [])
        self.assertEqual(W.kalshi_games(None, {}, []), [])


class WnbaPlayersAndSearch(unittest.TestCase):
    def test_player_pages_and_search(self):
        import build_players as P
        self.assertEqual(P.SPORT_NAME["wnba"], "WNBA")
        self.assertNotIn("wnba", P.NO_PAGES)              # player pages, though off the featured feeds
        self.assertEqual(P.cols_for("wnba", "G")[0], "pts")
        rows = build_today.search_rows("wnba", {"season": 2026, "players": [
            {"id": 1, "n": "A'ja Wilson", "t": "LV", "p": "C", "g": [[2026, "2026-10-10"]]},
            {"id": 2, "n": "Old Timer", "t": "LV", "p": "G", "g": [[2023, "2023-07-01"]]}]})
        self.assertEqual(rows, [["wnba", "1", "A'ja Wilson", "LV", "C"]])
        with open("index.html", encoding="utf-8") as f:
            self.assertIn("wnba:'WNBA'", f.read())       # the home search labels them


if __name__ == "__main__":
    unittest.main()
