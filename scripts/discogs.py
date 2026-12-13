#!/usr/bin/env python3
"""Read-only Discogs API client for music research: artists, releases, labels, style search, verification.

Every subcommand prints one compact JSON object on stdout (normalised, not a raw
API dump); progress and warnings go to stderr. Responses are cached under
data/cache/discogs/ so repeated runs are cheap.

Needs a personal access token: set DISCOGS_TOKEN or save it in
~/.config/discogs/token. The token is sent only in the Authorization header to
api.discogs.com and is never printed, logged or cached. Only public database
endpoints are used (no collection, wantlist or other user data).

Examples:
  python3 scripts/discogs.py artist "Mr. YT"
  python3 scripts/discogs.py releases 13767 --aliases
  python3 scripts/discogs.py label "Short Span" --from 1995 --to 2000 --details --max 50
  python3 scripts/discogs.py search --style "Deep House" --also-style Ambient --years 1996-1998 --pages 2
  python3 scripts/discogs.py release 132421
  python3 scripts/discogs.py verify --artist "Beto Guedes" --track "Lumiar"
"""
import argparse
import os
import re
import sys
import time
import urllib.error
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import fetch_json, log, norm, out  # noqa: E402

API = "https://api.discogs.com"
SITE = "https://www.discogs.com"
TOKEN_FILE = Path("~/.config/discogs/token").expanduser()
MIN_INTERVAL = 1.1  # Discogs allows 60 authenticated requests per minute
RATE_LIMIT_WAITS = (30, 60, 90)  # seconds to back off on successive HTTP 429s
PROFILE_CHARS = 600

_token = None


# ---------------------------------------------------------------- token and HTTP

def load_token():
    """Return the token from DISCOGS_TOKEN or ~/.config/discogs/token, or exit with instructions."""
    tok = os.environ.get("DISCOGS_TOKEN", "").strip()
    if not tok and TOKEN_FILE.exists():
        tok = TOKEN_FILE.read_text(encoding="utf-8").strip()
    if not tok:
        sys.exit(
            "No Discogs token found.\n"
            "Create one at discogs.com: Settings -> Developers -> Generate new token.\n"
            f"Then either save it in {TOKEN_FILE} (one line, chmod 600)\n"
            "or export DISCOGS_TOKEN=... in your shell."
        )
    return tok


def api(path, **params):
    """GET an api.discogs.com path and return parsed JSON, or None on 404.

    The token goes only in a header, which fetch() never caches. HTTP 429 is
    retried after a long pause because the limit is a one-minute window.
    """
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    url = API + path + ("?" + query if query else "")
    if urllib.parse.urlsplit(url).netloc != "api.discogs.com":
        raise ValueError("refusing to send the token outside api.discogs.com")
    headers = {"Authorization": "Discogs token=" + _token}
    for wait in RATE_LIMIT_WAITS + (None,):
        try:
            return fetch_json(url, source="discogs", headers=headers, min_interval=MIN_INTERVAL, retries=1)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429 and wait is not None:
                log(f"rate limited by Discogs; waiting {wait}s")
                time.sleep(wait)
                continue
            if e.code == 401:
                sys.exit("Discogs rejected the token (HTTP 401). Generate a new one and save it again.")
            raise
    return None  # pragma: no cover


def paged(path, key, max_pages=20, **params):
    """Collect `key` items across pages of a paginated endpoint."""
    items = []
    for page in range(1, max_pages + 1):
        data = api(path, page=page, per_page=100, **params) or {}
        items += data.get(key, [])
        pages = (data.get("pagination") or {}).get("pages", 1)
        if page >= pages:
            break
        log(f"  {path}: page {page}/{pages}")
    return items


# ---------------------------------------------------------------- pure helpers

def strip_suffix(name):
    """'John Smith (2)' -> 'John Smith' (Discogs disambiguation suffix)."""
    return re.sub(r"\s*\(\d+\)$", "", name or "").strip()


