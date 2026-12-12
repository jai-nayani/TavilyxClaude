"""Fetch an event's vendor application with Tavily Search, falling back to Extract.

Returns labeled source text: A = application page, B = event listing.
Only successful fetches are cached, keyed by application URL and UTC date.
"""

import hashlib
import json
import os
import pathlib
import re
from datetime import datetime, timezone

from tavily import TavilyClient

CACHE = pathlib.Path(__file__).resolve().parent / ".cache"
DOMAINS = ["eventeny.com", "makrs.com", "foodeesfest.com"]
TIMEOUT = 8
KEYWORDS = re.compile(
    r"\$|fee|price|truck|trailer|vendor|menu|sell|lemonade|coffee|beverage|drink|deposit|"
    r"refund|power|generator|amp|approv|exclud|allowed|not allow|no |mexican|ice cream|"
    r"photo|unhitch|category|cuisine|deadline|tax|days|footprint|space|10x|x20|x30|x40|x50",
    re.I,
)
EXCERPT_LIMIT = 14000


class RetrievalError(Exception):
    pass


def _norm_url(url):
    return re.sub(r"^https?://(www\.)?", "", (url or "").strip()).rstrip("/").lower()


def _cache_path(event):
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = hashlib.sha256(f"full-text-v2|{event['application_url']}|{day}".encode()).hexdigest()[:16]
    return CACHE / f"{event['id']}-{key}.json"


PRIORITY = re.compile(r"\$\s?\d|prices?\b|not sell|may not|reserved for|no [a-z ,]+ (trucks?|vendors?) allowed|"
                      r"deposit|generator|amp\b|unhitch|pictures|photos", re.I)


def excerpt(text, limit=EXCERPT_LIMIT):
    """Keep price rows and rule sentences first, then other relevant lines, each with one line
    of context so table headers stay with their rows. Output keeps the page order."""
    # Flattened pages sometimes arrive as a single line longer than the prompt budget.
    lines = []
    for line in (text or "").splitlines():
        while len(line) > 1400:
            cut = line.rfind(" ", 900, 1400)
            cut = cut + 1 if cut >= 0 else 1400
            lines.append(line[:cut].rstrip())
            line = line[cut:]
        lines.append(line.rstrip())
    keep, size = set(), 0
    for pattern in (PRIORITY, KEYWORDS):
        for i, ln in enumerate(lines):
            if not pattern.search(ln):
                continue
            for j in (i - 1, i, i + 1):
                if 0 <= j < len(lines) and j not in keep and lines[j].strip():
                    if size + len(lines[j]) + 1 > limit:
                        break
                    keep.add(j)
                    size += len(lines[j]) + 1
    return "\n".join(lines[i] for i in sorted(keep))


def _client():
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        raise RetrievalError("TAVILY_API_KEY is not set.")
    return TavilyClient(api_key=key)


def fetch(event, refresh=False):
    """Return {"mode", "fetched_at", "sources": {"A": text, "B": text}, "via"}."""
    path = _cache_path(event)
    if not refresh and path.exists():
        saved = json.loads(path.read_text())
        saved["mode"] = "saved"
        return saved

    client = _client()
    app_url, event_url = _norm_url(event["application_url"]), _norm_url(event["event_url"])
    year = event["start_date"][:4]
    query = f"{event['name']} {event['city']} {year} food truck vendor application menu fees"
    found = {"A": "", "B": ""}
    via = []
    try:
        res = client.search(query, max_results=3, include_raw_content=True,
                            include_domains=DOMAINS, timeout=TIMEOUT)
        via.append("search")
        for r in res.get("results", []):
            u = _norm_url(r.get("url"))
            text = r.get("raw_content") or r.get("content") or ""
            if u == app_url:
                # A search summary can omit menu restrictions even when it mentions a fee.
                found["A"] = r.get("raw_content") or ""
            elif u == event_url:
                found["B"] = text
    except Exception as exc:  # network, quota or timeout; fall through to extract
        via.append(f"search_failed:{type(exc).__name__}")

    missing = []
    price_rows = (ln for ln in found["A"].splitlines() if "application fee" not in ln.lower())
    if (not any(re.search(r"\$\s*\d", row) for row in price_rows)
            or not re.search(r"truck|trailer", found["A"], re.I)):
        missing.append("A")
    if not found["B"].strip():
        missing.append("B")
    if missing:
        urls = {"A": event["application_url"], "B": event["event_url"]}
        try:
            res = client.extract(urls=[urls[k] for k in missing], extract_depth="advanced",
                                 timeout=TIMEOUT * 2)
            via.append("extract")
            for r in res.get("results", []):
                u = _norm_url(r.get("url"))
                for k in missing:
                    if u == _norm_url(urls[k]) and r.get("raw_content"):
                        found[k] = r["raw_content"]
        except Exception as exc:
            via.append(f"extract_failed:{type(exc).__name__}")

    if "A" in missing and found["A"] and not re.search(r"truck|trailer", found["A"], re.I):
        raise RetrievalError("The application text is incomplete.")
    if not found["A"].strip():
        raise RetrievalError("Could not read the organizer's application.")

    record = {
        "mode": "live",
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": found,
        "via": via,
    }
    CACHE.mkdir(exist_ok=True)
    path.write_text(json.dumps(record))
    return record
