#!/usr/bin/env python3
"""Check recommendation lists and summarise listening feedback.

  python3 scripts/recs.py validate [SEED ...]   check data/recs/*.json against the schema
  python3 scripts/recs.py list                  seeds, item counts, how many are rated
  python3 scripts/recs.py feedback [--seed S]   ratings broken down by research method and tier,
                                                plus every rated item with its note (JSON)
  python3 scripts/recs.py library               the tracks you loved or liked, as a Markdown list
  python3 scripts/recs.py context               steering, open queue requests and follows (JSON)
  python3 scripts/recs.py requests [--all]      the dig-from-here queue
  python3 scripts/recs.py requests --done ID --result "one line"   mark a request done

"feedback" is what Claude reads at the start of a session to learn which research
methods found the picks you loved and which produced misses.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime

from _common import CRATE, EXAMPLES, FOLLOWS, RATINGS, RECS, REQUESTS, STEERING, out

RATING_VALUES = ("love", "like", "close", "no", "knew_like", "knew_no")
POSITIVE = {"love", "like", "knew_like"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
LINK_KEYS = {"youtube_id", "youtube_title", "youtube_length", "youtube_skip", "youtube_maybe",
             "youtube_start", "youtube_blocked", "bandcamp", "discogs", "url", "url_label"}


def validate(d):
    """Return a list of problems with one recommendation list (empty if valid)."""
    errs = []
    seed = d.get("seed")
    if not isinstance(seed, dict) or not seed.get("name"):
        errs.append("seed.name is missing")
    tiers = d.get("tiers")
    if not isinstance(tiers, list) or not tiers:
        return errs + ["tiers must be a non-empty list"]
    tier_ids = set()
    for t in tiers:
        if not isinstance(t, dict) or not t.get("id") or not t.get("name"):
            errs.append(f"tier needs id and name: {t!r}")
        else:
            tier_ids.add(t["id"])
    items = d.get("items")
    if not isinstance(items, list) or not items:
        return errs + ["items must be a non-empty list"]
    seen = set()
    for i, it in enumerate(items):
        iid = it.get("id") if isinstance(it, dict) else None
        where = f"item {iid or i}"
        if not isinstance(it, dict):
            errs.append(f"{where}: not an object")
            continue
        if not iid or not ID_RE.match(str(iid)):
            errs.append(f"{where}: id must be lowercase letters, digits and hyphens")
        elif iid in seen:
            errs.append(f"{where}: duplicate id")
        seen.add(iid)
        for k in ("artist", "title", "why"):
            if not isinstance(it.get(k), str) or not it[k].strip():
                errs.append(f"{where}: {k} is missing")
        if it.get("tier") not in tier_ids:
            errs.append(f"{where}: tier {it.get('tier')!r} is not defined in tiers")
        ev = it.get("evidence")
        if not isinstance(ev, list) or not ev or not all(isinstance(e, str) for e in ev):
            errs.append(f"{where}: evidence must be a non-empty list of method names")
        links = it.get("links", {})
        if not isinstance(links, dict):
            errs.append(f"{where}: links must be an object")
        else:
            for k, v in links.items():
                if k not in LINK_KEYS:
                    errs.append(f"{where}: unknown link key {k!r}")
                elif k in ("bandcamp", "discogs", "url") and not str(v).startswith("https://"):
                    errs.append(f"{where}: links.{k} must be an https URL")
    return errs


def load_lists(names=None, fallback_examples=False):
    files = sorted(RECS.glob("*.json")) if RECS.exists() else []
    if not files and fallback_examples:
        files = sorted(EXAMPLES.glob("*.json"))
    if names:
        files = [f for f in files if f.stem in names]
    return [(f, json.loads(f.read_text(encoding="utf-8"))) for f in files]


def load_ratings():
    return json.loads(RATINGS.read_text(encoding="utf-8")) if RATINGS.exists() else {}


def summarise(lists, ratings, seed=None):
    """Break ratings down by research method (evidence) and tier."""
    by_method = defaultdict(Counter)
    by_tier = defaultdict(Counter)
    by_agreement = defaultdict(Counter)
    by_reason = defaultdict(Counter)
    by_listening = defaultdict(Counter)
    shown = Counter()
    rated = []
    for f, d in lists:
        if seed and f.stem != seed:
            continue
        for it in d["items"]:
            ev = it.get("evidence") or []
            for m in ev:
                shown[m] += 1
            r = ratings.get(f"{f.stem}/{it['id']}")
            if not r or not (r.get("rating") or r.get("note") or r.get("tags")):
                continue
            val = r.get("rating") or "note_only"
            for m in ev:
                by_method[m][val] += 1
            by_tier[f"{f.stem}:{it['tier']}"][val] += 1
            by_agreement["1 method" if len(ev) <= 1 else "2+ methods"][val] += 1
            by_listening["names hidden" if r.get("blind") else "names shown"][val] += 1
            for t in r.get("tags") or []:
                by_reason[t][val] += 1
            rated.append({"seed": f.stem, "id": it["id"], "artist": it["artist"], "title": it["title"],
                          "tier": it["tier"], "evidence": ev, "rating": r.get("rating", ""),
                          "note": r.get("note", ""), "reasons": r.get("tags") or [], "updated": r.get("updated", "")})

    def table(src):
        rows = {}
        for k, c in src.items():
            n = sum(c[v] for v in RATING_VALUES)
            pos = sum(c[v] for v in POSITIVE)
            rows[k] = {**{v: c[v] for v in RATING_VALUES}, "rated": n,
                       "hit_rate": round(pos / n, 2) if n else None,
                       "discovery_rate": round((c["love"] + c["like"]) / n, 2) if n else None}
        return rows

    methods = table(by_method)
    for m, row in methods.items():
        row["shown"] = shown[m]
    return {"total_rated": len(rated), "by_method": methods, "by_agreement": table(by_agreement),
            "by_tier": table(by_tier), "by_reason": {t: dict(c) for t, c in by_reason.items()},
            "by_listening": table(by_listening), "rated_items": sorted(rated, key=lambda x: x["updated"])}


def crate_summary(lists, ratings, crate, seed=None):
    """Needle drop picks still unrated: set aside to hear in full, or heard and passed over."""
    aside, passed = [], []
    for f, d in lists:
        for it in d["items"]:
            k = f"{f.stem}/{it['id']}"
            if (seed and f.stem != seed) or k not in crate or (ratings.get(k) or {}).get("rating"):
                continue
            (aside if crate[k].get("aside") else passed).append(f"{it['artist']} - {it['title']} [{k}]")
    return {"set_aside": aside, "heard_and_passed": passed}


def library(lists, ratings):
    """Markdown list of everything rated love, like or knew_like, grouped by rating."""
    groups = (("love", "Loved"), ("like", "Liked"), ("knew_like", "Already knew and like"))
    lines = []
    for value, name in groups:
        rows = [(d["seed"]["name"], it) for f, d in lists for it in d["items"]
                if (ratings.get(f"{f.stem}/{it['id']}") or {}).get("rating") == value]
        if not rows:
            continue
        lines.append(f"## {name} ({len(rows)})\n")
        for seed_name, it in rows:
            rel = f" ({it['release']})" if it.get("release") else ""
            yt = (it.get("links") or {}).get("youtube_id")
            link = f" — https://www.youtube.com/watch?v={yt}" if yt else ""
            lines.append(f"- {it['artist']} — {it['title']}{rel}{link}  [from: {seed_name}]")
        lines.append("")
    return "\n".join(lines) or "Nothing rated love or like yet.\n"


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
    except json.JSONDecodeError:
        sys.exit(f"{path} is not valid JSON; fix or remove it")


def requests_cmd(a):
    """List open dig-from-here requests, or mark one done (with a short result)."""
    q = read_json(REQUESTS, [])
    if a.done:
        hit = [r for r in q if r.get("id") == a.done]
        if not hit:
            sys.exit(f"no request with id {a.done}")
        hit[0]["status"] = "done"
        hit[0]["done"] = datetime.now().isoformat(timespec="seconds")
        if a.result:
            hit[0]["result"] = a.result
        tmp = REQUESTS.with_suffix(".tmp")
        tmp.write_text(json.dumps(q, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(REQUESTS)
        out(hit[0])
    else:
        out([r for r in q if a.all or r.get("status") != "done"])


def context():
    """Everything the page has recorded for the next research round, in one object."""
    q = read_json(REQUESTS, [])
    return {"steering": read_json(STEERING, {}),
            "open_requests": [r for r in q if r.get("status") != "done"],
            "follows": read_json(FOLLOWS, {"hosts": [], "labels": []})}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate")
    v.add_argument("seeds", nargs="*")
    sub.add_parser("list")
    f = sub.add_parser("feedback")
    f.add_argument("--seed")
    sub.add_parser("library")
    r = sub.add_parser("requests", help="the dig-from-here queue")
    r.add_argument("--all", action="store_true", help="include requests already done")
    r.add_argument("--done", metavar="ID", help="mark this request done")
    r.add_argument("--result", help="with --done: one line on what was found (shown on the page)")
    sub.add_parser("context", help="steering, open requests and follows, for the start of a round")
    a = ap.parse_args()

    if a.cmd == "requests":
        return requests_cmd(a)
    if a.cmd == "context":
        return out(context())

    if a.cmd == "validate":
        lists = load_lists(a.seeds or None)
        if not lists:
            sys.exit(f"No recommendation lists found in {RECS}")
        bad = 0
        for p, d in lists:
            errs = validate(d)
            bad += bool(errs)
            print(f"{p.name}: " + ("ok" if not errs else f"{len(errs)} problem(s)"))
            for e in errs:
                print("  - " + e)
        sys.exit(1 if bad else 0)
    ratings = load_ratings()
    if a.cmd == "list":
        out([{"seed": p.stem, "name": d["seed"]["name"], "items": len(d["items"]),
              "rated": sum(1 for it in d["items"] if (ratings.get(f"{p.stem}/{it['id']}") or {}).get("rating"))}
             for p, d in load_lists()])
    elif a.cmd == "library":
        print(library(load_lists(), ratings))
    else:
        lists = load_lists()
        out({**summarise(lists, ratings, a.seed),
             "needle_drop": crate_summary(lists, ratings, read_json(CRATE, {}), a.seed)})


if __name__ == "__main__":
    main()
