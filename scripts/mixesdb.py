#!/usr/bin/env python3
"""DJ / curator co-occurrence on MixesDB.

Given a seed artist (optionally one track), find DJ sets and radio shows on
MixesDB whose tracklists contain it and report what was played within N
positions either side, tallied across sets.

How it works: MixesDB is a MediaWiki site. Full-text search
(`api.php?action=query&list=search`) finds pages mentioning the seed; their
wikitext is fetched in batches and the "== Tracklist ==" section is parsed
(lines like "# [12] Artist - Title [Label]" or "[12] Artist - Title" inside
<list>). Matching, windows and tallying are shared through scripts/tracklists.py.

Example:
  python3 scripts/mixesdb.py neighbours --artist "Mr. YT" --alias "Missing Project" --max-pages 60
"""
import re
import sys
import urllib.parse

from _common import fetch_json, log, out
from tracklists import build_report, make_parser, make_seed, parse_args

API = "https://www.mixesdb.com/w/api.php"
SITE = "https://www.mixesdb.com/w/"
BATCH = 20          # titles per wikitext request
MAX_RESULTS = 500   # search results read per query


def api(params):
    return fetch_json(API + "?" + urllib.parse.urlencode(dict(params, format="json", formatversion=2)),
                      source="mixesdb")


def parse_tracklist(wikitext):
    """Return [{artist, title}] from a page's Tracklist section, in order.

    Unidentified tracks ("?") keep their slot with an empty artist, so windows
    count real positions; "..." gap markers, part headings and notes are skipped.
    """
    m = re.search(r"^==\s*Tracklist\s*==\s*$(.*?)(?=^==[^=]|\[\[Category:|\Z)", wikitext, re.S | re.M)
    if not m:
        return []
    tracks = []
    for line in m.group(1).splitlines():
        line = re.sub(r"</?list>", "", line).strip()
        if line.startswith("#"):
            line = line.lstrip("#").strip()
        elif not re.match(r"\[\d", line):
            continue
        line = re.sub(r"^\[[\d:?]+\]\s*", "", line)                 # cue time / position
        line = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", line)  # [[link|text]] -> text
        line = re.sub(r"\s*\[[^\[\]]*\]\s*$", "", line)                # trailing [Label - Cat#]
        line = re.sub(r"^w/\s*", "", line.replace("'''", "").replace("''", "")).strip()
        if not line or line == "...":
            continue
        artist, sep, title = line.partition(" - ")
        if not sep:
            artist, title = "", line
        tracks.append({"artist": artist.strip(), "title": title.strip().strip("'")})
    return tracks


def page_meta(title):
    """Date and DJ from a MixesDB title like "2017-05-17 - Fish Go Deep - Go Deep Podcast"
    or "1998-09 - Dylan Drazen @ The Cervix, Brooklyn" (a partial date gives None)."""
    parts = title.split(" - ")
    dated = re.fullmatch(r"\d{4}(-\d{2}){0,2}|\d{3}X", parts[0])
    host = parts[1] if dated and len(parts) > 1 else title
    date = parts[0] if dated and len(parts[0]) == 10 else None
    return date, host.split(" @ ")[0].strip()


def search_queries(seed):
    """CirrusSearch phrase queries: each artist name, or the title (with each name
    unless --any-artist). Spelling variants are kept, since phrase search is literal."""
    names = list(dict.fromkeys([seed.artist, *seed.aliases]))
    if not seed.track:
        return [f'"{n}"' for n in names]
    if seed.any_artist:
        return [f'"{seed.track}"']
    return [f'"{seed.track}" "{n}"' for n in names]


def search_pages(seed, max_pages, notes):
    """Titles of pages matching any query, in result order; None if every request failed."""
    titles, ok = {}, False
    for q in search_queries(seed):
        offset = 0
        while offset is not None and offset < MAX_RESULTS:
            try:
                d = api({"action": "query", "list": "search", "srsearch": q, "srlimit": 100,
                         "sroffset": offset, "srnamespace": 0})
            except Exception as e:  # noqa: BLE001
                notes.append(f"search failed for {q!r}: {e}")
                break
            ok = True
            hits = d["query"]["search"]
            titles.update((r["title"], None) for r in hits)
            log(f"mixesdb search {q} offset {offset}: {len(hits)} pages")
            offset = d.get("continue", {}).get("sroffset")
    if len(titles) > max_pages:
        notes.append(f"{len(titles)} pages found; fetched the first {max_pages}")
    return list(titles)[:max_pages] if ok else None


def fetch_tracklists(titles, notes):
    """Return (tracklists, number of pages that could not be fetched)."""
    lists, failed = [], 0
    for i in range(0, len(titles), BATCH):
        batch = titles[i:i + BATCH]
        try:
            pages = api({"action": "query", "prop": "revisions", "rvprop": "content",
                         "rvslots": "main", "titles": "|".join(batch)})["query"]["pages"]
        except Exception as e:  # noqa: BLE001
            notes.append(f"skipped {len(batch)} pages ({batch[0]} ...): {e}")
            failed += len(batch)
            continue
        for p in pages:
            url = SITE + urllib.parse.quote(p["title"].replace(" ", "_"))
            rev = (p.get("revisions") or [{}])[0]
            tracks = parse_tracklist(rev.get("slots", {}).get("main", {}).get("content", ""))
            if not tracks:
                notes.append(f"no parseable tracklist: {url}")
                continue
            date, host = page_meta(p["title"])
            category = urllib.parse.quote("Category:" + host.replace(" ", "_"), safe=":/")
            lists.append({"host": host, "title": p["title"], "date": date, "url": url,
                          "host_url": SITE + category, "tracks": tracks})
    return lists, failed


def main():
    parser = make_parser(__doc__, "--max-pages", 60,
                         "fetch at most this many MixesDB pages (default 60)")
    args = parse_args(parser)
    seed = make_seed(args)
    notes = []
    titles = search_pages(seed, args.max_pages, notes)
    if titles is None:
        log("error: could not reach the MixesDB API; see notes:", *notes)
        sys.exit(1)
    log(f"mixesdb: {len(titles)} pages to fetch")
    lists, failed = fetch_tracklists(titles, notes)
    if titles and failed == len(titles):
        log("error: no MixesDB page could be fetched; see notes:", *notes)
        sys.exit(1)
    query = dict(seed.describe(), window=args.window, max_pages=args.max_pages)
    out(build_report("mixesdb", query, lists, seed, args.window, notes))


if __name__ == "__main__":
    main()
