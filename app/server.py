#!/usr/bin/env python3
"""Local listening page for music recommendations.

Run:  python3 app/server.py [--port 8791] [--no-open]

Serves the page in app/, reads every recommendation list in data/recs/*.json and
saves what you do on the page into data/, where Claude reads it in a later session:

  data/feedback/ratings.json    ratings and notes
  data/feedback/requests.json   "dig from here" requests for the next research round
  data/steering.json            settings the next round obeys
  data/follows.json             radio shows and labels you follow
  data/recs/explore.json        finds you rated while exploring

The Explore panel and the Following tab look things up live (Discogs, NTS,
MixesDB, YouTube search) through scripts/explore.py. If you have no lists yet,
the page shows the bundled examples instead.

Everything stays on this machine: the server listens on 127.0.0.1 only.
"""
import argparse
import json
import re
import sys
import threading
import unicodedata
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from _common import EXAMPLES, EXPLORED, FOLLOWS, RATINGS, RECS, REQUESTS, ROOT, STEERING  # noqa: E402
from tracklists import key as track_key  # noqa: E402

LOCK = threading.Lock()
VALID = {"", "love", "like", "close", "no", "knew_like", "knew_no"}
STATIC = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
          "/app.js": ("app.js", "text/javascript"), "/app.css": ("app.css", "text/css")}
REQUEST_TYPES = {"more", "label", "host", "artist", "less", "seed"}
STEERING_KEYS = {"max_have": int, "year_from": int, "year_to": int, "beats": str, "modern": str,
                 "round_size": int, "more_of": str, "less_of": str, "filter_explore": bool}
EXPLORE_TIERS = {
    "record": ("Explored: same record", "Other tracks and versions from records you explored."),
    "artist": ("Explored: artist", "Records by artists (and their aliases) you explored."),
    "label": ("Explored: label", "Records from labels you explored."),
    "sets": ("Explored: DJ sets", "Tracks played next to a pick in DJ sets and radio shows."),
    "host": ("Explored: radio shows you follow", "From the latest episodes of shows you follow."),
    "newest": ("Explored: labels you follow", "New releases on labels you follow."),
}
EVIDENCE = {"record": "Explore: same record", "artist": "Explore: artist", "label": "Explore: label",
            "sets": "Explore: DJ sets", "host": "Explore: following", "newest": "Explore: following"}


# ---------------------------------------------------------------- storage

