#!/usr/bin/env python3
"""DJ / curator co-occurrence on NTS Radio.

Given a seed artist (optionally one track), find NTS episodes whose tracklists
contain it and report what was played within N positions either side, tallied
across episodes. A host who plays the seed stands in for a friend with similar
taste, so the tracks around the seed are candidate recommendations.

How it works: the NTS search API (`/api/v2/search?types[]=track`) returns one
result per play of a matching track, ranked by relevance (quotes are ignored);
results are filtered with strict artist / title matching, deduplicated by
episode, and each episode's `/tracklist` is fetched.

Matching, neighbour windows and tallying live in scripts/tracklists.py.

Example:
  python3 scripts/nts.py neighbours --artist "Mr. YT" --alias "Missing Project" --window 3
"""
import re
import sys
import urllib.parse
from datetime import datetime

from _common import fetch_json, log, out
from tracklists import build_report, key, make_parser, make_seed, parse_args


API = "https://www.nts.live/api/v2"
PAGE = 60          # the search API returns at most 60 results per request
MAX_PAGES = 10     # per query; results are relevance-ranked, matches thin out fast
EPISODE = re.compile(r"^/shows/([^/]+)/episodes/([^/]+)")


def search_terms(seed):
    """Free-text queries likely to surface the seed: the title (and title + each
    name) for a track seed, otherwise each artist name. NTS search ignores
    punctuation, so names that normalise the same are searched once."""
    names = {}
    for n in [seed.artist, *seed.aliases]:
        names.setdefault(key(n), n)
    if not seed.track:
        return list(names.values())
    if seed.any_artist:
        return [seed.track]
    return [seed.track] + [f"{seed.track} {n}" for n in names.values()]


def search_episodes(seed, notes):
    """Return {(show, episode): (date, episode title)} for episodes with a play matching the seed,
    or None if every search request failed."""
    found, ok = {}, False
    for q in search_terms(seed):
        empty = 0
        for page in range(MAX_PAGES):
            url = f"{API}/search?" + urllib.parse.urlencode(
                {"q": q, "version": 2, "offset": page * PAGE, "limit": PAGE, "types[]": "track"})
            try:
                results = fetch_json(url, source="nts")["results"]
            except Exception as e:  # noqa: BLE001 - note and move on
                notes.append(f"search failed for {q!r} offset {page * PAGE}: {e}")
                break
            ok = True
            hits = 0
            for r in results:
                artist = ", ".join(a.get("name", "") for a in r.get("artists") or [])
                m = EPISODE.match((r.get("article") or {}).get("path", ""))
                if m and seed.matches(artist, r.get("title")):
                    hits += 1
                    found.setdefault(m.groups(), (parse_date(r.get("local_date")),
                                                  r["article"].get("title")))
            log(f"nts search {q!r} offset {page * PAGE}: {hits}/{len(results)} matching")
            empty = 0 if hits else empty + 1
            if len(results) < PAGE or empty >= 2:
                break
    return found if ok else None


def parse_date(s):
    try:
        return datetime.strptime(s, "%d %b %Y").strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def show_name(alias, cache):
    if alias not in cache:
        try:
            name = fetch_json(f"{API}/shows/{urllib.parse.quote(alias)}", source="nts").get("name") or ""
            cache[alias] = name.strip() or alias
        except Exception:  # noqa: BLE001 - the alias is a fine fallback
            cache[alias] = alias
    return cache[alias]


def fetch_tracklists(episodes, notes):
    """Return (tracklists, number of episodes that could not be fetched)."""
    lists, shows, failed = [], {}, 0
    for (show, ep), (date, title) in episodes:
        url = f"https://www.nts.live/shows/{show}/episodes/{ep}"
        try:
            rows = fetch_json(f"{API}/shows/{urllib.parse.quote(show)}/episodes/{urllib.parse.quote(ep)}/tracklist", source="nts")["results"]
        except Exception as e:  # noqa: BLE001
            notes.append(f"skipped {url}: {e}")
            failed += 1
            continue
        if not rows:
            notes.append(f"no tracklist: {url}")
            continue
        lists.append({
            "host": show_name(show, shows), "title": title or ep, "date": date, "url": url,
            "host_url": f"https://www.nts.live/shows/{show}",
            "tracks": [{"artist": r.get("artist") or "", "title": r.get("title") or ""} for r in rows],
        })
    return lists, failed


def main():
    parser = make_parser(__doc__, "--max-episodes", 100,
                         "fetch at most this many episodes, newest first (default 100)")
    args = parse_args(parser)
    seed = make_seed(args)
    notes = []
    episodes = search_episodes(seed, notes)
    if episodes is None:
        log("error: could not reach the NTS search API; see notes:", *notes)
        sys.exit(1)
    ordered = sorted(episodes.items(), key=lambda x: x[1][0] or "", reverse=True)
    if len(ordered) > args.max_episodes:
        notes.append(f"{len(ordered)} episodes found; fetched the newest {args.max_episodes}")
        ordered = ordered[:args.max_episodes]
    log(f"nts: {len(ordered)} episodes to fetch")
    lists, failed = fetch_tracklists(ordered, notes)
    if ordered and failed == len(ordered):
        log("error: no NTS tracklist could be fetched; see notes:", *notes)
        sys.exit(1)
    query = dict(seed.describe(), window=args.window, max_episodes=args.max_episodes)
    out(build_report("nts", query, lists, seed, args.window, notes))


if __name__ == "__main__":
    main()
