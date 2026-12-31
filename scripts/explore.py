#!/usr/bin/env python3
"""Live neighbourhood lookups for the listening page's Explore panel and Following tab.

Each lookup returns one "view": a heading, some links and a list of "finds"
(tracks or records to audition). All requests are read-only GETs through the
cached, throttled fetch in _common, so exploring the same place twice is instant.

Views:
  record  RELEASE_ID          every track on a Discogs release (other versions, B-sides)
  artist  RELEASE_ID | NAME   the artist's (and aliases') records, most wanted first
  label   RELEASE_ID | NAME   the label's records, most wanted first
  sets    ARTIST TITLE        NTS and MixesDB sets that played the track, with what came either side
  host    NTS_SHOW_SLUG       a radio show's latest episodes, full tracklists
  newest  LABEL_NAME          a label's newest records

Examples:
  python3 scripts/explore.py record 224939
  python3 scripts/explore.py sets "Distance" "Sentiment"
  python3 scripts/explore.py host mai-linh
"""
import argparse
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discogs  # noqa: E402
from _common import fetch_json, log, out  # noqa: E402
from tracklists import Seed, key, version_matches  # noqa: E402

NTS = "https://www.nts.live/api/v2"
RELEASE_URL = re.compile(r"discogs\.com/(?:[a-z]{2}/)?(release|master)/(\d+)")
YOUTUBE_ID = re.compile(r"(?:v=|youtu\.be/)([\w-]{11})")
SET_WINDOW = 2
MAX_SETS = 12          # per source; keeps a live lookup under about a minute
HOST_EPISODES = 3


class Unavailable(Exception):
    """A lookup cannot run (no Discogs token, nothing found); the message is shown to the user."""


# ---------------------------------------------------------------- helpers

def discogs_ready():
    if discogs._token:
        return True
    import os
    tok = os.environ.get("DISCOGS_TOKEN", "").strip()
    if not tok and discogs.TOKEN_FILE.exists():
        tok = discogs.TOKEN_FILE.read_text(encoding="utf-8").strip()
    if tok:
        discogs._token = tok
    return bool(tok)


def need_discogs():
    if not discogs_ready():
        raise Unavailable("This needs a Discogs token. See the README, section \"Discogs token\".")


def api(path, **params):
    """discogs.api, turning its sys.exit on a bad token into a message."""
    try:
        return discogs.api(path, **params)
    except SystemExit as e:
        raise Unavailable(str(e)) from None


def parse_discogs_url(url):
    """'https://www.discogs.com/release/224939-Distance-Sentiment' -> ('release', 224939)."""
    m = RELEASE_URL.search(url or "")
    return (m.group(1), int(m.group(2))) if m else (None, None)


def youtube_id(url):
    m = YOUTUBE_ID.search(url or "")
    return m.group(1) if m else None


def base_title(title):
    """Track title without version parentheticals or 'start with' hints."""
    t = re.sub(r"\(start with[^)]*\)", "", title or "", flags=re.I)
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", t).strip() or (title or "").strip()


def find(artist, title, **kw):
    """One find. Optional keys: release, year, label, catno, have, want, rating, votes,
    discogs, release_id, youtube_id, video_title, context, styles."""
    f = {"artist": artist or "", "title": title or "", "play": f"{artist} {title}".strip()}
    f.update({k: v for k, v in kw.items() if v not in (None, "", [])})
    return f


def match_video(videos, title, artist=None):
    """Like discogs.best_video, but a video naming the track's version ("Xtra Mix")
    beats one that only names the track."""
    base = discogs.title_key(title)
    if not base:
        return None
    version = [w for w in key(" ".join(re.findall(r"[\(\[]([^\)\]]*)[\)\]]", title or ""))).split()
               if w not in ("mix", "the", "version", "remix", "original")]
    best, best_score = None, 0
    for v in videos or []:
        vt = discogs.norm(v.get("title"))
        if not re.search(r"\b" + re.escape(base) + r"\b", vt):
            continue
        score = 1 + (artist and discogs.norm(discogs.strip_suffix(artist)) in vt or 0)
        if version:
            score += 3 * sum(w in vt.split() for w in version) / len(version)
        elif "(" not in (v.get("title") or "") or "original" in vt:
            score += 1
        if score > best_score:
            best, best_score = v, score
    return best


