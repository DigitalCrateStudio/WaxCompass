#!/usr/bin/env python3
"""Fill in a playable YouTube video for each recommendation.

For every item in data/recs/*.json that has no links.youtube_id, search YouTube
for the item's "play" query (or "artist title") and store the first result's
video id, title and length. It prints each match: read the titles afterwards,
because roughly one first result in eight is wrong (another track, a trailer, a
live version). Fix those by giving the item a more specific "play" query and
rerunning with --only ID, or clear them with --clear ID. A cleared item is marked
with links.youtube_skip so later runs leave it alone (--only ID undoes that).

Run:  python3 scripts/resolve_youtube.py [SEED ...] [--force] [--only ID ...] [--clear ID ...]
"""
import argparse
import json
import re
import time
import urllib.parse

from _common import BROWSER_UA, RECS, fetch, log

KEYS = ("youtube_id", "youtube_title", "youtube_length")


def parse_results(html):
    """Return [(video_id, title, length)] from a YouTube search results page."""
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S)
    if not m:
        return []
    found = []

    def walk(o):
        if isinstance(o, dict):
            v = o.get("videoRenderer")
            if v and "videoId" in v:
                title = "".join(r.get("text", "") for r in v.get("title", {}).get("runs", []))
                found.append((v["videoId"], title, v.get("lengthText", {}).get("simpleText", "")))
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(json.loads(m.group(1)))
    return found


def search(query):
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query)
    html = fetch(url, source="youtube", ttl_days=7, min_interval=1.0,
                 headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"})
    r = parse_results(html)
    return r[0] if r else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("seeds", nargs="*", help="seed file names without .json (default: all)")
    ap.add_argument("--force", action="store_true", help="re-resolve items that already have a video")
    ap.add_argument("--only", nargs="+", default=[], metavar="ID", help="only these item ids (implies --force)")
    ap.add_argument("--clear", nargs="+", default=[], metavar="ID", help="remove the video from these item ids")
    a = ap.parse_args()
    files = [RECS / f"{s}.json" for s in a.seeds] or sorted(RECS.glob("*.json"))
    for p in files:
        d = json.loads(p.read_text(encoding="utf-8"))
        changed = 0
        for it in d["items"]:
            links = it.setdefault("links", {})
            if it["id"] in a.clear:
                for k in KEYS:
                    links.pop(k, None)
                links["youtube_skip"] = True
                changed += 1
                continue
            if a.only and it["id"] not in a.only:
                continue
            if (links.get("youtube_id") or links.get("youtube_skip")) and not (a.force or a.only):
                continue
            links.pop("youtube_skip", None)
            q = it.get("play") or f'{it["artist"]} {it["title"]}'
            r = None
            for attempt in range(2):
                try:
                    r = search(q)
                except Exception as e:  # one failed lookup shouldn't stop the run
                    log(f"  ! {q}: {e}")
                if r:
                    break
                time.sleep(2)
            if r:
                links["youtube_id"], links["youtube_title"], links["youtube_length"] = r
                changed += 1
                print(f"  {it['id']}: {q!r} -> {r[1]} [{r[2]}]")
            else:
                print(f"  {it['id']}: no result for {q!r}")
        p.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{p.name}: {changed} updated")


if __name__ == "__main__":
    main()
