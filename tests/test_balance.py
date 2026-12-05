"""
Acceptance tests for the Balance tab (BALANCE-BRIEF-v4.md §8, tests 2–7 and 11).

    python3 -m unittest tests/test_balance.py -v

Uses the committed docs/data.json for the Taiwan and Fiscal tiles and a temporary directory for Balance state.
Keyless public feeds (Epoch, World Bank, IMF, TIC, Federal Register, Polymarket, Dataverse) are fetched live.
No Claude calls are made: ANTHROPIC_API_KEY is removed for the duration.
"""

import copy
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import balance as B          # noqa: E402
import tripwires as E        # noqa: E402

TODAY = "2026-12-05"
BOARDS = {b["key"]: b["tiles"] for b in json.load(open(os.path.join(HERE, "docs", "data.json")))["boards"] if b["key"] in ("taiwan", "fiscal")}
REAL_GET = E.http_get


class BalanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = {k: os.environ.pop(k) for k in ("ANTHROPIC_API_KEY", "COMTRADE_API_KEY", "FRED_API_KEY", "EIA_API_KEY") if k in os.environ}

    @classmethod
    def tearDownClass(cls):
        os.environ.update(cls.env)

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        B.STATE_FILE = os.path.join(self.dir, "balance.json")
        B.HISTORY_FILE = os.path.join(self.dir, "balance_history.json")
        E.TODAY = TODAY
        E.http_get = REAL_GET
        E._fred_cache.clear()

    def run_once(self, boards=None):
        return B.run(E, boards or BOARDS)

    def state(self):
        return json.load(open(B.STATE_FILE))

    def edit_state(self, fn):
        s = self.state()
        fn(s)
        json.dump(s, open(B.STATE_FILE, "w"))

    # 2 ---------------------------------------------------------------------------------------------
    def test_2_structure(self):
        board, _, _ = self.run_once()
        s, cfg = self.state(), B.load_json(B.CONFIG_FILE, None)
        rows = {r["id"]: r for r in s["rows"]}
        self.assertEqual(set(rows), {i["id"] for i in cfg["indicators"]})
        for r in rows.values():
            for k in ("value", "score", "weight", "asof", "source_url", "stale"):
                self.assertIn(k, r, (r["id"], k))
        self.assertEqual(len(s["actor_list"]), 10)
        for a in s["actor_list"]:
            self.assertIn("security", a); self.assertIn("trade", a)
        for k in B.READINGS:
            self.assertIn(k, s["readings"]); self.assertEqual(len(s["bands"][k]), 2)
        self.assertEqual(len(s["blow_list"]), 14)
        self.assertEqual(board["key"], "balance")

    # 3 ---------------------------------------------------------------------------------------------
    def test_3_seed_ranges_and_h4_mirror(self):
        self.run_once()
        hist = json.load(open(B.HISTORY_FILE))
        seed = next(h for h in hist if h["date"] == TODAY and h.get("seed"))
        full = seed
        print(f"\n  seed readings (full weight): overall {full['overall']:+.2f}, peace {full['sc_peace']:+.2f}, war {full['sc_war']:+.2f}; bands {seed['bands']}")
        rng = B.load_json(B.CONFIG_FILE, None)["seed_check"]
        self.assertTrue(rng["overall"][0] <= full["overall"] <= rng["overall"][1], full)
        self.assertTrue(rng["sc_war"][0] <= full["sc_war"] <= rng["sc_war"][1], full)
        self.assertTrue(rng["board_H"][0] <= seed["boards"]["H"] <= rng["board_H"][1], seed["boards"]["H"])
        # peace is checked separately (see test_3b) so a miss there is reported, not hidden
        self.assertTrue(any(g.get("ghost") and g["date"] == "2016-01-01" for g in hist))
        # h4 = the Fiscal tab's step
        gate = E.fiscal_gate(BOARDS["fiscal"])
        h4 = next(r for r in self.state()["rows"] if r["id"] == "h4")
        step_word = {"none": 0, "one": 1, "two": 2, "three": 3, "four": 4}
        word = next(w for w in step_word if (" " + w + " ") in (gate["title"] + " ") or gate["title"].endswith(w))
        self.assertEqual(int(h4["value"]), step_word[word], (gate["title"], h4))
        clean = copy.deepcopy(BOARDS["fiscal"])
        for t in clean:    # baseline: no step taken, whatever the live board says today
            if t["id"] in ("s1", "s2", "s3", "s4"):
                t["status"] = "GREEN"
        self.run_once({"taiwan": BOARDS["taiwan"], "fiscal": clean})
        k_before = self.state()["boards"]["K"]
        fiscal = copy.deepcopy(BOARDS["fiscal"])
        for t in fiscal:   # exactly steps one and two red, whatever the live board says today
            if t["id"] in ("s1", "s2"):
                t["status"] = "RED"
            elif t["id"] in ("s3", "s4"):
                t["status"] = "GREEN"
        self.run_once({"taiwan": BOARDS["taiwan"], "fiscal": fiscal})
        h4b = next(r for r in self.state()["rows"] if r["id"] == "h4")
        self.assertEqual(int(h4b["value"]), 2)
        self.assertIn("two", E.fiscal_gate(fiscal)["title"])
        self.assertLess(self.state()["boards"]["K"], k_before)

    def test_3b_peace_seed_range(self):
        self.run_once()
        seed = next(h for h in json.load(open(B.HISTORY_FILE)) if h["date"] == TODAY and h.get("seed"))
        cfg = B.load_json(B.CONFIG_FILE, None)
        st, by = B.seed_state(cfg), {i["id"]: i for i in cfg["indicators"]}
        st["indicators"]["t1"]["score"] = B.score_from_value(by["t1"], B.mirror_t1(BOARDS)[0])
        st["indicators"]["h4"]["score"] = B.score_from_value(by["h4"], B.fiscal_step(BOARDS)[0])
        contrib = B.compute(cfg, st, TODAY)[2]["sc_peace"]
        top = sorted(contrib.items(), key=lambda x: -abs(x[1]))[:8]
        print("\n  peace seed (full weight) %+.2f; largest contributions: %s" % (seed["sc_peace"], ", ".join(f"{k} {v:+.2f}" for k, v in top)))
        lo, hi = cfg["seed_check"]["sc_peace"]
        self.assertTrue(lo <= seed["sc_peace"] <= hi, f"peace seed outside {lo}…{hi} — see contributions above")

    # 4 ---------------------------------------------------------------------------------------------
    def test_4_network_down(self):
        os.environ["FRED_API_KEY"] = "a" * 32
        os.environ["COMTRADE_API_KEY"] = "dummy"
        blocked = ("epoch.ai", "fred.stlouisfed.org", "api.stlouisfed.org", "comtradeapi.un.org")

        def get(url, headers=None, timeout=40):
            if any(h in urllib.parse.urlparse(url).netloc for h in blocked):
                raise OSError(f"network blocked for test: {urllib.parse.urlparse(url).netloc}")
            return REAL_GET(url, headers, timeout)
        E.http_get = get
        try:
            board, _, _ = self.run_once()
        finally:
            os.environ.pop("FRED_API_KEY"); os.environ.pop("COMTRADE_API_KEY")
        rows = {r["id"]: r for r in self.state()["rows"]}
        for i in ("c1", "c2", "e4", "m6", "f5", "h1"):
            self.assertTrue(rows[i]["stale"], i)
            self.assertIn("network blocked", rows[i]["note"], i)
        for a in self.state()["actor_list"]:
            self.assertIn("Comtrade fetch failed", a["trade_note"])
        for k in B.READINGS:
            self.assertTrue(B.is_num(self.state()["readings"][k]))

    # 5 ---------------------------------------------------------------------------------------------
    def test_5_decay(self):
        self.run_once()
        old = (dt.date.fromisoformat(TODAY) - dt.timedelta(days=200)).isoformat()

        def k2(asof):
            return lambda s: s["indicators"]["k2"].update({"asof": asof, "checked": TODAY, "basis": "sourced", "score": 8,
                                                          "source_url": "https://example.org/k2"})
        self.edit_state(k2(TODAY))
        self.run_once()
        fresh = self.state()["bands"]["overall"]
        self.edit_state(k2(old))
        self.run_once()
        r = next(x for x in self.state()["rows"] if x["id"] == "k2")
        self.assertEqual(r["decay"], 0.25)
        self.assertTrue(r["stale"])
        b = self.state()["bands"]["overall"]
        print(f"\n  band with k2 fresh {fresh}, with k2 200 days old {b}")
        self.assertGreater(b[1] - b[0], fresh[1] - fresh[0])

    # 6 ---------------------------------------------------------------------------------------------
    def test_6_blow_red(self):
        self.run_once()
        self.edit_state(lambda s: s["blows"]["b1"].update({"status": "RED", "reading": "Test: forced red.", "checked": TODAY,
                                                           "basis": "sourced", "source_url": "https://example.org/b1"}))
        board, items, alerts = self.run_once()
        self.assertTrue(any("Taiwan signs -> RED" in a for a in alerts), alerts)
        self.assertTrue(any(i["kind"] == "status" and "Taiwan signs" in i["name"] for i in items), items)
        self.assertTrue(any(n.startswith("Decisive blow: Taiwan signs.") for n in board["balance"]["blow_notes"]))

    # 7 ---------------------------------------------------------------------------------------------
    def test_7_changelog_text(self):
        self.run_once()
        cfg = B.load_json(B.CONFIG_FILE, None)
        c1 = next(i for i in cfg["indicators"] if i["id"] == "c1")
        v0 = self.state()["indicators"]["c1"]["value"]
        self.edit_state(lambda s: s["indicators"]["c1"].update({"value": v0 - 25, "score": round(B.score_from_value(c1, v0 - 25), 2)}))
        _, items, _ = self.run_once()   # Overall falls
        self.edit_state(lambda s: s["indicators"]["c1"].update({"value": v0, "score": round(B.score_from_value(c1, v0), 2)}))
        _, items, _ = self.run_once()   # and rises back by the same amount
        texts = [i.get("text", "") for i in items]
        print("\n  " + "\n  ".join(t for t in texts if t.startswith("Balance:")))
        self.assertTrue(any(t.startswith("Balance: Overall +") and t.endswith("(c1 frontier gap)") for t in texts), texts)

        def india(s):
            s["actors"]["india"]["security_adj"] = s["actors"]["india"].get("security_adj", 0) + 3
            s["actors"]["india"]["evidence"] = "Test: forced +3 on security."
        self.edit_state(india)
        _, items, _ = self.run_once()
        texts = [i.get("text", "") for i in items]
        self.assertTrue(any(t.startswith("Balance: India security +3 (") for t in texts), texts)

    # 11 --------------------------------------------------------------------------------------------
    def test_11_source_or_unverified(self):
        board, _, _ = self.run_once()
        page = board["balance"]
        for r in page["indicators"]:
            if r["kind"] == "mirror":
                continue
            self.assertTrue((r["source_url"] and r["asof"]) or r["unverified"], r["id"])
        for a in page["actors"]:
            self.assertTrue((a["source_url"] and a["asof"]) or a["unverified"], a["id"])
        for b in page["blows"]:
            self.assertTrue(b["source"] == "Fiscal board" or (b["url"] and b["asof"]) or b["unverified"], b["id"])
        m, cfg = page["methodology"], B.load_json(B.CONFIG_FILE, None)
        self.assertEqual({w["id"] for w in m["weights"]}, {i["id"] for i in cfg["indicators"]})
        for w in m["weights"]:
            i = next(x for x in cfg["indicators"] if x["id"] == w["id"])
            self.assertEqual((w["w_all"], w["w_sc"], w["u"], w["anchors"]), (i["w_all"], i["w_sc"], i["u"], i.get("anchors_text", "")))
        self.assertEqual(len(m["actors"]), 10)
        self.assertEqual(len(m["blows"]), 14)
        self.assertEqual(m["unverified"]["estimate_weight"], cfg["unverified"]["estimate_weight"])
        self.assertEqual(m["decay"], cfg["decay"])
        self.assertEqual([g["value"] for g in m["ghosts"]], [3.0, 1.0])
        self.assertIn("m6", m["params"])


if __name__ == "__main__":
    unittest.main()
