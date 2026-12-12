import unittest

import splits


def row(pid, team, opp, date, mins=30, pos="G", pts=10, season=2026, name=None):
    return {"pid": pid, "name": name or pid, "team": team, "opp": opp, "date": date, "gid": team + opp + date,
            "min": mins, "pos": pos, "pts": pts, "season": season}


class TeammateOut(unittest.TestCase):
    def rows(self):
        dates = [f"2026-11-{d:02d}" for d in range(1, 11)]
        r = [row("a", "AAA", "ZZZ", d) for d in dates]                          # plays every game
        r += [row("b", "AAA", "ZZZ", d) for d in dates if d not in ("2026-11-04", "2026-11-10")]  # misses two
        r += [row("c", "AAA", "ZZZ", d, mins=10) for d in dates]                 # bench: under 20 minutes
        r += [row("d", "AAA", "ZZZ", d) for d in dates[:6]]                       # traded away after six games
        r += [row("d", "BBB", "ZZZ", d) for d in dates[6:]]
        r += [row("e", "AAA", "ZZZ", d) for d in dates[5:]]                       # joined midway, never missed
        return r

    def test_misses_and_who_counts(self):
        out = splits.teammate_out(self.rows(), 2026)
        aaa = {m["id"]: m for m in out["AAA"]}
        self.assertEqual(aaa["b"]["miss"], ["2026-11-04", "2026-11-10"])   # the last game counts: still out
        self.assertEqual(aaa["a"]["miss"], [])
        self.assertNotIn("c", aaa)                                       # not a regular
        self.assertNotIn("d", aaa)                                       # no longer on the team
        self.assertEqual(aaa["e"]["miss"], [])                           # games before he joined aren't misses
        self.assertNotIn("BBB", out)                                     # 4 games there: under 5

    def test_last_season_ignored_and_skip_pos(self):
        r = self.rows() + [row("g", "AAA", "ZZZ", f"2026-11-{d:02d}", pos="G1") for d in range(1, 11)]
        r += [row("old", "AAA", "ZZZ", f"2025-11-{d:02d}", season=2025) for d in range(1, 11)]
        out = splits.teammate_out(r, 2026, skip_pos=("G1",))
        ids = {m["id"] for m in out["AAA"]}
        self.assertNotIn("old", ids)
        self.assertNotIn("g", ids)

    def test_bad_input_is_empty_not_an_error(self):
        self.assertEqual(splits.teammate_out(None, 2026), {})


class DefenseByPos(unittest.TestCase):
    def test_rank_and_blend(self):
        r = []
        for d in range(1, 5):
            date = f"2026-11-{d:02d}"
            r.append(row("g1", "X", "SOFT", date, pos="PG", pts=30))
            r.append(row("c1", "X", "SOFT", date, pos="C", pts=5))
            r.append(row("g2", "Y", "HARD", date, pos="SG", pts=10))
            r.append(row("c2", "Y", "HARD", date, pos="C", pts=25))
        out = splits.defense_by_pos(r, 2026, ["pts"], splits.nba_group)
        self.assertEqual(out["SOFT"]["G"]["pts"], {"a": 30.0, "r": 1, "n": 2})
        self.assertEqual(out["HARD"]["G"]["pts"]["r"], 2)
        self.assertEqual(out["HARD"]["C"]["pts"]["r"], 1)
        # last season's 20/game against guards pulls SOFT toward it by PRIOR games
        r += [row("g0", "X", "SOFT", f"2025-11-{d:02d}", pos="G", pts=20, season=2025) for d in range(1, 5)]
        a = splits.defense_by_pos(r, 2026, ["pts"], splits.nba_group)["SOFT"]["G"]["pts"]["a"]
        self.assertAlmostEqual(a, round((120 + splits.PRIOR * 20) / (4 + splits.PRIOR), 1))

    def test_groups(self):
        self.assertEqual([splits.nba_group(p) for p in ("PG", "SF", "C", None)], ["G", "F", "C", None])
        self.assertEqual([splits.nhl_group(p) for p in ("LW", "D", "G")], ["F", "D", None])


if __name__ == "__main__":
    unittest.main()
