"""The membership's free side (Dec 2026): today_free.json (build_today.free_doc) and the free allow-list.

The gate itself (functions/_middleware.js, paywall/gate.mjs) is tested by `node --test paywall/*.test.mjs`."""
import re
import unittest

import build_today


class FreeDoc(unittest.TestCase):
    DOC = {"gen": "2026-12-16T16:00:00Z", "record": {"nba": {"T": [1, 2]}}, "calib": [{"lo": 0.5}],
           "picks": [{"player": f"P{i}"} for i in range(7)], "streaks": [1, 2, 3], "moves": [1], "live": [1, 2],
           "fast": [1], "fastAll": [1, 2], "flags": [1], "tracked": {"graded": 10}, "last": {"nba": {}}}

    def test_first_picks_only_and_counts_of_the_rest(self):
        f = build_today.free_doc(self.DOC)
        self.assertEqual([p["player"] for p in f["picks"]], ["P0", "P1"])
        self.assertEqual(f["locked"], {"picks": 5, "streaks": 3, "moves": 1, "live": 2})
        for k in ("streaks", "moves", "live", "fast", "flags"):
            self.assertEqual(f[k], [], k)
        self.assertNotIn("fastAll", f)

    def test_record_and_trust_numbers_stay_whole(self):
        f = build_today.free_doc(self.DOC)
        for k in ("gen", "record", "calib", "tracked", "last"):
            self.assertEqual(f[k], self.DOC[k])

    def test_fewer_picks_than_free(self):
        f = build_today.free_doc({"picks": [{"player": "A"}]})
        self.assertEqual(f["locked"]["picks"], 0)


class AllowList(unittest.TestCase):
    """Every data file the free pages load must be free in paywall/gate.mjs, or answered by the gate (today.json ->
    today_free.json) or handled on the page when refused (search.json, arbs.json)."""
    GATE = open("paywall/gate.mjs", encoding="utf-8").read()
    HANDLED = {"today.json", "search.json", "arbs.json"}

    def test_free_pages_need_no_paid_data(self):
        free = set(re.findall(r"'/([a-z_]+\.json)'", self.GATE))
        for page in ("index.html", "join.html", "record_template.html"):
            html = open(page, encoding="utf-8").read()
            for f in set(re.findall(r"""(?:fetch|get)\(\s*['"]([a-z_]+\.json)['"]""", html)):
                self.assertTrue(f in free or f in self.HANDLED, f"{page} loads {f}, which is members only")

    def test_today_free_is_written_and_committed(self):
        self.assertIn("today_free.json", open("update_pass.sh", encoding="utf-8").read())
        self.assertIn("'/today_free.json'", self.GATE)


if __name__ == "__main__":
    unittest.main()


class WorkerSetup(unittest.TestCase):
    """The Cloudflare Worker that serves the site (worker/index.mjs, wrangler.toml, paywall/deploy.sh)."""
    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_every_api_handler_is_routed(self):
        import os
        src = self.read("worker/index.mjs")
        for f in os.listdir("functions/api"):
            if f.endswith(".js"):
                self.assertIn(f"'../functions/api/{f}'", src, f"worker/index.mjs doesn't import {f}")

    def test_wrangler_points_at_the_worker_and_gates_every_file(self):
        toml = self.read("wrangler.toml")
        self.assertRegex(toml, r'(?m)^main = "worker/index\.mjs"')
        self.assertRegex(toml, r"(?m)^run_worker_first = true")
        self.assertRegex(toml, r'(?m)^PAYWALL = "(on|off)"')

    def test_code_is_not_served_but_free_files_are(self):
        import fnmatch
        rules = [l.strip() for l in self.read(".assetsignore").splitlines() if l.strip() and not l.startswith("#")]
        hidden = lambda p: any(fnmatch.fnmatch(p, r) or p.split("/")[0] == r for r in rules)
        for p in ("wrangler.toml", "worker/index.mjs", "functions/_middleware.js", "paywall/gate.mjs", "build.py", "update_pass.sh"):
            self.assertTrue(hidden(p), p)
        for p in ("index.html", "app.js", "app.css", "record.json", "today_free.json", "join.html", "nba_picks_part1.json", "sw.js"):
            self.assertFalse(hidden(p), p)

    def test_deploy_never_fails_the_pass(self):
        sh = self.read("paywall/deploy.sh")
        self.assertTrue(sh.rstrip().endswith("exit 0"))
        self.assertIn("git archive HEAD", sh)            # the committed site, in a copy: cf_build.sh deletes files
        self.assertIn("paywall/deploy.sh || true", self.read("update_pass.sh"))
