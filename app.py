"""TruckMath backend: JSON routes plus the page, if the frontend has built one."""

import json
import os
import pathlib
import uuid

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory

ROOT = pathlib.Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

import discover  # noqa: E402  (needs env loaded first)
import intel  # noqa: E402
import retrieval  # noqa: E402
import rules  # noqa: E402

app = Flask(__name__, static_folder=None)
CHECKS = {}  # check_id -> stored decision; in memory, cleared on restart
LENGTHS = {20, 30, 40, 50}


class EventListError(Exception):
    pass


@app.errorhandler(EventListError)
def events_unavailable(_exc):
    return error("events_unavailable", "Could not load the event list. Check data/events.json.", 503)


def load_events():
    try:
        data = json.loads((ROOT / "data" / "events.json").read_text())
        rows = data["events"]
        if not isinstance(rows, list) or data["origin"] not in ("manual", "list") or not data["compiled_at"]:
            raise ValueError("Invalid event index")
        keys = ("id", "name", "city", "start_date", "end_date", "application_url", "event_url")
        if any(not isinstance(e[k], str) or not e[k].strip() for e in rows for k in keys):
            raise ValueError("Invalid event entry")
        by_id = {e["id"]: e for e in rows}
        if len(by_id) != len(rows):
            raise ValueError("Duplicate event ID")
        return data, by_id
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise EventListError from exc


def find_event(event_id):
    """An event from the saved list, or one Tavily found during this run."""
    if not isinstance(event_id, str):
        return None
    _, by_id = load_events()
    return by_id.get(event_id) or discover.lookup(event_id)


def error(code, message, status):
    return jsonify({"error": code, "message": message}), status


@app.after_request
def cors(resp):
    # Development only: lets the frontend teammate call this server from another laptop.
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


@app.route("/api/<path:_>", methods=["OPTIONS"])
def preflight(_):
    return "", 204


@app.get("/")
def index():
    for folder in ("templates", "frontend", "static", "demo"):  # teammate's page wins; demo/ is the backup
        if (ROOT / folder / "index.html").exists():
            return send_from_directory(ROOT / folder, "index.html")
    return "TruckMath API is running. Frontend not added yet. Try /api/events.", 200


@app.get("/static/<path:name>")
def static_files(name):
    return send_from_directory(ROOT / "static", name)


@app.get("/fixtures/<path:name>")
def fixture_files(name):
    return send_from_directory(ROOT / "fixtures", name)


@app.get("/api/events")
def events():
    data, _ = load_events()
    return jsonify({"events": data["events"], "origin": data["origin"], "compiled_at": data["compiled_at"]})


@app.post("/api/discover")
def discover_events():
    """Live search for more upcoming events near a location. Returns only events not in the saved list."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return error("invalid_input", "Send a JSON object.", 400)
    if type(body.get("refresh", False)) is not bool:
        return error("invalid_input", "refresh must be true or false.", 400)
    try:
        location = _text(body, "location", required=False) or discover.DEFAULT_LOCATION
    except ValueError as exc:
        return error("invalid_input", str(exc), 400)
    data, _ = load_events()
    try:
        found = discover.find(location, known=data["events"], refresh=bool(body.get("refresh")))
    except Exception as exc:
        app.logger.warning("discover failed for %s: %s", location, type(exc).__name__)
        return error("discover_unavailable", "We couldn't search for more events. Please retry.", 503)
    return jsonify(found)


@app.get("/api/events/<event_id>/media")
def media(event_id):
    """The event's cover image, read from its listing with Tavily Extract."""
    event = find_event(event_id)
    if event is None:
        return error("unknown_event", "Pick one of the listed events.", 404)
    try:
        return jsonify({"event_id": event_id, "image_url": intel.event_page(event)["image_url"]})
    except Exception as exc:
        app.logger.warning("media failed for %s: %s", event_id, type(exc).__name__)
        return jsonify({"event_id": event_id, "image_url": None})