def clean_profile(text, limit=PROFILE_CHARS):
    """Turn Discogs profile markup into plain text and trim it."""
    t = text or ""
    t = re.sub(r"\[(?:a|l|m|r)=([^\]]+)\]", r"\1", t)          # [a=Name] -> Name
    t = re.sub(r"\[url=[^\]]*\]([^\[]*)\[/url\]", r"\1", t)     # [url=..]text[/url]
    t = re.sub(r"\[/?[biu]\]", "", t)                            # [b] [/i] ...
    t = re.sub(r"\[(?:a|l|m|r)\d+\]", "", t)                     # bare id refs
    t = " ".join(t.split())
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


def site_url(uri):
    return SITE + uri if uri and uri.startswith("/") else uri


def want_have_ratio(want, have):
    """Community want/have ratio; a high value suggests a scarce, sought-after record."""
    if not want:
        return 0.0
    return round(want / max(have or 0, 1), 2)


def norm_search_result(r):
    c = r.get("community") or {}
    have, want = c.get("have", 0), c.get("want", 0)
    labels = r.get("label") or []
    return {
        "id": r.get("id"),
        "type": r.get("type"),
        "master_id": r.get("master_id") or None,
        "title": r.get("title"),
        "year": int(r["year"]) if str(r.get("year") or "").isdigit() else None,
        "country": r.get("country"),
        "label": labels[0] if labels else None,
        "catno": r.get("catno"),
        "styles": r.get("style") or [],
        "have": have,
        "want": want,
        "want_have": want_have_ratio(want, have),
        "url": site_url(r.get("uri")),
    }


def has_styles(result, required):
    """True if a normalised result carries every style in `required` (case-insensitive)."""
    have = {s.lower() for s in result.get("styles") or []}
    return all(s.lower() in have for s in required)


def dedupe_by_master(results):
    """Keep one entry per master (the most-wanted); releases without a master stay as they are."""
    best = {}
    for r in results:
        key = ("m", r["master_id"]) if r.get("master_id") else (r.get("type"), r.get("id"))
        if key not in best or r["want"] > best[key]["want"]:
            best[key] = r
    return list(best.values())


def flatten_tracklist(tracklist):
    """Tracks (including index sub-tracks), without headings, as compact dicts."""
    tracks = []
    for t in tracklist or []:
        if t.get("type_") == "index":
            tracks += flatten_tracklist(t.get("sub_tracks"))
        elif t.get("type_", "track") == "track":
            tracks.append({
                "position": t.get("position") or "",
                "title": t.get("title") or "",
                "artists": [strip_suffix(a.get("name")) for a in t.get("artists") or []],
                "duration": t.get("duration") or "",
            })
    return tracks


