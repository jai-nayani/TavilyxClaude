"""Offline tests: evidence verification, downgrades and the Flask routes. No paid calls."""

import unittest
from unittest import mock

import app as server
import rules

SOURCE_A = """| Booth | Price |
| Up to 10x20 Food Trailer/Truck | $650.00 |
| Up to 10x30 Food Trailer/Truck | $700.00 |
FOOD VENDORS MAY NOT SELL COFFEE OR LEMONADE.
A $100 cash deposit for food trucks is due at check-in.
All menu items must be submitted and approved."""


def analysis(**over):
    base = {
        "status": "change_menu", "addon_rule": "excluded", "fee_cents": 65000, "deposit_cents": 10000,
        "reason": "Food vendors cannot sell lemonade here.", "conditions": ["Menu approval"],
        "evidence": [
            {"field": "fee_cents", "source_id": "A", "quote": "Up to 10x20 Food Trailer/Truck | $650.00"},
            {"field": "addon_rule", "source_id": "A", "quote": "food vendors may not sell coffee or lemonade."},
            {"field": "deposit_cents", "source_id": "A", "quote": "$100 cash deposit for food trucks"},
        ],
    }
    base.update(over)
    return rules.Analysis(**base)


class Verify(unittest.TestCase):
    def test_supported_change_menu_kept(self):
        a = rules.verify(analysis(), {"A": SOURCE_A, "B": ""}, "Lemonade")
        self.assertEqual((a["status"], a["addon_rule"], a["fee_cents"], a["deposit_cents"]),
                         ("change_menu", "excluded", 65000, 10000))
        self.assertEqual(len(a["evidence"]), 3)

    def test_invented_fee_quote_downgrades_to_verify(self):
        ev = [{"field": "fee_cents", "source_id": "A", "quote": "Truck space $500.00"}]
        a = rules.verify(analysis(evidence=ev), {"A": SOURCE_A}, "Lemonade")
        self.assertEqual((a["status"], a["fee_cents"]), ("verify", None))

    def test_quote_from_wrong_source_id_rejected(self):
        ev = [{"field": "fee_cents", "source_id": "B", "quote": "Up to 10x20 Food Trailer/Truck | $650.00"}]
        a = rules.verify(analysis(evidence=ev), {"A": SOURCE_A, "B": "other page"}, "Lemonade")
        self.assertEqual(a["status"], "verify")

    def test_unbacked_block_becomes_verify(self):
        a = rules.verify(analysis(status="blocked", evidence=[]), {"A": SOURCE_A}, "Lemonade")
        self.assertEqual(a["status"], "verify")

    def test_unbacked_exclusion_becomes_conditional_unknown(self):
        ev = analysis().model_dump()["evidence"][:1]
        a = rules.verify(analysis(evidence=ev), {"A": SOURCE_A}, "Lemonade")
        self.assertEqual((a["status"], a["addon_rule"]), ("conditional", "unknown"))

    def test_no_addon_means_none(self):
        a = rules.verify(analysis(), {"A": SOURCE_A}, None)
        self.assertEqual((a["status"], a["addon_rule"]), ("conditional", "none"))

    def test_unbacked_deposit_dropped(self):
        ev = analysis().model_dump()["evidence"][:2]
        self.assertIsNone(rules.verify(analysis(evidence=ev), {"A": SOURCE_A}, "Lemonade")["deposit_cents"])

    def test_owner_numbers_never_in_prompt(self):
        prompt = rules.build_prompt(server.load_events()[1]["foodees"],
                                    {"cuisine": "Mexican food truck", "width_ft": 10, "length_ft": 20,
                                     "main": "Taco plate", "addon": "Lemonade"}, {"A": SOURCE_A})
        self.assertIn("$650.00", prompt)
        self.assertNotIn("$5", prompt.replace("$500", ""))


CHECK_BODY = {"event_id": "foodees", "cuisine": "Mexican food truck", "width_ft": 10, "length_ft": 20,
              "main": "Taco plate", "addon": "Lemonade", "refresh": False}
