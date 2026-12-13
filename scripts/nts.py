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

This module also holds the source-independent tracklist logic (seed matching,
neighbour windows, tallying, CLI options) that scripts/mixesdb.py reuses.

Example:
  python3 scripts/nts.py neighbours --artist "Mr. YT" --alias "Missing Project" --window 3
"""
import argparse
import re
import sys
import unicodedata
import urllib.parse
from collections import Counter
from datetime import datetime

from _common import fetch_json, log, norm, out

# ---------------------------------------------------------------------------
# Source-independent tracklist logic (shared with mixesdb.py)
# ---------------------------------------------------------------------------

# Separators between credited artists: "A, B", "A & B", "A feat. B", "A vs B", "A x B" ...
CREDIT_SPLIT = re.compile(
    r"\s*(?:,|;|\s/\s|\+|&|\band\b|\bfeat\b\.?|\bft\b\.?|\bfeaturing\b|\bwith\b|\bvs\b\.?|\bx\b|\bpresents\b|\bpres\b\.?)\s*",
    re.I,
)


def key(s):
    """norm() plus accent folding, so "Você" matches "Voce"."""
    s = unicodedata.normalize("NFKD", s or "")
    return norm("".join(c for c in s if not unicodedata.combining(c)))


def credited(artist):
    """Normalised names credited on a track: the whole string and each separate credit."""
    names = {key(artist)} | {key(p) for p in CREDIT_SPLIT.split(artist or "")}
    names.discard("")
    return names


def artist_matches(artist, names):
    """True if `artist` is, or credits as a separate artist, one of the normalised `names`.

    Substrings do not count: "Mr. YT" does not match "YT" or "Mr. YTT".
    """
    return bool(credited(artist) & names)


# Splits a played title into parts any of which may be the song: "A / B" medleys,
# "(Mix)" and "[Label]" notes, "- 2003 Remaster" suffixes, "X aka Y", "Y ~subtitle", "Y "Theme"".
TITLE_SPLIT = re.compile(r"\s*(?:\s/\s|~|\baka\b|\s-\s|[()\[\]\"“”«»])\s*", re.I)


def title_variants(title):
    """Comparable parts of a played title, each also without a leading track number."""
    for part in TITLE_SPLIT.split(title or ""):
        k = key(part)
        if k:
            yield k
            yield re.sub(r"^\d{1,3} ", "", k)


def title_matches(title, seed_title):
    return key(re.sub(r"[(\[].*?[)\]]", " ", seed_title)) in set(title_variants(title))


class Seed:
    def __init__(self, artist, aliases=(), track=None, any_artist=False):
        self.artist = artist
        self.aliases = list(dict.fromkeys(aliases))
        self.names = {key(n) for n in [artist, *aliases] if key(n)}
        self.track = track
        self.any_artist = any_artist

    def by_seed_artist(self, artist):
        return artist_matches(artist, self.names)

    def matches(self, artist, title):
        if self.track and not title_matches(title, self.track):
            return False
        return self.any_artist or self.by_seed_artist(artist)

    def describe(self):
        return {"artist": self.artist, "aliases": self.aliases, "track": self.track,
                "any_artist": self.any_artist}


UNKNOWN = {"", "unknown", "unknown artist", "id", "various", "various artists"}


def neighbours(tracks, seed, window):
    """For each seed play in `tracks` (dicts with artist/title), return
    (index, before, after) with up to `window` tracks either side."""
    hits = []
    for i, t in enumerate(tracks):
        if seed.matches(t["artist"], t["title"]):
            hits.append((i, tracks[max(0, i - window):i], tracks[i + 1:i + 1 + window]))
    return hits


def build_report(source, query, tracklists, seed, window, notes):
    """Turn fetched tracklists into the output object.

    Each tracklist is a dict: host, title, date, url, host_url, tracks [{artist, title}].
    Co-occurrence counts distinct tracklists, so a track played twice near the
    seed in one set counts once, and the seed artist and aliases are excluded.
    """
    entries = []
    artists = {}  # artist key -> {"artist", "lists": set, "hosts": set, "tracks": {title key: [title, set]}}
    host_lists = Counter()
    host_url = {}
    for n, tl in enumerate(tracklists):
        tracks = tl["tracks"]
        hits = neighbours(tracks, seed, window)
        if not hits:
            notes.append(f"seed not found in tracklist: {tl['url']}")
            continue
        host_lists[tl["host"]] += 1
        host_url.setdefault(tl["host"], tl.get("host_url"))
        near = set()
        for i, before, after in hits:
            entries.append({
                "host": tl["host"], "title": tl["title"], "date": tl["date"], "url": tl["url"],
                "seed": {"artist": tracks[i]["artist"], "title": tracks[i]["title"]},
                "position": i + 1, "length": len(tracks),
                "before": [{"artist": t["artist"], "title": t["title"]} for t in before],
                "after": [{"artist": t["artist"], "title": t["title"]} for t in after],
            })
            near.update(range(max(0, i - window), min(len(tracks), i + 1 + window)))
        near -= {i for i, _, _ in hits}
        for j in near:
            t = tracks[j]
            if key(t["artist"]) in UNKNOWN or seed.by_seed_artist(t["artist"]):
                continue
            a = artists.setdefault(key(t["artist"]), {"artist": t["artist"], "lists": set(),
                                                      "hosts": set(), "tracks": {}})
            a["lists"].add(n)
            a["hosts"].add(tl["host"])
            a["tracks"].setdefault(key(t["title"]), [t["title"], set()])[1].add(n)
    cooc = [{
        "artist": a["artist"], "lists": len(a["lists"]), "hosts": sorted(a["hosts"]),
        "tracks": sorted(({"title": title, "count": len(ls)} for title, ls in a["tracks"].values()),
                         key=lambda x: (-x["count"], key(x["title"]))),
    } for a in artists.values()]
    cooc.sort(key=lambda x: (-x["lists"], key(x["artist"])))
    hosts = [{"host": h, "plays": c, "url": host_url[h]}
             for h, c in sorted(host_lists.items(), key=lambda x: (-x[1], key(x[0])))]
    return {"source": source, "query": query, "tracklists": entries, "cooccurrence": cooc,
            "hosts": hosts, "notes": notes}


def make_parser(description, limit_flag, limit_default, limit_help):
    """CLI shared by the co-occurrence tools: `<tool> neighbours --artist ...`."""
    p = argparse.ArgumentParser(description=description,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    n = sub.add_parser("neighbours", help="tracks played near the seed, tallied across tracklists",
                       description="Find tracklists containing the seed and tally what was "
                                   "played within --window positions of it. Prints one JSON "
                                   "object on stdout; progress goes to stderr.")
    n.add_argument("--artist", required=True, help="seed artist name")
    n.add_argument("--track", help="only count plays of this track title (loose match)")
    n.add_argument("--alias", action="append", default=[], metavar="NAME",
                   help="another name the seed artist releases under (repeatable)")
    n.add_argument("--any-artist", action="store_true",
                   help="with --track, count versions of the title by any artist")
    n.add_argument("--window", type=int, default=3, help="positions either side (default 3)")
    n.add_argument(limit_flag, type=int, default=limit_default, help=limit_help)
    return p


def parse_args(parser):
    args = parser.parse_args()
    if args.any_artist and not args.track:
        parser.error("--any-artist needs --track")
    if args.window < 1:
        parser.error("--window must be at least 1")
    return args


def make_seed(args):
    return Seed(args.artist, args.alias, args.track, args.any_artist)


# ---------------------------------------------------------------------------
# NTS
# ---------------------------------------------------------------------------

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
            name = fetch_json(f"{API}/shows/{alias}", source="nts").get("name") or ""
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
            rows = fetch_json(f"{API}/shows/{show}/episodes/{ep}/tracklist", source="nts")["results"]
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
