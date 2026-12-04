"""The NBA/NHL/MLB builders price every Polymarket US prop from the event listing's best quotes and read a full order
book (for the dollars offered, the $25 rule) only for props with a pending pick (Dec 4, 2026)."""
import datetime
import json
import unittest
from unittest import mock

import build_nhl as N
import depth


def market(slug, title, line, ask, bid):
    return {"slug": slug, "title": title, "line": line, "sportsMarketType": "hockey_player_points", "closed": False,
            "bestAskQuote": {"value": f"{ask:.4f}"}, "bestBidQuote": {"value": f"{bid:.4f}"} if bid is not None else None}


class EventPrices(unittest.TestCase):
    def setUp(self):
        day = N.TODAY.isoformat()
        self.slug = f"nhl-bos-tor-{day}"
        self.mkts = [market("m-a1", "Alpha Skater 1+ points", 1, 0.62, 0.58),
                     market("m-a2", "Alpha Skater 2+ points", 2, 0.30, 0.26),
                     market("m-b1", "Beta Skater 1+ points", 1, 0.55, 0.50)]
        self.players = {N.pkey("Alpha Skater"): {"id": "1", "n": "Alpha Skater", "g": [{}] * 10},
                        N.pkey("Beta Skater"): {"id": "2", "n": "Beta Skater", "g": [{}] * 10}}
        self.books = []

    def fake_get(self, url, timeout=30):
        if "/v1/events?" in url:
            return json.dumps({"events": [{"slug": self.slug, "markets": []}]})
        if "/v1/events/slug/" in url:
            return json.dumps({"event": {"markets": self.mkts}})
        if "/book" in url:
            self.books.append(url)
            return json.dumps({"marketData": {"offers": [{"px": "0.62", "qty": "500"}], "bids": [{"px": "0.58", "qty": "400"}]}})
        raise AssertionError(url)

    def run_fetch(self, need):
        with mock.patch.object(N, "http_get", side_effect=self.fake_get), mock.patch.object(N.time, "sleep"):
            return N.fetch_markets_us(self.players, need=need)

    def test_only_pending_picks_get_a_book(self):
        games = self.run_fetch({("1", N.mkt_stat_key("points"), 0.5)})
        self.assertEqual([u.split("/markets/")[1].split("/")[0] for u in self.books], ["m-a1"])
        pm = {m["pm"]["us"]: m["pm"] for m in games[0]["markets"]}
        self.assertEqual(set(pm), {"m-a1", "m-a2", "m-b1"})
        self.assertGreater(pm["m-a1"]["od"], 0)                  # the book's dollars offered
        self.assertIsNone(pm["m-b1"]["od"])                      # priced from the listing, depth unknown
        self.assertAlmostEqual(pm["m-b1"]["over"], 0.55)
        self.assertAlmostEqual(pm["m-b1"]["under"], 0.50)        # 1 - the best bid

    def test_without_need_every_book_is_read_as_before(self):
        self.run_fetch(None)
        self.assertEqual(len(self.books), 3)

    def test_a_listing_without_quotes_falls_back_to_the_book(self):
        self.mkts[2]["bestAskQuote"] = None
        self.mkts[2]["bestBidQuote"] = None
        self.run_fetch(set())
        self.assertEqual([u.split("/markets/")[1].split("/")[0] for u in self.books], ["m-b1"])

    def test_quote_helper_and_pending_keys(self):
        self.assertEqual(depth.pmus_quote({"bestAskQuote": {"value": "0.99"}, "bestBidQuote": {"value": "0.96"}}),
                         {"ask": 0.99, "bid": 0.96, "over": None, "under": None})
        self.assertEqual(depth.pmus_quote({})["ask"], None)
        future = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        picks = [{"pid": 1, "stat": "pts", "line": 0.5, "res": None, "start": future},
                 {"pid": 2, "stat": "pts", "line": 1.5, "res": "hit"},
                 {"pid": 3, "stat": "g", "line": 0.5, "res": None, "lk": "2026-12-01T00:00:00Z"}]
        self.assertEqual(N.pending_keys(picks), {("1", "pts", 0.5)})


if __name__ == "__main__":
    unittest.main()
