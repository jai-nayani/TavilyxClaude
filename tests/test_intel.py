"""Offline tests for event intel: only what the pages state reaches the screen. No paid calls."""

import unittest
from unittest import mock

import app as server
import intel

EVENT = {"id": "durham", "name": "Durham Foodie Fare", "city": "Durham", "start_date": "2026-12-18",
         "end_date": "2026-12-18", "event_url": "https://www.eventeny.com/events/2026-durham-foodie-fare-25993/",
         "application_url": "https://www.eventeny.com/events/vendor/?id=40701"}
SOURCES = [{"id": "S1", "url": EVENT["event_url"], "title": "Durham Foodie Fare", "text": (
    "Questions? Email info@makrs.com or call (919) 555-0142.\n"
    "Held at Durham Central Park, 501 Foster St, Durham, NC 27701.\n"
    "Vendors arrive by 4:00 PM for load-in.\n"
    "December lineup: Taco Loco, Bulkogi Korean BBQ, Sweet Spot Ice Cream")}]


def analysis(**over):
    base = {
        "contacts": [
            {"name": None, "role": "Organizer", "email": "info@makrs.com", "phone": "919-555-0142",
             "source_id": "S1", "quote": "Email info@makrs.com"},
            {"name": "Invented Person", "role": "Bookings", "email": "boss@makrs.com", "phone": "919-555-9999",
             "source_id": "S1", "quote": "not on the page"},
        ],
        "venue": {"name": "Durham Central Park", "address": "501 Foster St, Durham, NC 27701", "source_id": "S1",
                  "quote": "Held at Durham Central Park",
                  "notes": [{"text": "Arrive by 4 PM.", "source_id": "S1", "quote": "Vendors arrive by 4:00 PM for load-in."},
                            {"text": "Invented note.", "source_id": "S1", "quote": "free parking for all"}]},
        "vendors": [
            {"name": "Taco Loco", "sells": "Tacos", "overlap": "direct", "same_edition": True, "source_id": "S1"},
            {"name": "Sweet Spot Ice Cream", "sells": "Ice cream", "overlap": "none", "same_edition": True, "source_id": "S1"},
            {"name": "Made Up Burgers", "sells": "Burgers", "overlap": "none", "same_edition": True, "source_id": "S1"},
            {"name": "Taco Loco", "sells": "Tacos", "overlap": "direct", "same_edition": True, "source_id": "S1"},
            {"name": "Bulkogi Korean BBQ", "sells": "Korean BBQ", "overlap": "partial", "same_edition": True, "source_id": "S9"},
        ],
    }
    base.update(over)
    return intel.Intel(**base)


class Verify(unittest.TestCase):
    def test_keeps_only_contacts_on_the_page(self):
        out = intel.verify(analysis(), SOURCES, EVENT)
        self.assertEqual([(c["email"], c["phone"]) for c in out["contacts"]], [("info@makrs.com", "919-555-0142")])

    def test_drops_invented_vendors_duplicates_and_unknown_sources(self):
        names = [v["name"] for v in intel.verify(analysis(), SOURCES, EVENT)["vendors"]]
        self.assertEqual(names, ["Taco Loco", "Sweet Spot Ice Cream"])  # direct overlap first

    def test_venue_and_notes_must_be_quoted(self):
        v = intel.verify(analysis(), SOURCES, EVENT)
        self.assertEqual(v["venue"]["address"], "501 Foster St, Durham, NC 27701")
        self.assertEqual([n["text"] for n in v["venue"]["notes"]], ["Arrive by 4 PM."])
        self.assertIn("501+Foster+St", v["directions_url"])
        self.assertTrue(v["map_embed_url"].startswith("https://www.google.com/maps?q="))

    def test_invented_address_falls_back_to_venue_name(self):
        venue = analysis().venue.model_dump()
        venue["address"] = "1 Fake Rd, Durham"
        v = intel.verify(analysis(venue=venue), SOURCES, EVENT)
        self.assertIsNone(v["venue"]["address"])
        self.assertIn("Durham+Central+Park", v["directions_url"])

    def test_no_venue_means_no_map(self):
        out = intel.verify(analysis(venue=None), SOURCES, EVENT)
        self.assertEqual((out["venue"], out["directions_url"], out["map_embed_url"]), (None, None, None))


class Routes(unittest.TestCase):
    def setUp(self):
        self.c = server.app.test_client()
        self.body = {"event_id": "durham", "cuisine": "Mexican food truck", "main": "Taco plate", "addon": "Lemonade"}

    def test_intel_validation(self):
        self.assertEqual(self.c.post("/api/intel", json=dict(self.body, event_id="nope")).status_code, 404)
        self.assertEqual(self.c.post("/api/intel", json=dict(self.body, main=" ")).status_code, 400)
        self.assertEqual(self.c.post("/api/intel", json=dict(self.body, refresh="yes")).status_code, 400)
        self.assertEqual(self.c.post("/api/intel", data="x", content_type="application/json").status_code, 400)

    def test_intel_failure_is_json_503(self):
        with mock.patch.object(server.intel, "build", side_effect=RuntimeError("down")):
            r = self.c.post("/api/intel", json=self.body)
        self.assertEqual((r.status_code, r.get_json()["error"]), (503, "intel_unavailable"))

    def test_intel_success_passes_through(self):
        with mock.patch.object(server.intel, "build", return_value={"event_id": "durham", "contacts": []}) as b:
            r = self.c.post("/api/intel", json=self.body)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b.call_args.args[1], {"cuisine": "Mexican food truck", "main": "Taco plate", "addon": "Lemonade"})

    def test_media_unknown_and_failure(self):
        self.assertEqual(self.c.get("/api/events/nope/media").status_code, 404)
        with mock.patch.object(server.intel, "event_page", side_effect=RuntimeError("down")):
            r = self.c.get("/api/events/durham/media")
        self.assertEqual((r.status_code, r.get_json()["image_url"]), (200, None))


class OfflineLinks(unittest.TestCase):
    def test_only_clearly_dead_pages_count(self):
        from urllib.error import HTTPError
        def fake(req, timeout):
            code = {"https://a.test/404": 404, "https://a.test/502": 502, "https://a.test/403": 403, "https://a.test/400": 400}.get(req.full_url)
            if req.full_url == "https://a.test/reset":
                raise ConnectionResetError()
            if code:
                raise HTTPError(req.full_url, code, "x", {}, None)
            return mock.MagicMock()
        result = {"contacts": [{"source_url": u} for u in ("https://a.test/404", "https://a.test/502", "https://a.test/ok")],
                  "vendors": [{"source_url": "https://a.test/403"}, {"source_url": "https://a.test/400"}],
                  "venue": {"source_url": "https://a.test/reset", "notes": []}}
        with mock.patch.object(intel, "urlopen", side_effect=fake):
            self.assertEqual(intel.offline_links(result), ["https://a.test/404", "https://a.test/502", "https://a.test/reset"])


if __name__ == "__main__":
    unittest.main()