def read_json(path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            # Keep the unreadable file rather than silently overwriting it.
            path.rename(path.with_suffix(".corrupt-" + datetime.now().strftime("%Y%m%d%H%M%S")))
    return default


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_ratings():
    return read_json(RATINGS, {})


def load_recs():
    files = sorted(RECS.glob("*.json")) if RECS.exists() else []
    researched = [p for p in files if p.stem != EXPLORED.stem]
    example = not researched
    if example:
        files = sorted(EXAMPLES.glob("*.json")) + [p for p in files if p.stem == EXPLORED.stem]
    out = []
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            d["file"] = p.stem
            d["example"] = example and p.stem != EXPLORED.stem
            out.append(d)
        except (json.JSONDecodeError, OSError) as e:
            print(f"skipping {p.name}: {e}", file=sys.stderr)
    # The explore list goes last: it is a scrapbook, not a researched list.
    out.sort(key=lambda d: d["file"] == EXPLORED.stem)
    return out


def discogs_ready():
    try:
        import explore
        return explore.discogs_ready()
    except Exception:  # noqa: BLE001
        return False


def load_state():
    return {
        "requests": read_json(REQUESTS, []),
        "follows": read_json(FOLLOWS, {"hosts": [], "labels": []}),
        "steering": read_json(STEERING, {}),
        "discogs": discogs_ready(),
    }


# ---------------------------------------------------------------- what the user has already seen

def norm_title(s):
    """Artist or title key without version parentheticals."""
    return track_key(re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", s or "")) or track_key(s or "")


def known_index():
    """Map (artist, title) and Discogs release id to the list and rating the user already has."""
    ratings = load_ratings()
    by_track, by_release = {}, {}
    for d in load_recs():
        if d.get("example"):
            continue
        for it in d.get("items", []):
            info = {"list": d["seed"]["name"],
                    "rating": (ratings.get(f'{d["file"]}/{it["id"]}') or {}).get("rating", "")}
            exact = (track_key(it.get("artist") or ""), track_key(it.get("title") or ""))
            by_track[exact] = info
            by_track.setdefault((norm_title(it.get("artist")), norm_title(it.get("title"))), dict(info, other_version=True))
            m = re.search(r"/release/(\d+)", (it.get("links") or {}).get("discogs") or "")
            if m:
                by_release.setdefault(int(m.group(1)), info)
    return by_track, by_release


def annotate(view):
    by_track, by_release = known_index()
    for f in view.get("finds", []):
        k = by_track.get((track_key(f.get("artist") or ""), track_key(f.get("title") or ""))) \
            or by_track.get((norm_title(f.get("artist")), norm_title(f.get("title"))))
        if not k and f.get("record") and f.get("release_id"):
            k = by_release.get(f["release_id"])
        if k:
            f["known"] = k
    return view


# ---------------------------------------------------------------- the Explored list

def slug(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:70] or "item"


def add_explored(item):
    """Add an explored find to data/recs/explore.json (once) and return its id."""
    d = read_json(EXPLORED, None) or {
        "seed": {"name": "Explored", "description": "Finds you rated while exploring around your picks "
                 "in the Explore panel and the Following tab."},
        "tiers": [], "items": []}
    kind = item.get("kind") if item.get("kind") in EXPLORE_TIERS else "record"
    artist, title = str(item.get("artist") or "")[:200], str(item.get("title") or "")[:300]
    if not artist and not title:
        raise ValueError("item needs an artist or title")
    for it in d["items"]:
        if norm_title(it["artist"]) == norm_title(artist) and norm_title(it["title"]) == norm_title(title):
            return it["id"]
    if not any(t["id"] == kind for t in d["tiers"]):
        name, desc = EXPLORE_TIERS[kind]
        d["tiers"].append({"id": kind, "name": name, "description": desc})
        order = list(EXPLORE_TIERS)
        d["tiers"].sort(key=lambda t: order.index(t["id"]) if t["id"] in order else 99)
    base = "x-" + slug(f"{artist} {title}")
    iid, n = base, 2
    ids = {it["id"] for it in d["items"]}
    while iid in ids:
        iid, n = f"{base}-{n}", n + 1
    links = {}
    if re.fullmatch(r"https://www\.discogs\.com/[\w/.\-]+", str(item.get("discogs") or "")):
        links["discogs"] = item["discogs"]
    if re.fullmatch(r"[\w-]{11}", str(item.get("youtube_id") or "")):
        links["youtube_id"] = item["youtube_id"]
        if item.get("video_title"):
            links["youtube_title"] = str(item["video_title"])[:200]
    if re.fullmatch(r"https://[\w./%\-?=&#~+:]+", str(item.get("set_url") or "")):
        links["url"], links["url_label"] = item["set_url"], "Set"
    why = str(item.get("context") or "")[:300]
    if item.get("from"):
        why = (why + "; " if why else "") + f"explored from {str(item['from'])[:150]}"
    release = ", ".join(str(x) for x in (item.get("release"), item.get("year"), item.get("label")) if x)
    d["items"].append({
        "id": iid, "tier": kind, "artist": artist, "title": title, "release": release[:200],
        "why": why or "Found while exploring.", "evidence": [EVIDENCE[kind]],
        "play": f"{artist} {title}"[:200], "links": links,
        "added": datetime.now().isoformat(timespec="seconds"),
    })
    write_json(EXPLORED, d)
    return iid


# ---------------------------------------------------------------- handlers

def handle_rate(b):
    if "rating" in b and b["rating"] not in VALID:
        raise ValueError("unknown rating")
    if b.get("seed") == EXPLORED.stem and isinstance(b.get("item"), dict):
        b["id"] = add_explored(b["item"])
    key = f'{b["seed"]}/{b["id"]}'
    r = load_ratings()
    entry = r.get(key, {})
    for f in ("rating", "note", "artist", "title", "tier", "evidence"):
        if f in b:
            entry[f] = b[f]
    entry["updated"] = datetime.now().isoformat(timespec="seconds")
    if not entry.get("rating") and not entry.get("note"):
        r.pop(key, None)
    else:
        r[key] = entry
    write_json(RATINGS, r)
    return {"ratings": r, "id": b["id"]}


def handle_requests(b):
    q = read_json(REQUESTS, [])
    if b.get("action") == "remove":
        q = [x for x in q if x.get("id") != b.get("id")]
    elif b.get("action") == "add":
        req = b.get("request") or {}
        if req.get("type") not in REQUEST_TYPES:
            raise ValueError("unknown request type")
        clean = {k: str(req[k])[:500] for k in ("type", "seed", "item_id", "artist", "title", "target",
                                                  "target_url", "note") if req.get(k)}
        clean["id"] = datetime.now().strftime("%Y%m%d%H%M%S%f")
        clean["created"] = datetime.now().isoformat(timespec="seconds")
        clean["status"] = "open"
        q.append(clean)
    else:
        raise ValueError("unknown action")
    write_json(REQUESTS, q)
    return q


def handle_follows(b):
    f = read_json(FOLLOWS, {"hosts": [], "labels": []})
    f.setdefault("hosts", [])
    f.setdefault("labels", [])
    x = b.get("follow") or {}
    kind = {"host": "hosts", "label": "labels"}.get(x.get("type"))
    if not kind or not x.get("name") or b.get("action") not in ("add", "remove"):
        raise ValueError("bad follow")
    entry = {"name": str(x["name"])[:200]}
    if kind == "hosts":
        if not re.fullmatch(r"[\w\-]+", str(x.get("nts") or "")):
            raise ValueError("only NTS shows can be followed")
        entry["nts"] = x["nts"]
        entry["url"] = f"https://www.nts.live/shows/{x['nts']}"
        same = lambda e: e.get("nts") == entry["nts"]  # noqa: E731
    else:
        if str(x.get("discogs_id") or "").isdigit():
            entry["discogs_id"] = int(x["discogs_id"])
        same = lambda e: e.get("name") == entry["name"]  # noqa: E731
    f[kind] = [e for e in f[kind] if not same(e)]
    if b["action"] == "add":
        entry["added"] = datetime.now().isoformat(timespec="seconds")
        f[kind].append(entry)
    write_json(FOLLOWS, f)
    return f


def handle_steering(b):
    s = {}
    for k, typ in STEERING_KEYS.items():
        v = (b.get("steering") or {}).get(k)
        if v in (None, ""):
            continue
        try:
            s[k] = str(v)[:1000] if typ is str else typ(v)
        except (TypeError, ValueError):
            raise ValueError(f"bad value for {k}") from None
    s["updated"] = datetime.now().isoformat(timespec="seconds")
    write_json(STEERING, s)
    return s


def handle_explore(b):
    import explore
    try:
        v = explore.run(b.get("kind"), **{k: v for k, v in b.items() if k != "kind"})
    except explore.Unavailable as e:
        return {"error": str(e)}
    except Exception as e:  # noqa: BLE001 - network trouble etc.; show it and keep serving
        return {"error": f"Lookup failed: {e}"}
    v["kind"] = b.get("kind")
    return annotate(v)


def handle_video(b):
    import resolve_youtube
    q = str(b.get("q") or "")[:200]
    if not q:
        raise ValueError("empty query")
    try:
        r = resolve_youtube.search(q)
    except Exception as e:  # noqa: BLE001
        return {"error": f"YouTube search failed: {e}"}
    if not r:
        return {"error": "No video found."}
    vid, title, length = (list(r) + [None, None, None])[:3]
    return {"id": vid, "title": title, "length": length}


POST_ROUTES = {"/api/rate": handle_rate, "/api/requests": handle_requests, "/api/follows": handle_follows,
               "/api/steering": handle_steering, "/api/explore": handle_explore, "/api/video": handle_video}
# Lookups only read the network (and can take a while), so they run outside the write lock.
UNLOCKED = {"/api/explore", "/api/video"}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in STATIC:
            name, ctype = STATIC[path]
            self._send(200, (ROOT / "app" / name).read_bytes(), ctype)
        elif path == "/api/recs":
            self._send(200, json.dumps(load_recs()))
        elif path == "/api/ratings":
            self._send(200, json.dumps(load_ratings()))
        elif path == "/api/state":
            self._send(200, json.dumps(load_state()))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        route = POST_ROUTES.get(self.path)
        if not route:
            return self._send(404, json.dumps({"error": "not found"}))
        # Only accept same-machine page requests, not other sites the browser has open.
        origin = self.headers.get("Origin")
        if origin and not origin.startswith(("http://127.0.0.1:", "http://localhost:")):
            return self._send(403, json.dumps({"error": "forbidden"}))
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self._send(403, json.dumps({"error": "forbidden"}))
        try:
            n = int(self.headers.get("Content-Length", 0))
            b = json.loads(self.rfile.read(n))
            if not isinstance(b, dict):
                raise ValueError("expected an object")
            if self.path in UNLOCKED:
                result = route(b)
            else:
                with LOCK:
                    result = route(b)
        except (ValueError, KeyError, TypeError) as e:
            return self._send(400, json.dumps({"error": f"bad request: {e}"}))
        self._send(200, json.dumps(result))

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--no-open", action="store_true", help="don't open a browser tab")
    a = ap.parse_args()
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    except OSError as e:
        sys.exit(f"Could not start on port {a.port} ({e}). Try --port with another number.")
    url = f"http://127.0.0.1:{a.port}"
    print(f"Listening page: {url}  (Ctrl+C to stop)", flush=True)
    if not a.no_open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
