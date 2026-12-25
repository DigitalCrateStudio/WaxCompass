#!/usr/bin/env python3
"""Find a playable YouTube video for each recommendation.

For every item in data/recs/*.json with no links.youtube_id, try several searches
(the item's "play" query, artist and title, the release, any alternative spelling
in the title) plus the videos listed on its Discogs release. Each result is scored
on title, artist, named version and, when Discogs gives one, track length.

  - A confident match is saved as links.youtube_id.
  - Anything less is saved as links.youtube_maybe, a short list the listening page
    offers as "could be one of these", so the user can settle it by ear.

It prints each match: read the titles afterwards, since a confident match can still
be wrong. Fix one with a more specific "play" query and --only ID, or --clear ID.

Run:  python3 scripts/resolve_youtube.py [SEED ...] [--force] [--only ID ...] [--clear ID ...]
      python3 scripts/resolve_youtube.py [SEED ...] --gaps     also retry skipped items and
                                                               replace deleted or blocked videos
"""
import argparse
import json
import re
import urllib.error
import urllib.parse

import discogs
from _common import BROWSER_UA, RECS, fetch, log
from tracklists import key

KEYS = ("youtube_id", "youtube_title", "youtube_length", "youtube_start", "youtube_maybe", "youtube_skip")
MAX_MAYBE = 6
SURE = 6
# Words in "(…)" that don't tell one version from another.
WEAK = {"mix", "the", "version", "remix", "original", "feat", "ft", "featuring", "start", "with", "album", "a", "of", "and"}


# ---------------------------------------------------------------- YouTube search

def parse_videos(html):
    """Return [{id, title, length, channel}] from a YouTube search results page."""
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S)
    if not m:
        return []
    found = []

    def walk(o):
        if isinstance(o, dict):
            v = o.get("videoRenderer")
            if v and "videoId" in v:
                found.append({
                    "id": v["videoId"],
                    "title": "".join(r.get("text", "") for r in v.get("title", {}).get("runs", [])),
                    "length": v.get("lengthText", {}).get("simpleText", ""),
                    "channel": "".join(r.get("text", "") for r in (v.get("ownerText") or {}).get("runs", []))})
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(json.loads(m.group(1)))
    return found


def parse_results(html):
    """Return [(video_id, title, length)] from a YouTube search results page."""
    return [(v["id"], v["title"], v["length"]) for v in parse_videos(html)]