def release_finds(r, context=None):
    """A find per track of a normalised release, with a matching video where Discogs lists one."""
    label = (r.get("labels") or [{}])[0]
    main_artist = ", ".join(r.get("artists") or [])
    finds = []
    for t in r.get("tracklist") or []:
        artist = ", ".join(t.get("artists") or []) or main_artist
        v = match_video(r.get("videos"), t["title"], artist)
        finds.append(find(
            artist, t["title"], release=r.get("title"), year=r.get("year"), label=label.get("name"),
            catno=label.get("catno"), have=r.get("have"), want=r.get("want"), rating=r.get("rating"),
            votes=r.get("votes"), discogs=r.get("url"), release_id=r.get("id"),
            youtube_id=youtube_id(v["url"]) if v else None, video_title=v["title"] if v else None,
            context=" · ".join(x for x in (t.get("position"), t.get("duration"), context) if x),
            styles=r.get("styles")))
    return finds


def record_finds(results, context_fn=None):
    """Finds for Discogs search results (one per record, not per track)."""
    finds = []
    for r in results:
        artist, _, title = (r.get("title") or "").partition(" - ")
        finds.append(find(
            discogs.strip_suffix(artist), title or r.get("title"), release=title or r.get("title"),
            year=r.get("year"), label=r.get("label"), catno=r.get("catno"), have=r.get("have"),
            want=r.get("want"), discogs=r.get("url"), release_id=r.get("id"), styles=r.get("styles"),
            context=context_fn(r) if context_fn else None, record=True))
    return finds


def listing_finds(rows, limit, context_fn=None):
    """Finds for /artists/{id}/releases or /labels/{id}/releases rows, most wanted first.
    Rows carry stats.community (in_wantlist, in_collection); stats.user is ignored.
    Repeated pressings of one title (promos, test pressings) are merged."""
    best = {}
    for r in rows:
        c = (r.get("stats") or {}).get("community") or {}
        have, want = c.get("in_collection") or 0, c.get("in_wantlist") or 0
        artist_name = discogs.strip_suffix(r.get("artist"))
        k = r.get("main_release") and ("m", r["id"]) or (key(artist_name), key(r.get("title")))
        if k in best and best[k]["want"] >= want:
            continue
        rid = r.get("main_release") if r.get("type") == "master" else r.get("id")
        best[k] = {"artist": artist_name, "title": (r.get("title") or "").strip(), "year": r.get("year") or None,
                   "label": r.get("label"), "catno": r.get("catno"), "format": r.get("format"),
                   "role": r.get("role"), "have": have, "want": want, "id": rid,
                   "_ctx": context_fn(r) if context_fn else None}
    rows = sorted(best.values(), key=lambda r: -r["want"])[:limit]
    return [find(r["artist"], r["title"], release=r["title"], year=r["year"], label=r["label"],
                 catno=r["catno"], have=r["have"], want=r["want"], release_id=r["id"],
                 discogs=f"https://www.discogs.com/release/{r['id']}" if r["id"] else None,
                 context=r["_ctx"], record=True) for r in rows]


def search_records(limit=30, **params):
    data = api("/database/search", type="release", sort="want", sort_order="desc", per_page=100, **params) or {}
    rows = [discogs.norm_search_result(r) for r in data.get("results", [])]
    return sorted(discogs.dedupe_by_master(rows), key=lambda r: -r["want"])[:limit]


