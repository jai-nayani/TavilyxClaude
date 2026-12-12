"""Offline tests for live event search: only events the pages support are listed. No paid calls."""

import unittest
from datetime import date
from unittest import mock

import app as server
import discover

TODAY = date(2026, 12, 12)
SOURCES = [{"id": "S1", "url": "https://www.eventeny.com/events/vendor/?id=777", "title": "Food Truck Application - Cary Spring Fest",
            "text": "Cary Spring Fest\nCary, NC\nApril 18, 2027\nApply: https://www.eventeny.com/events/vendor/?id=777"}]
KNOWN = [{"id": "durham", "name": "Durham Foodie Fare", "city": "Durham", "start_date": "2026-12-18", "end_date": "2026-12-18",
          "event_url": "https://www.eventeny.com/events/2026-durham-foodie-fare-25993/",
          "application_url": "https://www.eventeny.com/events/vendor/?id=40701"}]


def row(**over):
    base = {"name": "Cary Spring Fest", "city": "Cary", "start_date": "2027-04-18", "end_date": "2027-04-18",
            "event_url": "https://www.eventeny.com/events/vendor/?id=777",
            "application_url": "https://www.eventeny.com/events/vendor/?id=777", "source_id": "S1", "date_quote": "April 18, 2027"}
    base.update(over)
    return base


def run(*rows, known=()):
    return discover.verify(discover.Listing(events=list(rows)), SOURCES, TODAY, known)


class Verify(unittest.TestCase):
    def test_keeps_a_supported_event(self):
        out = run(row())
        self.assertEqual([(e["id"], e["city"], e["start_date"]) for e in out], [("found-cary-spring-fest-2027-04-18", "Cary", "2027-04-18")])

    def test_drops_unsupported_rows(self):
        self.assertEqual(run(row(application_url="https://made-up.example/apply")), [])  # link not on the page
        self.assertEqual(run(row(name="Invented Fest")), [])                             # name not on the page
        self.assertEqual(run(row(date_quote="May 2, 2027")), [])                          # date text not on the page
        self.assertEqual(run(row(start_date="2026-11-01", end_date="2026-11-01")), [])    # already past
        self.assertEqual(run(row(start_date="2028-06-01", end_date="2028-06-01")), [])    # beyond the window
        self.assertEqual(run(row(source_id="S9")), [])                                    # unknown source

    def test_skips_events_already_listed_and_duplicates(self):
        known_dup = row(name="Durham Foodie Fare", city="Durham", start_date="2026-12-18", end_date="2026-12-18")
        self.assertEqual(run(row(), known=[dict(KNOWN[0], application_url=SOURCES[0]["url"])]), [])
        self.assertEqual(len(run(row(), row())), 1)
        self.assertEqual(run(known_dup, known=KNOWN), [])

    def test_event_url_falls_back_to_application(self):
        out = run(row(event_url="https://not-on-page.example/event"))
        self.assertEqual(out[0]["event_url"], out[0]["application_url"])


class Route(unittest.TestCase):
    def setUp(self):
        self.c = server.app.test_client()

    def test_validation_and_failure(self):
        self.assertEqual(self.c.post("/api/discover", data="x", content_type="application/json").status_code, 400)
        self.assertEqual(self.c.post("/api/discover", json={"refresh": "yes"}).status_code, 400)
        self.assertEqual(self.c.post("/api/discover", json={"location": "x" * 81}).status_code, 400)
        with mock.patch.object(server.discover, "find", side_effect=RuntimeError("down")):
            r = self.c.post("/api/discover", json={"location": "Cary, NC"})
        self.assertEqual((r.status_code, r.get_json()["error"]), (503, "discover_unavailable"))

    def test_default_location_and_found_event_lookup(self):
        found = {"location": discover.DEFAULT_LOCATION, "mode": "live", "events": [], "found_at": "2026-12-12T20:00:00Z"}
        with mock.patch.object(server.discover, "find", return_value=found) as f:
            r = self.c.post("/api/discover", json={})
        self.assertEqual((r.status_code, f.call_args.args[0]), (200, discover.DEFAULT_LOCATION))
        with mock.patch.dict(discover.FOUND, {"found-x-2027-01-01": dict(KNOWN[0], id="found-x-2027-01-01")}):
            self.assertEqual(server.find_event("found-x-2027-01-01")["id"], "found-x-2027-01-01")
        self.assertIsNone(server.find_event(["not", "a", "string"]))


if __name__ == "__main__":
    unittest.main()