def search_all(query):
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query)
    return parse_videos(fetch(url, source="youtube", ttl_days=7, min_interval=1.5,
                              headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"}))


def search(query):
    """First result as (video_id, title, length), or None."""
    r = search_all(query)
    return (r[0]["id"], r[0]["title"], r[0]["length"]) if r else None


def oembed(video_id):
    url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(
        "https://www.youtube.com/watch?v=" + video_id, safe="")
    return fetch(url, source="youtube-oembed", ttl_days=1, min_interval=0.3, retries=0, timeout=8)


def title_of(video_id):
    try:
        return json.loads(oembed(video_id)).get("title")
    except (OSError, ValueError):
        return None


def embeddable(video_id):
    """False if YouTube says the video is gone or refuses to play on other sites, None if unknown.
    A region or label block does not show up here; the page catches those when it plays."""
    try:
        oembed(video_id)
        return True
    except urllib.error.HTTPError as e:
        return False if e.code in (400, 401, 403, 404) else None
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- matching

def seconds(s):
    """'1:02:03' -> 3723, or None."""
    if not re.fullmatch(r"\d+(:\d\d){1,2}", s or ""):
        return None
    n = 0
    for p in s.split(":"):
        n = n * 60 + int(p)
    return n


def names_of(title):
    """The ways a title may be written: without its parentheses, and each one's contents
    when that could be a translation ("黄金の湯気 (Ougon No Yuge)")."""
    base = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", title or "")
    names = [key(base)] if key(base) else [key(title)]
    if re.search(r"[^\x00-\u024f]", title or ""):
        names += [key(p) for p in re.findall(r"[\(\[]([^\)\]]+)[\)\]]", title)]
    m = re.search(r"\(start with (.+?)\)", title or "", re.I)
    if m:
        names.insert(0, key(m.group(1)))
    return [n for n in dict.fromkeys(names) if n]


def version_words(title):
    inside = " ".join(p for p in re.findall(r"[\(\[]([^\)\]]*)[\)\]]", title or "") if not p.lower().startswith("start with"))
    return [w for w in key(inside).split() if w not in WEAK]


def contains(text, name):
    return bool(name) and (" " + name + " ") in (" " + text + " ") or (
        bool(re.search(r"[^\x00-\u024f]", name)) and name.replace(" ", "") in text.replace(" ", ""))


def score(video, artist, title, duration=None, album=None):
    """How well a video fits. SURE or more is good enough to save without asking."""
    vt = key(video.get("title"))
    channel = key(re.sub(r" - Topic$", "", video.get("channel") or ""))
    who = [key(discogs.strip_suffix(a)) for a in re.split(r"\s*(?:,|&|\bfeat\.?|\bwith\b|\bvs\.?|\bpresents\b|\bx\b|\()\s*", artist or "", flags=re.I)]
    who = [w.strip(" )") for w in who if w.strip(" )")]
    by_artist = any(contains(vt, w) or contains(channel, w) for w in who)
    if not any(contains(vt, n) for n in names_of(title)):
        # An upload of the whole record is worth offering, never worth assuming.
        whole = album and key(album) not in who and contains(vt, key(album))
        return 2 if whole and by_artist and (seconds(video.get("length")) or 0) > 600 else 0
    s = 6 if by_artist else 3
    words = version_words(title)
    if words and not re.search(r"[^\x00-\u024f]", title):
        hit = sum(w in vt.split() for w in words) / len(words)
        s += 2 if hit >= 0.5 else -3
    length = seconds(video.get("length"))
    if length and duration:
        gap = abs(length - duration)
        s += 2 if gap <= 6 else 0 if gap <= 45 else -2
    elif length and (length < 75 or length > 1500):
        s -= 1
    return max(s, 0)


def queries(artist, title, play=None, release=None):
    """Searches to try, most specific first."""
    a = re.sub(r"\s*\(.*?\)", "", artist or "").strip()
    if key(a) in ("", "various"):
        a = ""
    base = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", title or "").strip()
    album = (release or "").split(",")[0].strip()
    qs = [play, f"{a} {title}", f"{a} {base}", f"{a} {album}" if album else None]
    qs += [f"{a} {p}" for p in re.findall(r"[\(\[]([^\)\]]+)[\)\]]", title or "") if re.search(r"[^\x00-\u024f]", title)]
    seen, out = set(), []
    for q in qs:
        q = re.sub(r"[()\[\]\"]", " ", q or "")
        q = " ".join(q.split())
        if q and key(q) not in seen:
            seen.add(key(q))
            out.append(q)
    return out


def place_in_record(tracks, title):
    """(track length, seconds before it, record length) from a Discogs tracklist; None where unknown."""
    want, words = set(names_of(title)), version_words(title)
    # Take the length of this version, not of another mix on the same record.
    hits = [i for i, t in enumerate(tracks) if set(names_of(t["title"])) & want]
    if not hits:
        return None, None, None
    i = max(hits, key=lambda i: sum(w in key(tracks[i]["title"]).split() for w in words))
    lengths = [seconds(t.get("duration")) for t in tracks]
    known = all(lengths)
    return lengths[i], sum(lengths[:i]) if known else None, sum(lengths) if known else None


def start_in(video_length, before, total):
    """Where a track begins in an upload of the whole record, if the upload is as long as the record."""
    n = seconds(video_length)
    if n is None or before is None or n < 600 or abs(n - total) > max(20, total * 0.04):
        return None
    return before


def from_discogs(url, artist, title):
    """(videos, (track length, seconds before it, record length)) from the pick's Discogs release."""
    import explore
    if not url or not explore.discogs_ready():
        return [], (None, None, None)
    try:
        r = explore.get_release(url)
    except (explore.Unavailable, OSError, ValueError, KeyError) as e:
        log(f"  ! Discogs: {e}")
        return [], (None, None, None)
    videos = [{"id": explore.youtube_id(v["url"]), "title": v["title"], "length": "", "channel": artist}
              for v in r.get("videos") or [] if explore.youtube_id(v.get("url"))]
    return videos, place_in_record(r.get("tracklist") or [], title)


def candidates(artist, title, play=None, release=None, discogs_url=None, exclude=()):
    """Ranked videos for a pick: [{id, title, length, channel, score, sure}]."""
    videos, (duration, before, total) = from_discogs(discogs_url, artist, title)
    found = {}
    errors = []

    def take(rows):
        for v in rows:
            if v["id"] in exclude:
                continue
            s = score(v, artist, title, duration, (release or "").split(",")[0].strip())
            old = found.get(v["id"])
            if old:  # listed on Discogs and found by search: YouTube has the current title and the length
                old.update(title=v["title"], length=v["length"] or old["length"], channel=v["channel"], score=s)
            else:
                found[v["id"]] = dict(v, score=s, sure=False)

    take(videos)
    for q in queries(artist, title, play, release):
        if any(v["score"] >= SURE + 2 and v["length"] for v in found.values()):
            break
        try:
            take(search_all(q)[:12])
        except Exception as e:  # noqa: BLE001 - one failed search shouldn't lose the rest
            errors.append(str(e))
            log(f"  ! {q}: {e}")
    if errors and not found:
        raise OSError(errors[0])
    rows = sorted((v for v in found.values() if v["score"] > 0), key=lambda v: -v["score"])
    for v in rows:
        v["sure"] = v["score"] >= SURE
        start = start_in(v["length"], before, total)
        if start:
            v["start"] = start
    return rows


def brief(v):
    return {k: v[k] for k in ("id", "title", "length", "channel", "start") if v.get(k)}


def for_item(it, exclude=()):
    return candidates(it["artist"], it["title"], it.get("play"), it.get("release"),
                      (it.get("links") or {}).get("discogs"), exclude)


# ---------------------------------------------------------------- command line

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("seeds", nargs="*", help="seed files to process (default: all)")
    ap.add_argument("--force", action="store_true", help="replace videos that are already set")
    ap.add_argument("--only", nargs="+", default=[], metavar="ID", help="only these item ids (implies --force)")
    ap.add_argument("--clear", nargs="+", default=[], metavar="ID", help="remove the video from these item ids")
    ap.add_argument("--gaps", action="store_true",
                    help="retry items with no video, and replace videos that are deleted or not embeddable")
    a = ap.parse_args()
    files = [RECS / f"{s}.json" for s in a.seeds] or sorted(RECS.glob("*.json"))
    for p in files:
        d = json.loads(p.read_text(encoding="utf-8"))
        changed = maybe = 0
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
            dead = ()
            if not (a.force or a.only):
                if links.get("youtube_id"):
                    if not a.gaps or embeddable(links["youtube_id"]) is not False:
                        continue
                    dead = (links["youtube_id"],)
                elif links.get("youtube_skip") and not a.gaps:
                    continue
            try:
                rows = [v for v in for_item(it, exclude=dead) if embeddable(v["id"]) is not False][:MAX_MAYBE] \
                    if a.gaps else for_item(it, exclude=dead)[:MAX_MAYBE]
            except OSError as e:  # keep what is there and carry on
                log(f"  ! {it['id']}: {e}")
                continue
            for k in KEYS:
                links.pop(k, None)
            if rows and rows[0]["sure"]:
                best = rows[0]
                links["youtube_id"], links["youtube_title"] = best["id"], best["title"]
                if best["length"]:
                    links["youtube_length"] = best["length"]
                if best.get("start"):
                    links["youtube_start"] = best["start"]
                changed += 1
                print(f"  {it['id']}: {it['artist']} - {it['title']} -> {best['title']} [{best['length']}]")
            else:
                links["youtube_skip"] = True
                if rows:
                    links["youtube_maybe"] = [brief(v) for v in rows]
                    maybe += 1
                print(f"  {it['id']}: no sure match; {len(rows)} to choose from"
                      + "".join(f"\n      ? {v['title']} | {v['channel']} [{v['length']}]" for v in rows))
        p.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{p.name}: {changed} updated, {maybe} to choose by ear")


if __name__ == "__main__":
    main()