def get_release(rid):
    need_discogs()
    kind = "release"
    if isinstance(rid, str):
        kind, rid = parse_discogs_url(rid)
        if not rid:
            raise Unavailable("No Discogs link on this pick.")
    if kind == "master":
        m = api(f"/masters/{rid}")
        if not m:
            raise Unavailable(f"Discogs has no master {rid}.")
        rid = m["main_release"]
    d = api(f"/releases/{rid}")
    if not d:
        raise Unavailable(f"Discogs has no release {rid}.")
    n = discogs.norm_release(d)
    n["artist_refs"] = [{"id": a.get("id"), "name": discogs.strip_suffix(a.get("name"))}
                        for a in d.get("artists") or []]
    n["label_refs"] = [{"id": l.get("id"), "name": discogs.strip_suffix(l.get("name"))}
                       for l in d.get("labels") or []]
    n["raw_videos"] = d.get("videos") or []
    return n


def locate_release(artist, title):
    """Find a release for a pick that has no Discogs link."""
    need_discogs()
    data = api("/database/search", artist=artist, track=base_title(title), type="release", per_page=10) or {}
    res = data.get("results") or []
    if not res:
        data = api("/database/search", q=f"{artist} {base_title(title)}", type="release", per_page=10) or {}
        res = data.get("results") or []
    if not res:
        raise Unavailable(f"Couldn't find \"{artist} – {title}\" on Discogs.")
    return res[0]["id"]


def view(title, finds, subtitle=None, links=None, notes=None, follow=None, groups=None):
    v = {"title": title, "finds": finds}
    if subtitle:
        v["subtitle"] = subtitle
    if links:
        v["links"] = links
    if notes:
        v["notes"] = notes
    if follow:
        v["follow"] = follow
    if groups:
        v["groups"] = groups
    return v


# ---------------------------------------------------------------- views

def record(release):
    r = get_release(release)
    label = (r.get("labels") or [{}])[0]
    sub = " · ".join(str(x) for x in (", ".join(r["artists"]), r.get("year"), label.get("name"),
                                       label.get("catno")) if x)
    counts = f"{r.get('have') or 0} own, {r.get('want') or 0} want"
    if r.get("rating"):
        counts += f", rated {r['rating']:.2f} by {r.get('votes')}"
    return view(f"Same record: {r.get('title')}", release_finds(r), subtitle=f"{sub} · {counts}",
                links=[{"label": "Discogs", "url": r.get("url")}],
                follow={"type": "label", "name": label.get("name")} if label.get("name") else None)


def artist(release=None, name=None):
    need_discogs()
    refs = []
    if release:
        r = get_release(release)
        refs = [a for a in r["artist_refs"] if a.get("id") and key(a["name"]) not in ("various",)]
    elif name:
        res = (api("/database/search", q=name, type="artist", per_page=5) or {}).get("results", [])
        best = discogs.pick_by_name(res, name)
        if best:
            refs = [{"id": best["id"], "name": discogs.strip_suffix(best.get("title"))}]
    if not refs:
        raise Unavailable("Couldn't identify the artist on Discogs.")
    groups, finds, seen = [], [], set()
    for ref in refs[:2]:
        a = api(f"/artists/{ref['id']}") or {}
        people = [ref] + [{"id": x.get("id"), "name": discogs.strip_suffix(x.get("name"))}
                          for x in (a.get("aliases") or []) + (a.get("groups") or [])][:5]
        for p in people:
            if not p.get("id") or p["id"] in seen:
                continue
            seen.add(p["id"])
            rows = discogs.paged(f"/artists/{p['id']}/releases", "releases", max_pages=2, sort="year")
            rows = [r for r in rows if r.get("role") in ("Main", "Remix", "TrackAppearance", None)]
            ctx = (lambda r, n=p["name"]: f"as {n}" if n != ref["name"] else
                   (r.get("role") if r.get("role") not in ("Main", None) else None))
            fs = listing_finds(rows, 15, ctx)
            if fs:
                groups.append({"name": p["name"], "count": len(fs)})
                finds += fs
    names = [g["name"] for g in groups]
    sub = "Records on Discogs, most wanted first"
    if len(names) > 1:
        sub += ". Also as: " + ", ".join(names[1:])
    return view(f"Artist: {refs[0]['name']}", finds, subtitle=sub,
                links=[{"label": "Discogs", "url": f"https://www.discogs.com/artist/{refs[0]['id']}"}],
                groups=groups)


