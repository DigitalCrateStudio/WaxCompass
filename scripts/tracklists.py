"""Source-independent tracklist logic shared by the co-occurrence tools.

Used by scripts/nts.py and scripts/mixesdb.py: strict matching of the seed
artist and track, the window of neighbours either side of a play, the tally
across tracklists, and the common command-line options.
"""
import argparse
import re
import unicodedata
from collections import Counter

from _common import norm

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
    # A slash can be part of a single title as well as a medley separator.
    if title:
        yield key(title)
    for part in TITLE_SPLIT.split(title or ""):
        k = key(part)
        if k:
            yield k
            yield re.sub(r"^\d{1,3} ", "", k)


def title_matches(title, seed_title):
    return key(re.sub(r"[(\[].*?[)\]]", " ", seed_title)) in set(title_variants(title))


def version_key(title):
    """Keep named mixes and movements while tolerating credit punctuation and spacing."""
    text = re.sub(r"\s*[-(\[]?\s*original mix[)\]]?\s*$", "", title or "", flags=re.I)
    return re.sub(r"\s+", "", key(text.replace("–", "-").replace("—", "-")))


def version_matches(played, requested):
    expected = version_key(requested)
    if not expected:
        return False
    if version_key(played) == expected:
        return True
    # A record label may follow the version in a MixesDB credit.
    bare = re.sub(r"\s*\[[^\]]+\]\s*$", "", played or "")
    return version_key(bare) == expected and not re.search(r"mix|phase|dub|version", (played or "")[len(bare):], re.I)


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