FETCHED = {"mode": "live", "fetched_at": "2026-12-12T18:12:00Z", "sources": {"A": SOURCE_A, "B": ""}, "via": ["search"]}


class Routes(unittest.TestCase):
    def setUp(self):
        self.c = server.app.test_client()

    def run_check(self, result=None, body=CHECK_BODY):
        with mock.patch.object(server.retrieval, "fetch", return_value=FETCHED), \
             mock.patch.object(server.rules, "analyze", return_value=result or analysis()):
            return self.c.post("/api/check", json=body)

    def test_events(self):
        r = self.c.get("/api/events").get_json()
        self.assertEqual([e["id"] for e in r["events"]], ["foodees", "north-hills", "durham"])

    def test_check_then_quote_end_to_end(self):
        r = self.run_check()
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual((d["event_id"], d["status"], d["fee_cents"]), ("foodees", "change_menu", 65000))
        q = self.c.post("/api/quote", json={"check_id": d["check_id"], "main_count": 100, "main_cents": 500,
                                            "addon_count": 100, "addon_cents": 200}).get_json()
        self.assertEqual((q["adjusted_cents"], q["needed_main"]), (-15000, 130))
        q6 = self.c.post("/api/quote", json={"check_id": d["check_id"], "main_count": 100, "main_cents": 600,
                                             "addon_count": 100, "addon_cents": 200}).get_json()
        self.assertEqual(q6["needed_main"], 109)

    def test_blocked_quote_is_409(self):
        ev = [{"field": "status", "source_id": "A", "quote": "FOOD VENDORS MAY NOT SELL COFFEE OR LEMONADE."}]
        d = self.run_check(analysis(status="blocked", evidence=ev)).get_json()
        self.assertEqual(d["status"], "blocked")
        r = self.c.post("/api/quote", json={"check_id": d["check_id"], "main_count": 1, "main_cents": 1,
                                            "addon_count": 0, "addon_cents": 1})
        self.assertEqual(r.status_code, 409)

    def test_errors(self):
        self.assertEqual(self.c.post("/api/check", json=dict(CHECK_BODY, event_id="nope")).status_code, 404)
        self.assertEqual(self.c.post("/api/check", json=dict(CHECK_BODY, length_ft=25)).status_code, 400)
        self.assertEqual(self.c.post("/api/check", json=dict(CHECK_BODY, main=" ")).status_code, 400)
        self.assertEqual(self.c.post("/api/quote", json={"check_id": "gone"}).status_code, 404)
        with mock.patch.object(server.retrieval, "fetch", side_effect=RuntimeError("down")):
            r = self.c.post("/api/check", json=CHECK_BODY)
        self.assertEqual((r.status_code, r.get_json()["error"]), (503, "source_unavailable"))

    def test_invalid_quote_input_is_400(self):
        d = self.run_check().get_json()
        r = self.c.post("/api/quote", json={"check_id": d["check_id"], "main_count": 100, "main_cents": 0,
                                            "addon_count": 100, "addon_cents": 200})
        self.assertEqual(r.status_code, 400)

    def test_quote_with_scenario(self):
        d = self.run_check().get_json()
        body = {"check_id": d["check_id"], "main_count": 100, "main_cents": 500, "addon_count": 100, "addon_cents": 200}
        r = self.c.post("/api/quote", json=dict(body, scenario={"low": 80, "likely": 100, "high": 150}))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["simulation"]["runs"], 1000)
        self.assertNotIn("simulation", self.c.post("/api/quote", json=body).get_json())
        bad = self.c.post("/api/quote", json=dict(body, scenario={"low": 9, "likely": 1, "high": 2}))
        self.assertEqual((bad.status_code, bad.get_json()["error"]), (400, "invalid_input"))

    def test_cors_header(self):
        self.assertEqual(self.c.get("/api/events").headers["Access-Control-Allow-Origin"], "*")


if __name__ == "__main__":
    unittest.main()