def label(release=None, name=None):
    need_discogs()
    lab = None
    if release:
        r = get_release(release)
        ref = (r.get("label_refs") or [{}])[0]
        lab = api(f"/labels/{ref['id']}") if ref.get("id") else None
    elif name:
        lab = api(f"/labels/{name}") if str(name).isdigit() else discogs.resolve_label(name)
    if not lab:
        raise Unavailable("Couldn't find the label on Discogs.")
    rows = discogs.paged(f"/labels/{lab['id']}/releases", "releases", max_pages=3)
    finds = listing_finds(rows, 40)
    profile = discogs.clean_profile(lab.get("profile"), 300)
    lname = discogs.strip_suffix(lab.get("name"))
    return view(f"Label: {lname}", finds,
                subtitle=(profile + " · " if profile else "") + f"{len(rows)} releases; most wanted first",
                links=[{"label": "Discogs", "url": lab.get("uri")}],
                follow={"type": "label", "name": lname, "discogs_id": lab.get("id")})


def newest(name):
    need_discogs()
    lab = api(f"/labels/{name}") if str(name).isdigit() else discogs.resolve_label(name)
    if not lab:
        raise Unavailable(f"No Discogs label called {name!r}.")
    data = api(f"/labels/{lab['id']}/releases", sort="year", sort_order="desc", per_page=25) or {}
    finds = listing_finds(data.get("releases", []), 25, lambda r: r.get("format"))
    finds.sort(key=lambda f: -(f.get("year") or 0))
    return view(f"Newest on {lab.get('name')}", finds, subtitle="Latest releases on Discogs",
                links=[{"label": "Discogs", "url": lab.get("uri")}])


def sets(artist_name, title, exact=False):
    import mixesdb
    import nts
    seed = Seed(artist_name, track=base_title(title))
    notes, lists = [], []
    eps = nts.search_episodes(seed, notes) or {}
    ordered = sorted(eps.items(), key=lambda x: x[1][0] or "", reverse=True)[:MAX_SETS]
    got, _ = nts.fetch_tracklists(ordered, notes)
    lists += got
    titles = mixesdb.search_pages(seed, MAX_SETS, notes) or []
    got, _ = mixesdb.fetch_tracklists(titles, notes)
    lists += got
    finds, hosts, matched = [], {}, set()
    broadcasts = set()
    for tl in lists:
        tracks = tl["tracks"]
        for i, t in enumerate(tracks):
            if not seed.matches(t["artist"], t["title"]):
                continue
            if exact and not version_matches(t["title"], title):
                continue
            if exact and tl.get("date"):
                # Different sites can describe the same broadcast with different host names.
                window = tuple(key(n["title"]) for n in tracks[max(0, i-2):i+3])
                signature = (tl["date"], window)
                if len(window) >= 4 and signature in broadcasts:
                    break
                broadcasts.add(signature)
            matched.add(tl["url"])
            hosts.setdefault(tl["host"], tl.get("host_url"))
            for j in range(max(0, i - SET_WINDOW), min(len(tracks), i + SET_WINDOW + 1)):
                n = tracks[j]
                if j == i or seed.by_seed_artist(n["artist"]) or key(n["artist"]) in ("", "unknown", "id"):
                    continue
                where = f"{abs(j - i)} {'before' if j < i else 'after'}" if abs(j - i) > 1 else \
                    ("right before" if j < i else "right after")
                finds.append(find(n["artist"], n["title"], context=f"{where}, {tl['host']}"
                                  + (f" ({tl['date']})" if tl.get("date") else ""),
                                  set_url=tl["url"], host=tl["host"], host_url=tl.get("host_url")))
            break
    # Tracks heard in more than one set first, then in set order.
    counts = {}
    for f in finds:
        counts[(key(f["artist"]), key(f["title"]))] = counts.get((key(f["artist"]), key(f["title"])), 0) + 1
    merged, seen = [], {}
    for f in finds:
        k = (key(f["artist"]), key(f["title"]))
        if k in seen:
            seen[k]["context"] += "; " + f["context"]
            continue
        f["sets"] = counts[k]
        seen[k] = f
        merged.append(f)
    merged.sort(key=lambda f: -f["sets"])
    host_list = [{"name": h, "url": u, "nts": nts_slug(u)} for h, u in hosts.items()]
    sub = f"{len(matched)} matching sets on NTS and MixesDB" if matched else "No matching sets found"
    result = view(f"DJ sets: {artist_name} – {title}", merged, subtitle=sub,
                notes=[n for n in notes if not n.startswith("seed not found")][:5], groups=host_list)
    result["matches"] = len(matched)
    result["incomplete"] = any("failed" in n or "skipped" in n for n in notes)
    return result


