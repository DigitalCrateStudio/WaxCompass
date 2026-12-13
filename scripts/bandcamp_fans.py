#!/usr/bin/env python3
"""Fan-collections prong: what else do the supporters of a Bandcamp release buy and follow?

For each seed album/track URL, read the supporters shown on the page, open each
supporter's public fan page (bandcamp.com/<username>), and count how many of
those fans own, wishlist or follow each other release and artist. Releases by
the seed artist or its label are listed separately under "seed_related".

Only public HTML (and the JSON Bandcamp embeds in it) is read: no logins and no
private POST APIs. A fan page shows only about the 20 most recent purchases, so
counts lean toward recent releases; an older record that still recurs is a
stronger signal.

Example:
  python3 scripts/bandcamp_fans.py --url https://mryt.bandcamp.com/album/brand-new-day --max-fans 50
"""
import argparse
import html
import json
import re
import sys
import urllib.error
import urllib.parse
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BROWSER_UA, fetch, log, norm, out  # noqa: E402

MIN_INTERVAL = 1.5  # seconds between requests to the same Bandcamp host
FAN_PAGE = "https://bandcamp.com/{}"
RECENT_ONLY_NOTE = (
    "A public fan page shows only roughly the 20 most recent purchases (plus a first batch of wishlist "
    "and followed artists), so counts are biased toward recent releases; older records that still recur "
    "count for more."
)

_use_browser_ua = False


# ---------------------------------------------------------------- parsing (pure)

def _blob(page, attr_regex):
    """Parse the HTML-escaped JSON in the first attribute matching `attr_regex`, or return None."""
    m = re.search(attr_regex + r'="([^"]*)"', page)
    if not m:
        return None
    try:
        return json.loads(html.unescape(m.group(1)))
    except ValueError:
        return None


def clean_url(url):
    """Drop query string, fragment and trailing slash so URLs compare equal."""
    parts = urllib.parse.urlsplit(url or "")
    return urllib.parse.urlunsplit((parts.scheme or "https", parts.netloc.lower(), parts.path.rstrip("/"), "", ""))


def parse_release_page(page, url):
    """Seed facts from an album/track page: artist, title, band ids and host."""
    tralbum = _blob(page, r"data-tralbum") or {}
    band = _blob(page, r"data-band") or {}
    current = tralbum.get("current") or {}
    names = {n for n in (tralbum.get("artist"), band.get("name")) if n}
    band_ids = {i for i in (current.get("band_id"), current.get("selling_band_id"), band.get("id")) if i}
    return {
        "url": clean_url(tralbum.get("url") or url),
        "artist": tralbum.get("artist") or band.get("name"),
        "title": current.get("title"),
        "names": sorted(names),
        "band_ids": sorted(band_ids),
        "host": urllib.parse.urlsplit(url).netloc.lower(),
    }


def parse_supporters(page):
    """Supporters shown on an album/track page.

    Returns (fans, more_available). Each fan is {username, name, url}. Uses the
    embedded collectors-data JSON, falling back to the fan links in the HTML.
    """
    data = _blob(page, r'id="collectors-data" data-blob') or {}
    fans = {}
    for f in (data.get("reviews") or []) + (data.get("thumbs") or []):
        user = f.get("username")
        if user and user not in fans:
            fans[user] = {"username": user, "name": f.get("name") or user, "url": FAN_PAGE.format(user)}
    if not fans:
        for m in re.finditer(r'href="https://bandcamp\.com/([A-Za-z0-9_.-]+)\?from=fanthanks"', page):
            user = m.group(1)
            fans.setdefault(user, {"username": user, "name": user, "url": FAN_PAGE.format(user)})
    more = bool(data.get("more_thumbs_available") or data.get("more_reviews_available"))
    return list(fans.values()), more


def _band_url(hints):
    hints = hints or {}
    if hints.get("custom_domain"):
        return "https://" + hints["custom_domain"]
    if hints.get("subdomain"):
        return f"https://{hints['subdomain']}.bandcamp.com"
    return None