def title_key(title):
    """Normalised track title without version/remix parentheticals: 'Lumiar (Ao Vivo)' -> 'lumiar'."""
    return norm(re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", title or "")) or norm(title)


def find_track(tracks, track):
    """Return the first track in a flattened tracklist whose title matches `track`, or None."""
    want = title_key(track)
    for t in tracks:
        if title_key(t["title"]) == want:
            return t
    for t in tracks:  # looser: one title contains the other (e.g. 'Lumiar / Outra')
        have = title_key(t["title"])
        if want and have and (want in have.split(" / ") or re.search(r"\b" + re.escape(want) + r"\b", have)):
            return t
    return None


def norm_videos(videos):
    return [{"title": v.get("title"), "url": v.get("uri")} for v in videos or []]


def best_video(videos, track, artist=None):
    """Pick the video ({title, url}) whose title names the track, preferring one that also names the artist."""
    want = title_key(track)
    if not want:
        return None
    scored = []
    for v in videos or []:
        t = norm(v.get("title"))
        if not re.search(r"\b" + re.escape(want) + r"\b", t):
            continue
        score = 2 if artist and norm(strip_suffix(artist)) in t else 1
        scored.append((score, v))
    if not scored:
        return None
    return max(scored, key=lambda s: s[0])[1]


def artist_matches(release, track, artist):
    """True if `artist` is credited on the release or on the matched track."""
    want = norm(strip_suffix(artist))
    names = [strip_suffix(a.get("name")) for a in release.get("artists") or []]
    names += (track or {}).get("artists") or []
    return any(want == norm(n) or want in norm(n) for n in names)


def norm_release(d):
    c = d.get("community") or {}
    rating = c.get("rating") or {}
    return {
        "id": d.get("id"),
        "master_id": d.get("master_id"),
        "artists": [strip_suffix(a.get("name")) for a in d.get("artists") or []],
        "title": d.get("title"),
        "year": d.get("year") or None,
        "country": d.get("country"),
        "labels": [{"name": l.get("name"), "catno": l.get("catno")} for l in d.get("labels") or []],
        "formats": [f.get("name") for f in d.get("formats") or []],
        "styles": d.get("styles") or [],
        "genres": d.get("genres") or [],
        "have": c.get("have"),
        "want": c.get("want"),
        "want_have": want_have_ratio(c.get("want"), c.get("have")),
        "rating": rating.get("average"),
        "votes": rating.get("count"),
        "tracklist": flatten_tracklist(d.get("tracklist")),
        "videos": norm_videos(d.get("videos")),
        "url": d.get("uri"),
    }


def pick_by_name(results, name):
    """Prefer an exact (normalised, suffix-free) title match; otherwise the API's first hit."""
    want = norm(name)
    for r in results:
        if norm(strip_suffix(r.get("title"))) == want:
            return r
    return results[0] if results else None


# ---------------------------------------------------------------- subcommands

def cmd_artist(args):
    res = (api("/database/search", q=args.name, type="artist", per_page=10) or {}).get("results", [])
    best = pick_by_name(res, args.name)
    if not best:
        return {"query": args.name, "artist": None, "alternatives": []}
    a = api(f"/artists/{best['id']}") or {}

    def refs(key):
        return [{"id": x.get("id"), "name": strip_suffix(x.get("name"))} for x in a.get(key) or []]

    return {
        "query": args.name,
        "artist": {
            "id": a.get("id"),
            "name": a.get("name"),
            "real_name": a.get("realname"),
            "profile": clean_profile(a.get("profile")),
            "name_variations": a.get("namevariations") or [],
            "aliases": refs("aliases"),
            "groups": refs("groups"),
            "members": refs("members"),
            "url": a.get("uri"),
        },
        "alternatives": [
            {"id": r["id"], "name": r.get("title"), "url": site_url(r.get("uri"))}
            for r in res if r["id"] != best["id"]
        ][:5],
    }


def artist_releases(artist_id, credited_as=None):
    rows = []
    for r in paged(f"/artists/{artist_id}/releases", "releases", sort="year"):
        row = {
            "id": r.get("id"),
            "type": r.get("type"),
            "title": r.get("title"),
            "artist": r.get("artist"),
            "year": r.get("year") or None,
            "role": r.get("role"),
            "label": r.get("label"),
            "format": r.get("format"),
        }
        if r.get("type") == "master":  # masters carry no label/format here; their main release does
            row["main_release"] = r.get("main_release")
        if credited_as:
            row["alias"] = credited_as
        rows.append(row)
    return rows


def cmd_releases(args):
    a = api(f"/artists/{args.artist_id}")
    if a is None:
        sys.exit(f"Discogs has no artist {args.artist_id}")
    rows = artist_releases(args.artist_id, a.get("name") if args.aliases else None)
    aliases = (a.get("aliases") or []) if args.aliases else []
    for al in aliases:
        log(f"fetching alias {al.get('name')} ({al.get('id')})")
        rows += artist_releases(al["id"], strip_suffix(al.get("name")))
    return {
        "artist": {"id": a.get("id"), "name": a.get("name")},
        "aliases_included": [{"id": al.get("id"), "name": strip_suffix(al.get("name"))} for al in aliases],
        "count": len(rows),
        "releases": rows,
    }


def resolve_label(name_or_id):
    if str(name_or_id).isdigit():
        return api(f"/labels/{name_or_id}")
    res = (api("/database/search", q=name_or_id, type="label", per_page=10) or {}).get("results", [])
    best = pick_by_name(res, name_or_id)
    return api(f"/labels/{best['id']}") if best else None


def cmd_label(args):
    lab = resolve_label(args.label)
    if lab is None:
        sys.exit(f"No Discogs label found for {args.label!r}")
    rows = []
    for r in paged(f"/labels/{lab['id']}/releases", "releases", sort="year"):
        year = r.get("year") or None
        if (args.year_from or args.year_to) and not year:
            continue
        if args.year_from and year < args.year_from or args.year_to and year > args.year_to:
            continue
        rows.append({
            "id": r.get("id"),
            "artist": strip_suffix(r.get("artist")),
            "title": (r.get("title") or "").strip(),
            "year": year,
            "catno": r.get("catno"),
            "format": r.get("format"),
        })
    notes = []
    if args.details:
        todo = rows[: args.max]
        if len(rows) > len(todo):
            notes.append(f"details fetched for the first {len(todo)} of {len(rows)} releases (--max)")
        for i, row in enumerate(todo, 1):
            if i % 10 == 0 or i == len(todo):
                log(f"  release details {i}/{len(todo)}")
            d = api(f"/releases/{row['id']}")
            if d is None:
                continue
            n = norm_release(d)
            row.update({k: n[k] for k in ("styles", "have", "want", "want_have", "rating", "votes")})
            row["url"] = n["url"]
    parent = lab.get("parent_label")
    return {
        "label": {
            "id": lab.get("id"),
            "name": lab.get("name"),
            "profile": clean_profile(lab.get("profile")),
            "parent": {"id": parent.get("id"), "name": parent.get("name")} if parent else None,
            "sublabels": [{"id": s.get("id"), "name": s.get("name")} for s in lab.get("sublabels") or []],
            "url": lab.get("uri"),
        },
        "range": {"from": args.year_from, "to": args.year_to},
        "count": len(rows),
        "releases": rows,
        "notes": notes,
    }


def parse_years(s):
    m = re.fullmatch(r"(\d{4})\s*-\s*(\d{4})", s or "")
    if not m:
        raise argparse.ArgumentTypeError("use the form 1996-1998")
    return f"{m.group(1)}-{m.group(2)}"


def cmd_search(args):
    params = {
        "style": args.style,
        "year": args.years or args.year,
        "country": args.country,
        "type": args.type,
        "sort": "want",
        "sort_order": "desc",
    }
    raw = []
    for page in range(1, args.pages + 1):
        data = api("/database/search", page=page, per_page=100, **params) or {}
        raw += data.get("results", [])
        pages = (data.get("pagination") or {}).get("pages", 1)
        log(f"  search page {page}/{min(pages, args.pages)}: {len(raw)} results so far")
        if page >= pages:
            break
    results = [norm_search_result(r) for r in raw]
    results = [r for r in results if has_styles(r, args.also_style) and r["want"] >= args.min_want]
    results = sorted(dedupe_by_master(results), key=lambda r: -r["want"])
    return {
        "query": {k: v for k, v in params.items() if v and k not in ("sort", "sort_order")}
        | {"also_style": args.also_style, "pages": args.pages, "min_want": args.min_want},
        "fetched": len(raw),
        "count": len(results),
        "results": results,
    }


def cmd_release(args):
    rid = args.id
    if args.master:
        m = api(f"/masters/{rid}")
        if m is None:
            sys.exit(f"Discogs has no master {rid}")
        rid = m["main_release"]
    d = api(f"/releases/{rid}")
    if d is None:
        sys.exit(f"Discogs has no release {rid}")
    return norm_release(d)


def cmd_verify(args):
    params = {"artist": args.artist, "track": args.track, "release_title": args.release, "year": args.year}
    res = (api("/database/search", type="release", per_page=50, **params) or {}).get("results", [])
    if not res:
        log("no hit with the track filter; retrying as a free-text query")
        q = " ".join(x for x in (args.artist, args.release or args.track) if x)
        res = (api("/database/search", q=q, type="release", per_page=50) or {}).get("results", [])

    # One candidate per master: the earliest pressing found, so year and label are the original's.
    candidates = {}
    for r in res:
        key = r.get("master_id") or ("r", r["id"])
        year = int(r["year"]) if str(r.get("year") or "").isdigit() else 9999
        if key not in candidates or year < candidates[key][0]:
            candidates[key] = (year, r)
    checked, fallback = [], None
    for _, r in list(candidates.values())[: args.candidates]:
        d = api(f"/releases/{r['id']}")
        if d is None:
            continue
        rel = norm_release(d)
        track = find_track(rel["tracklist"], args.track)
        checked.append(rel["id"])
        match = {
            "id": rel["id"],
            "master_id": rel["master_id"],
            "artists": rel["artists"],
            "title": rel["title"],
            "year": rel["year"],
            "label": rel["labels"][0]["name"] if rel["labels"] else None,
            "catno": rel["labels"][0]["catno"] if rel["labels"] else None,
            "url": rel["url"],
            "position": track["position"] if track else None,
            "track_title": track["title"] if track else None,
        }
        if track and artist_matches(d, track, args.artist):
            video = best_video(rel["videos"], args.track, args.artist)
            if video is None and rel["master_id"]:
                master = api(f"/masters/{rel['master_id']}") or {}
                video = best_video(norm_videos(master.get("videos")), args.track, args.artist)
            return {"query": params, "status": "confirmed", "release": match, "video": video, "checked": checked}
        fallback = fallback or match
    status = "release found, track not in tracklist" if fallback else "not found"
    return {"query": params, "status": status, "release": fallback, "video": None, "checked": checked}


# ---------------------------------------------------------------- CLI

def build_parser():
    p = argparse.ArgumentParser(
        description="Read-only Discogs research tool. Prints one JSON object on stdout.",
        epilog="Token: DISCOGS_TOKEN or ~/.config/discogs/token. Rate limit: ~1 request per 1.1 s.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("artist", help="best-matching artist with aliases, groups and alternatives")
    s.add_argument("name")
    s.set_defaults(func=cmd_artist)

    s = sub.add_parser("releases", help="an artist's releases (optionally including every alias)")
    s.add_argument("artist_id", type=int)
    s.add_argument("--aliases", action="store_true", help="also list each alias's releases, labelled by alias")
    s.set_defaults(func=cmd_releases)

    s = sub.add_parser("label", help="label info and its releases in a year range")
    s.add_argument("label", help="label name or numeric Discogs id")
    s.add_argument("--from", dest="year_from", type=int, metavar="YEAR")
    s.add_argument("--to", dest="year_to", type=int, metavar="YEAR")
    s.add_argument("--details", action="store_true",
                   help="fetch each release for styles, have/want and rating (one request per release)")
    s.add_argument("--max", type=int, default=150, help="most releases to fetch details for (default 150)")
    s.set_defaults(func=cmd_label)

    s = sub.add_parser("search", help="database search by style, sorted by community want")
    s.add_argument("--style", required=True, help="the one style sent to the API")
    s.add_argument("--also-style", action="append", default=[], metavar="STYLE",
                   help="extra style a result must also carry (filtered locally; repeatable)")
    yr = s.add_mutually_exclusive_group()
    yr.add_argument("--year", type=int)
    yr.add_argument("--years", type=parse_years, metavar="A-B", help="year range, e.g. 1996-1998")
    s.add_argument("--country")
    s.add_argument("--type", choices=["master", "release"], default="master")
    s.add_argument("--pages", type=int, default=1, help="pages of 100 results to fetch (default 1)")
    s.add_argument("--min-want", type=int, default=0)
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("release", help="one release: credits, styles, community stats, tracklist, videos")
    s.add_argument("id", type=int)
    s.add_argument("--master", action="store_true", help="treat ID as a master id and show its main release")
    s.set_defaults(func=cmd_release)

    s = sub.add_parser("verify", help="confirm a track exists on a release by an artist; find its video")
    s.add_argument("--artist", required=True)
    s.add_argument("--track", required=True)
    s.add_argument("--release", help="release title, to narrow the search")
    s.add_argument("--year", type=int)
    s.add_argument("--candidates", type=int, default=5,
                   help="most releases (one per master) to open while looking for the track (default 5)")
    s.set_defaults(func=cmd_verify)
    return p


def main(argv=None):
    global _token
    args = build_parser().parse_args(argv)
    _token = load_token()
    out(args.func(args))


if __name__ == "__main__":
    main()