def nts_slug(url):
    m = re.search(r"nts\.live/shows/([^/?#]+)", url or "")
    return m.group(1) if m else None


def host(slug):
    q = urllib.parse.quote(slug)
    show = fetch_json(f"{NTS}/shows/{q}", source="nts", ttl_days=1)
    eps = fetch_json(f"{NTS}/shows/{q}/episodes?limit={HOST_EPISODES}&offset=0", source="nts", ttl_days=1)
    finds, groups = [], []
    for e in eps.get("results", [])[:HOST_EPISODES]:
        alias, date = e.get("episode_alias"), (e.get("broadcast") or "")[:10]
        url = f"https://www.nts.live/shows/{slug}/episodes/{alias}"
        try:
            rows = fetch_json(f"{NTS}/shows/{q}/episodes/{urllib.parse.quote(alias)}/tracklist",
                              source="nts")["results"]
        except Exception as ex:  # noqa: BLE001
            log(f"tracklist failed {url}: {ex}")
            continue
        groups.append({"name": f"{e.get('name')} ({date})", "url": url, "count": len(rows)})
        for i, r in enumerate(rows, 1):
            finds.append(find(r.get("artist"), r.get("title"), context=f"#{i}, {date}", set_url=url))
    return view(f"Latest from {show.get('name') or slug}", finds,
                subtitle=discogs.clean_profile(show.get("description"), 240),
                links=[{"label": "NTS", "url": f"https://www.nts.live/shows/{slug}"}], groups=groups)


# ---------------------------------------------------------------- dispatch

def run(kind, **p):
    """Run one view by name; the server calls this with the page's request body."""
    rid = p.get("release_id") or p.get("discogs")
    if kind in ("record", "artist", "label") and not rid and p.get("artist") and p.get("title") \
            and not p.get("name"):
        rid = locate_release(p["artist"], p["title"])
    if kind == "record":
        return record(rid)
    if kind == "artist":
        return artist(release=rid, name=p.get("name"))
    if kind == "label":
        return label(release=None if p.get("name") else rid, name=p.get("name"))
    if kind == "sets":
        return sets(p["artist"], p["title"])
    if kind == "host":
        return host(p["slug"])
    if kind == "newest":
        return newest(p["name"])
    raise Unavailable(f"unknown view {kind!r}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("kind", choices=["record", "artist", "label", "sets", "host", "newest"])
    ap.add_argument("args", nargs="+")
    a = ap.parse_args()
    x = a.args
    try:
        if a.kind in ("record",):
            v = record(int(x[0]) if x[0].isdigit() else x[0])
        elif a.kind in ("artist", "label"):
            fn = artist if a.kind == "artist" else label
            v = fn(release=int(x[0])) if x[0].isdigit() else fn(name=" ".join(x))
        elif a.kind == "sets":
            v = sets(x[0], " ".join(x[1:]))
        elif a.kind == "host":
            v = host(x[0])
        else:
            v = newest(" ".join(x))
    except Unavailable as e:
        sys.exit(str(e))
    out(v)


if __name__ == "__main__":
    main()
