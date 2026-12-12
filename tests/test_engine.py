import json
import pathlib
import unittest

from engine import InvalidInput, QuoteUnavailable, dollars_to_cents, quote, simulate

FOODEES = {"status": "change_menu", "addon_rule": "excluded", "fee_cents": 65000, "addon": "Lemonade"}
FIXTURES = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "TruckMath-UI-Examples.json"


def inputs(n=100, m=500, ac=100, acents=200):
    return {"main_count": n, "main_cents": m, "addon_count": ac, "addon_cents": acents}


class CoreCase(unittest.TestCase):
    def test_foodees_lemonade_removed(self):
        self.assertEqual(quote(FOODEES, inputs()), {
            "planned_cents": 5000, "adjusted_cents": -15000,
            "removed_cents": 20000, "needed_main": 130, "extra_main": 30})

    def test_margin_change_to_six_dollars(self):
        r = quote(FOODEES, inputs(m=600))
        self.assertEqual((r["adjusted_cents"], r["needed_main"]), (-5000, 109))

    def test_ten_by_thirty(self):
        r = quote(dict(FOODEES, fee_cents=70000), inputs())
        self.assertEqual(r["needed_main"], 140)

    def test_plan_scenario_table(self):
        for n, m, bal in [(80, 500, -25000), (100, 500, -15000), (130, 500, 0),
                          (150, 500, 10000), (100, 600, -5000)]:
            self.assertEqual(quote(FOODEES, inputs(n=n, m=m))["adjusted_cents"], bal)


class AddonRules(unittest.TestCase):
    def test_allowed_addon_counts(self):
        check = {"status": "conditional", "addon_rule": "allowed", "fee_cents": 12500, "addon": "Churros"}
        self.assertEqual(quote(check, inputs(n=0, ac=10))["needed_main"], 21)
        self.assertEqual(quote(check, inputs(n=0, ac=70))["needed_main"], 0)

    def test_unknown_addon_excluded(self):
        check = {"status": "conditional", "addon_rule": "unknown", "fee_cents": 12500, "addon": "Lemonade"}
        self.assertEqual(quote(check, inputs())["removed_cents"], 20000)

    def test_blank_addon_requires_zeros(self):
        check = {"status": "conditional", "addon_rule": "none", "fee_cents": 65000, "addon": None}
        self.assertEqual(quote(check, inputs(ac=0, acents=0))["needed_main"], 130)
        with self.assertRaises(InvalidInput):
            quote(check, inputs())

    def test_documented_zero_fee(self):
        check = {"status": "conditional", "addon_rule": "none", "fee_cents": 0, "addon": None}
        self.assertEqual(quote(check, inputs(ac=0, acents=0))["needed_main"], 0)


class Refusals(unittest.TestCase):
    def test_blocked_verify_and_missing_fee(self):
        for check in [dict(FOODEES, status="blocked"), dict(FOODEES, status="verify"),
                      dict(FOODEES, fee_cents=None)]:
            with self.assertRaises(QuoteUnavailable):
                quote(check, inputs())

    def test_boundaries(self):
        for bad in [inputs(m=0), inputs(n=-1), inputs(n=1.5), inputs(n=True),
                    inputs(acents=0), inputs(n="100")]:
            with self.assertRaises(InvalidInput):
                quote(FOODEES, bad)


class Simulation(unittest.TestCase):
    NO_ADDON = {"status": "conditional", "addon_rule": "none", "fee_cents": 65000, "addon": None}

    def test_plan_example(self):
        sim = simulate(self.NO_ADDON, inputs(ac=0, acents=0), {"low": 80, "likely": 130, "high": 200})["simulation"]
        self.assertEqual((sim["covered"], sim["runs"]), (616, 1000))
        self.assertEqual((sim["p10_cents"], sim["p50_cents"], sim["p90_cents"]), (-12500, 3500, 21000))

    def test_all_equal_covers_exactly(self):
        sim = simulate(self.NO_ADDON, inputs(ac=0, acents=0), {"low": 130, "likely": 130, "high": 130})["simulation"]
        self.assertEqual((sim["covered"], sim["p10_cents"], sim["p90_cents"]), (1000, 0, 0))

    def test_excluded_addon_not_counted(self):
        sim = simulate(FOODEES, inputs(), {"low": 130, "likely": 130, "high": 130})["simulation"]
        self.assertEqual(sim["p50_cents"], 0)

    def test_keeps_quote_fields(self):
        r = simulate(FOODEES, inputs(), {"low": 80, "likely": 100, "high": 150})
        self.assertEqual((r["needed_main"], r["adjusted_cents"]), (130, -15000))

    def test_rejects_bad_scenarios(self):
        for bad in [{"low": 150, "likely": 100, "high": 200}, {"low": 1, "likely": 2}, {"low": -1, "likely": 1, "high": 2},
                    {"low": 1.5, "likely": 2, "high": 3}, {"low": 1, "likely": 2, "high": 10**6}, [1, 2, 3]]:
            with self.assertRaises(InvalidInput):
                simulate(FOODEES, inputs(), bad)

    def test_refused_for_blocked(self):
        with self.assertRaises(QuoteUnavailable):
            simulate(dict(FOODEES, status="blocked"), inputs(), {"low": 1, "likely": 2, "high": 3})


class Dollars(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(dollars_to_cents("$5"), 500)
        self.assertEqual(dollars_to_cents("6.5"), 650)
        self.assertEqual(dollars_to_cents("1,250.05"), 125005)
        for bad in ["", "-1", "1.234", "abc"]:
            with self.assertRaises(InvalidInput):
                dollars_to_cents(bad)


class FrontendFixtures(unittest.TestCase):
    """Every quote handed to the frontend must match the engine."""

    def test_fixture_quotes_match_engine(self):
        cases = json.loads(FIXTURES.read_text())["cases"]
        checked = 0
        for case in cases.values():
            check = dict(case["check"]["response"], addon=case["check"]["request"]["addon"])
            for q in case["quotes"]:
                self.assertEqual(quote(check, q["request"]), q["response"])
                checked += 1
        self.assertGreaterEqual(checked, 8)


if __name__ == "__main__":
    unittest.main()
