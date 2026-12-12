"""Build-time Tavily List pass for TruckMath (tavily-list skill steps, via tavily-python).

Inclusion: Raleigh or Durham food truck events occurring in the next 100 days that have a
public organizer vendor application. Cap: 3 rows. Raw responses go to .tavily/ (ignored).
Run: python scripts/list_events.py   then review and write lists/ and data/events.json.
"""

import json
import os
import pathlib
from datetime import datetime, timezone

from dotenv import load_dotenv
from tavily import TavilyClient

ROOT = pathlib.Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
OUT = ROOT / ".tavily"
OUT.mkdir(exist_ok=True)

ANGLES = [
    "Raleigh Foodees Fest 2027 food truck vendor application",
    "Raleigh Underground Market North Hills December 2026 food truck vendor application",
    "Durham Foodie Fare December 2026 food truck vendor application",
    "Raleigh food truck vendor application 2026 2027 eventeny",
    "Durham food truck event vendor application December 2026",
    "MAKRS markets Raleigh Durham food truck vendors",
]


def main():
    client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    summary = []
    for i, q in enumerate(ANGLES):
        res = client.search(q, search_depth="advanced", max_results=10, timeout=30)
        (OUT / f"list-{i}.json").write_text(json.dumps(res))
        for r in res.get("results", []):
            summary.append({"angle": i, "url": r["url"], "title": r.get("title", ""),
                            "snippet": (r.get("content") or "")[:300]})
    (OUT / "list-summary.json").write_text(json.dumps({"discovered_at": stamp, "angles": ANGLES,
                                                       "results": summary}, indent=1))
    print(f"{len(summary)} results from {len(ANGLES)} angles at {stamp}")


if __name__ == "__main__":
    main()