def parse_fan_page(page):
    """Visible collection, wishlist and followed artists on a public fan page, or None if absent."""
    data = _blob(page, r'id="pagedata" data-blob')
    if not data or "item_cache" not in data:
        return None
    cache = data["item_cache"] or {}

    def items(section):
        rows = []
        for v in (cache.get(section) or {}).values():
            if not v.get("item_url"):
                continue
            rows.append({
                "artist": v.get("band_name"),
                "title": v.get("item_title"),
                "url": clean_url(v["item_url"]),
                "band_id": v.get("band_id"),
            })
        return rows

    following = [
        {"name": b.get("name"), "url": _band_url(b.get("url_hints")), "band_id": b.get("band_id")}
        for b in (cache.get("following_bands") or {}).values() if b.get("name")
    ]
    fan = data.get("fan_data") or {}
    return {
        "username": fan.get("username"),
        "collection_count": data.get("collection_count"),
        "owned": items("collection"),
        "wishlist": items("wishlist"),
        "following": following,
    }


# ---------------------------------------------------------------- tally (pure)

CREDIT_SPLIT = re.compile(r"\s*(?:,|/|&|\+|\bfeat\.?|\bft\.?|\bvs\.?)\s+|\s*[,/&+]\s*", re.I)
VARIOUS = {"various", "various artists", "va", "v a"}


def artist_parts(credit):
    """Normalised names in a credit: 'A, Mr.YT & B feat. C' -> {'a', 'mr yt', 'b', 'c'}."""
    return {norm(p) for p in CREDIT_SPLIT.split(credit or "") if norm(p)}


def _host(url):
    return urllib.parse.urlsplit(url or "").netloc.lower()


def seed_reason(entry, seed, label_hosts=()):
    """Why an item or followed band counts as the seed's own, or None.

    "seed artist": credited to a seed name; "seed account": sold by the same Bandcamp
    account as a seed page (the artist's own page or the label selling it);
    "seed label": on a host that also sells releases credited to the seed artist.
    """
    if artist_parts(entry.get("artist") or entry.get("name")) & seed["names"]:
        return "seed artist"
    host = _host(entry.get("url"))
    if entry.get("band_id") in seed["band_ids"] or host in seed["hosts"]:
        return "seed account"
    if host in label_hosts:
        return "seed label"
    return None


def _by_count(row):
    return -row["fans"], (row.get("artist") or row.get("name") or "").lower()


def tally(fans, seed, min_count=2):
    """Count, per release / artist / followed artist, how many distinct fans have it.

    `fans` is a list of parse_fan_page() results; `seed` has sets `urls`, `band_ids`,
    `hosts` and normalised `names`. Rows below `min_count` fans are dropped, except
    in seed_related, which is listed in full; "artists" counts only releases that
    are not seed-related.
    """
    owned, wished, info = defaultdict(set), defaultdict(set), {}
    artist_fans, follow_fans, follow_info = defaultdict(set), defaultdict(set), {}
    for i, fan in enumerate(fans):
        for kind, bucket in (("owned", owned), ("wishlist", wished)):
            for it in fan[kind]:
                if it["url"] in seed["urls"]:
                    continue
                bucket[it["url"]].add(i)
                info.setdefault(it["url"], it)
        for b in fan["following"]:
            follow_fans[b["name"]].add(i)
            follow_info.setdefault(b["name"], b)

    label_hosts = {_host(u) for u, it in info.items() if seed_reason(it, seed) == "seed artist"} - seed["hosts"]
    items, seed_related = [], []
    for url, it in info.items():
        o, w = owned[url], wished[url]
        row = {"artist": it["artist"], "title": it["title"], "url": url, "fans": len(o | w),
               "kind": "owned" if not w - o else "wishlist" if not o else "mixed"}
        reason = seed_reason(it, seed, label_hosts)
        if reason:
            seed_related.append(dict(row, reason=reason))
            continue
        if row["fans"] >= min_count:
            items.append(row)
        if it["artist"]:
            artist_fans[it["artist"]] |= o | w

    artists = [{"name": a, "fans": len(f)} for a, f in artist_fans.items()
               if len(f) >= min_count and norm(a) not in VARIOUS]
    followed = [{"name": n, "url": follow_info[n]["url"], "fans": len(f)} for n, f in follow_fans.items()
                if len(f) >= min_count and not seed_reason(follow_info[n], seed, label_hosts)]
    return {
        "items": sorted(items, key=_by_count),
        "seed_related": sorted(seed_related, key=_by_count),
        "artists": sorted(artists, key=_by_count),
        "followed_artists": sorted(followed, key=_by_count),
        "seed_label_hosts": sorted(label_hosts),
    }


