"""Rank records for a set. Keep single DJ adjacencies separate from corroborated picks."""
from collections import defaultdict
from functools import lru_cache
import json
import re

import discogs
import explore
from _common import CACHE
from tracklists import artist_matches, key, version_key


def identity(artist, title):
    return key(artist), version_key(title)


def recording(row):
    return identity(row.get("artist"), row.get("title"))


@lru_cache(maxsize=1)
def catalog(directory, modified):
    """Read existing release metadata locally. Never fetch the user's collection."""
    records = {}
    for path in sorted(directory.glob("*.txt")):
        try:
            raw = json.loads(path.read_text(encoding="utf8"))
            if isinstance(raw, dict) and raw.get("tracklist") and raw.get("id") and "community" in raw:
                records[raw["id"]] = discogs.norm_release(raw)
        except (OSError, ValueError, AttributeError, TypeError, KeyError):
            continue
    return records


def tracks(release):
    for row in release.get("tracklist", []):
        names = row.get("artists") or release.get("artists") or []
        if row.get("title") and names and key(names[0]) not in ("unknown", "various"):
            yield ", ".join(names), row["title"]


def contains(release, pick):
    return any(artist_matches(a, {key(pick["artist"])}) and version_key(t) == version_key(pick["title"])
               for a, t in tracks(release))


def find_release(pick, records, online):
    hits = [r for r in records.values() if contains(r, pick)]
    if hits:
        return min(hits, key=lambda r: len(r["tracklist"]))
    if online:
        try:
            rid = explore.locate_release(pick["artist"], pick["title"])
            r = explore.get_release(rid)
            if contains(r, pick):
                return r
        except (Exception, SystemExit):
            pass
    return None


def labels(r):
    return {key(discogs.strip_suffix(l.get("name"))) for l in r.get("labels", [])
            if key(l.get("name")) not in ("", "not on label", "unknown", "various")}


def styles(r):
    return set(r.get("styles") or [])


def prior_lists(lists, ratings, picks):
    """Associate a researched list with its subject, not every artist it ever mentioned."""
    excluded, artists, items = set(), defaultdict(set), []
    for group in lists:
        if group.get("example"):
            continue
        subject = key(group["seed"]["name"])
        for row in group["items"]:
            artist, title = recording(row)
            rating = (ratings.get(group["file"]+"/"+row["id"]) or {}).get("rating")
            if rating:
                excluded.add((artist, title))
                artists[artist].add(rating)
            if group["file"] == "explore":
                continue
            # The research note sometimes explicitly identifies a label or a DJ connection.
            text = " "+key(row.get("why"))+" "
            links = {i for i, pick in enumerate(picks)
                     if key(pick["artist"]) == subject or
                     (len(key(pick["artist"])) >= 5 and " "+key(pick["artist"])+" " in text)}
            items.append((row, links, group["seed"]["name"]))
    return excluded, artists, items


# These are hints in existing research, not claims about audio analysis.
FOCUS = {
    "warm": (r"\b(warm\w*|rubbery|rhodes|rounded|soft|gently|swing\w*|groov\w*|shuffle\w*|lush)\b",
             {"Deep House", "Dub Techno", "Balearic", "Downtempo"}),
    "hazy": (r"\b(hazy|dream\w*|wistful|melod\w*|tunes?|blurred|pads?|floating|atmospher\w*|bittersweet)\b",
             {"Leftfield", "Ambient", "IDM", "Experimental"}),
}