@app.post("/api/intel")
def event_intel():
    """Contacts, venue, directions and the vendors already listed for one event."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return error("invalid_input", "Send a JSON object.", 400)
    if type(body.get("refresh", False)) is not bool:
        return error("invalid_input", "refresh must be true or false.", 400)
    event = find_event(body.get("event_id"))
    if event is None:
        return error("unknown_event", "Pick one of the listed events.", 404)
    try:
        profile = {"cuisine": _text(body, "cuisine"), "main": _text(body, "main"),
                   "addon": _text(body, "addon", required=False)}
    except ValueError as exc:
        return error("invalid_input", str(exc), 400)
    try:
        return jsonify(intel.build(event, profile, refresh=bool(body.get("refresh"))))
    except Exception as exc:
        app.logger.warning("intel failed for %s: %s", event["id"], type(exc).__name__)
        return error("intel_unavailable",
                     "We couldn't look up this event's contacts and vendors. Please retry.", 503)


def _text(body, key, required=True, limit=80):
    value = body.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValueError(f"{key} is required.")
        return None
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError(f"{key} must be text of 1 to {limit} characters.")
    return value.strip()


@app.post("/api/check")
def check():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return error("invalid_input", "Send a JSON object.", 400)
    if not isinstance(body.get("event_id"), str) or not body["event_id"].strip():
        return error("invalid_input", "event_id must be a nonempty string.", 400)
    if type(body.get("refresh", False)) is not bool:
        return error("invalid_input", "refresh must be true or false.", 400)
    event = find_event(body.get("event_id"))
    if event is None:
        return error("unknown_event", "Pick one of the listed events.", 404)
    try:
        profile = {
            "cuisine": _text(body, "cuisine"),
            "main": _text(body, "main"),
            "addon": _text(body, "addon", required=False),
            "width_ft": body.get("width_ft"),
            "length_ft": body.get("length_ft"),
        }
        if type(profile["width_ft"]) is not int or profile["width_ft"] != 10:
            raise ValueError("width_ft must be 10.")
        if type(profile["length_ft"]) is not int or profile["length_ft"] not in LENGTHS:
            raise ValueError("length_ft must be 20, 30, 40 or 50.")
    except ValueError as exc:
        return error("invalid_input", str(exc), 400)

    try:
        fetched = retrieval.fetch(event, refresh=bool(body.get("refresh")))
    except Exception as exc:
        app.logger.warning("retrieval failed for %s: %s", event["id"], type(exc).__name__)
        return error("source_unavailable",
                     "We couldn't read the application. Please retry or open it directly.", 503)

    try:
        analysis = rules.analyze(event, profile, fetched["sources"])
    except Exception as exc:
        app.logger.warning("analysis failed for %s: %s", event["id"], type(exc).__name__)
        return error("decision_unavailable",
                     "We read the application but couldn't check the menu. Please retry or open it directly.", 503)

    decision = rules.verify(analysis, fetched["sources"], profile["addon"], profile["length_ft"])
    check_id = uuid.uuid4().hex[:12]
    result = {
        "check_id": check_id,
        "event_id": event["id"],
        "mode": fetched["mode"],
        "checked_at": fetched["fetched_at"],
        "source_url": event["application_url"],
        **decision,
    }
    CHECKS[check_id] = dict(result, addon=profile["addon"], via=fetched.get("via", []))
    return jsonify(result)


@app.post("/api/quote")
def quote():
    from engine import InvalidInput, QuoteUnavailable, quote as calc, simulate

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return error("invalid_input", "Send a JSON object.", 400)
    if not isinstance(body.get("check_id"), str) or not body["check_id"].strip():
        return error("invalid_input", "check_id must be a nonempty string.", 400)
    stored = CHECKS.get(body["check_id"])
    if stored is None:
        return error("unknown_check", "Run the menu check again.", 404)
    try:
        if body.get("scenario") is not None:
            return jsonify(simulate(stored, body, body["scenario"]))
        return jsonify(calc(stored, body))
    except QuoteUnavailable as exc:
        return error("quote_unavailable", str(exc), 409)
    except InvalidInput as exc:
        return error("invalid_input", str(exc), 400)


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", 5050)),
            debug=False, use_reloader=False)