# ---------------------------------------------------------------- network

def get_page(url):
    """Fetch a Bandcamp page politely; switch to a browser User-Agent only if the default is refused."""
    global _use_browser_ua
    headers = {"User-Agent": BROWSER_UA} if _use_browser_ua else None
    try:
        return fetch(url, source="bandcamp", headers=headers, min_interval=MIN_INTERVAL)
    except urllib.error.HTTPError as e:
        if e.code not in (403, 406) or _use_browser_ua:
            raise
        log(f"HTTP {e.code} with the default User-Agent; retrying with a browser User-Agent")
        _use_browser_ua = True
        return fetch(url, source="bandcamp", headers={"User-Agent": BROWSER_UA}, min_interval=MIN_INTERVAL)


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Tally the releases and artists that recur across the public fan pages of a "
                    "Bandcamp release's supporters. Prints one JSON object on stdout.",
        epilog="Example: python3 scripts/bandcamp_fans.py --url https://ARTIST.bandcamp.com/album/TITLE",
    )
    p.add_argument("--url", action="append", required=True, metavar="ALBUM_URL",
                   help="seed album or track URL (repeatable)")
    p.add_argument("--max-fans", type=int, default=150, help="most fan pages to visit (default 150)")
    p.add_argument("--min-count", type=int, default=2,
                   help="only list releases/artists held by at least this many fans (default 2)")
    p.add_argument("--seed-name", action="append", default=[], metavar="NAME",
                   help="extra artist or label name (e.g. an alias) to treat as seed-related (repeatable)")
    args = p.parse_args(argv)

    notes = [RECENT_ONLY_NOTE]
    seed = {"urls": set(), "band_ids": set(), "hosts": set(), "names": {norm(n) for n in args.seed_name}}
    seeds, supporters = [], {}
    for url in args.url:
        try:
            page = get_page(url)
        except (urllib.error.URLError, OSError) as e:
            notes.append(f"seed page failed and was skipped: {url} ({e})")
            continue
        info = parse_release_page(page, url)
        fans, more = parse_supporters(page)
        log(f"{info['artist']} - {info['title']}: {len(fans)} supporters shown")
        if more:
            notes.append(f"{info['url']}: the page shows {len(fans)} supporters; more exist but loading them "
                         "needs Bandcamp's private API, which this tool does not use")
        seeds.append({"url": info["url"], "artist": info["artist"], "title": info["title"],
                      "supporters_shown": len(fans)})
        seed["urls"] |= {info["url"], clean_url(url)}
        seed["band_ids"] |= set(info["band_ids"])
        seed["hosts"].add(info["host"])
        seed["names"] |= {norm(n) for n in info["names"]}
        for f in fans:
            supporters.setdefault(f["username"], f)

    to_visit = list(supporters.values())[: args.max_fans]
    if len(supporters) > len(to_visit):
        notes.append(f"visited {len(to_visit)} of {len(supporters)} supporters (--max-fans)")
    parsed, empty = [], 0
    for i, f in enumerate(to_visit, 1):
        log(f"  fan {i}/{len(to_visit)}: {f['username']}")
        try:
            fan = parse_fan_page(get_page(f["url"]))
        except (urllib.error.URLError, OSError) as e:
            notes.append(f"fan page failed and was skipped: {f['url']} ({e})")
            continue
        if fan is None:
            notes.append(f"fan page had no readable collection data: {f['url']}")
            continue
        if not (fan["owned"] or fan["wishlist"] or fan["following"]):
            empty += 1
        parsed.append(fan)
    if empty:
        notes.append(f"{empty} fan pages showed no public purchases, wishlist or follows")
    if _use_browser_ua:
        notes.append("Bandcamp refused the default User-Agent, so a browser User-Agent was used")

    result = tally(parsed, seed, args.min_count)
    label_hosts = result.pop("seed_label_hosts")
    if label_hosts:
        notes.append("treated as the seed artist's label(s), because they also sell the seed artist's releases: "
                     + ", ".join(label_hosts))
    out({
        "query": {"urls": args.url, "max_fans": args.max_fans, "min_count": args.min_count,
                  "seed_names": sorted(n for n in seed["names"] if n)},
        "seeds": seeds,
        "fans_examined": len(parsed),
        **result,
        "notes": notes,
    })


if __name__ == "__main__":
    main()