def rank(picks, views, releases, records, lists, ratings, focus=()):
    excluded, artists, prior = prior_lists(lists, ratings, picks)
    excluded.update(map(recording, picks))
    direct, by_artist, candidates = defaultdict(set), defaultdict(set), {}
    for i, view in enumerate(views):
        for row in view["finds"]:
            k = recording(row)
            if k in excluded or not all(k):
                continue
            direct[k].add(i)
            by_artist[k[0]].add(i)
            candidates.setdefault(k, dict(row))
    researched = {}
    for item, indices, name in prior:
        k = recording(item)
        if k in excluded or not all(k):
            continue
        links = item.get("links") or {}
        kind, rid = explore.parse_discogs_url(links.get("discogs"))
        release = records.get(rid, {}) if kind == "release" else {}
        if not (indices or k in direct or k[0] in by_artist or
                any(labels(release) & labels(r) for r in releases)):
            continue
        found = candidates.setdefault(k, explore.find(item["artist"], item["title"],
            release=item.get("release"), discogs=links.get("discogs")))
        if links.get("youtube_id") and links["youtube_id"] not in (links.get("youtube_blocked") or []):
            found.update(youtube_id=links["youtube_id"],video_title=links.get("youtube_title"),
                         video_start=links.get("youtube_start"))
        researched[k] = (indices, name, item.get("evidence", []), release, item.get("why") or "")

    # Search other releases on the selected records' labels. Require matching styles too.
    # Only surface a real track with a credit, never an album title as a guessed track.
    seed_labels = set().union(*(labels(r) for r in releases))
    for r in records.values():
        if r in releases or not seed_labels & labels(r) or len(r.get("artists", [])) != 1 or key(r["artists"][0])=="various":
            continue
        if not any(labels(r) & labels(seed) and len(styles(r) & styles(seed)) >= 2 for seed in releases):
            continue
        for a, t in tracks(r):
            k = identity(a, t)
            if k[0] in {key(p["artist"]) for p in picks} or k in excluded or k in candidates or not all(k) or key(t) in ("intro","outro","untitled"):
                continue
            candidates[k] = explore.find(a,t,release=r.get("title"),year=r.get("year"),
                discogs=r.get("url"),release_id=r.get("id"),have=r.get("have"))
            break

    strong, singles, loose = [], [], []
    for k, row in candidates.items():
        anchors, name, methods, release, note = researched.get(k,(set(),"",[],records.get(row.get("release_id"),{}),""))
        links = set(direct[k])
        why = []
        score = 0
        if links:
            why.append("Played beside "+", ".join(picks[i]["artist"] for i in sorted(links)))
            score += 3*len(links)
        elif k[0] in by_artist:
            related = by_artist[k[0]]
            links.update(related)
            why.append("Another track by this artist played near "+", ".join(picks[i]["artist"] for i in sorted(related)))
            score += 1
        if anchors:
            links.update(anchors)
            why.append("From the "+name+" research · "+", ".join(picks[i]["artist"] for i in sorted(anchors)))
            if note:
                row["research_note"] = note
            score += 2 + min(2,len(set(methods)))
        same_label = False
        style_hits = set()
        for i, seed in enumerate(releases):
            shared = sorted(styles(seed) & styles(release))
            label = labels(seed) & labels(release)
            if label and shared:
                same_label = True
                links.add(i)
                why.append("Same label as "+picks[i]["artist"]+" · "+", ".join(shared[:3]))
                score += 4
            elif len(shared) >= 2:
                links.add(i)
                why.append("Shares "+", ".join(shared[:3])+" with "+picks[i]["artist"])
                score += 2
            if shared:
                style_hits.update(shared)
        if artists[k[0]] & {"no","knew_no"} and not artists[k[0]] & {"love","like","knew_like"}:
            continue
        if not links:
            continue
        for preference in focus:
            terms, tags = FOCUS[preference]
            if re.search(terms, note, re.I):
                score += 4
            if tags & styles(release):
                score += 2
        item = {"track":row, "via":sorted(links), "why":why}
        score += len(style_hits) + (2 if "love" in artists[k[0]] else 0)
        if len(links)>=2:
            strong.append((score,item))
        elif same_label or (anchors and (direct[k] or k[0] in by_artist or len(set(methods))>=2)):
            singles.append((score,item))
        elif direct[k]:
            loose.append((score,item))

    seen=set()
    def top(rows, cap):
        out,counts=[],defaultdict(int)
        for _, result in sorted(rows,key=lambda pair:-pair[0]):
            artist=key(result["track"]["artist"])
            if artist in seen or min(counts[i] for i in result["via"])>=cap:
                continue
            seen.add(artist)
            for i in result["via"]:
                counts[i]+=1
            out.append(result)
        return out[:12]
    return {"shared":top(strong,6), "related":top(singles,3), "neighbours":[r for _,r in loose]}


def search(picks, lists, ratings, online=True, focus=None):
    focus = list(FOCUS) if focus is None else focus
    if not isinstance(focus,list) or len(focus)>2 or any(not isinstance(f,str) or f not in FOCUS for f in focus):
        raise ValueError("Unknown search preference")
    if not isinstance(picks,list) or not 1<=len(picks)<=4:
        raise ValueError("Select one to four tracks")
    for pick in picks:
        if not isinstance(pick,dict) or any(not isinstance(pick.get(field),str) or
                not 0<len(pick[field].strip())<=500 for field in ("artist","title")):
            raise ValueError("Supply an artist and title for each track")
    if len(set(map(recording,picks)))!=len(picks):
        raise ValueError("Select different tracks")
    directory = CACHE / "discogs"
    records = catalog(directory, directory.stat().st_mtime_ns) if directory.exists() else {}
    views, releases, coverage = [], [], []
    for pick in picks:
        try:
            view=explore.sets(pick["artist"],pick["title"],exact=True)
        except (ValueError, KeyError, OSError, explore.Unavailable):
            view={"finds":[], "matches":0, "incomplete":True}
        release=find_release(pick,records,online and explore.discogs_ready()) or {}
        coverage.append(dict(matches=view["matches"],incomplete=view["incomplete"],
                             release=release.get("title"), styles=sorted(styles(release))))
        releases.append(release)
        views.append(view)
    return dict(coverage=coverage,**rank(picks,views,releases,records,lists,ratings,focus))
