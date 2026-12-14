#!/usr/bin/env python3
"""Local listening page for music recommendations.

Run:  python3 app/server.py [--port 8791] [--no-open]

Serves app/index.html, reads every recommendation list in data/recs/*.json and
saves ratings to data/feedback/ratings.json, where Claude reads them in a later
session. If you have no lists yet, it shows the bundled examples instead.

Everything stays on this machine: the server listens on 127.0.0.1 only.
"""
import argparse
import json
import sys
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from _common import EXAMPLES, RATINGS, RECS, ROOT  # noqa: E402

LOCK = threading.Lock()
VALID = {"", "love", "like", "close", "no", "knew_like", "knew_no"}


def load_ratings():
    if RATINGS.exists():
        try:
            return json.loads(RATINGS.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            # Keep the unreadable file rather than silently overwriting it.
            RATINGS.rename(RATINGS.with_suffix(".corrupt-" + datetime.now().strftime("%Y%m%d%H%M%S")))
    return {}


def load_recs():
    files = sorted(RECS.glob("*.json")) if RECS.exists() else []
    example = not files
    if example:
        files = sorted(EXAMPLES.glob("*.json"))
    out = []
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            d["file"] = p.stem
            d["example"] = example
            out.append(d)
        except (json.JSONDecodeError, OSError) as e:
            print(f"skipping {p.name}: {e}", file=sys.stderr)
    return out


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
        if path in ("/", "/index.html"):
            self._send(200, (ROOT / "app" / "index.html").read_bytes(), "text/html")
        elif path == "/api/recs":
            self._send(200, json.dumps(load_recs()))
        elif path == "/api/ratings":
            self._send(200, json.dumps(load_ratings()))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path != "/api/rate":
            return self._send(404, json.dumps({"error": "not found"}))
        # Only accept same-machine page requests, not other sites the browser has open.
        origin = self.headers.get("Origin")
        if origin and not origin.startswith(("http://127.0.0.1:", "http://localhost:")):
            return self._send(403, json.dumps({"error": "forbidden"}))
        try:
            n = int(self.headers.get("Content-Length", 0))
            b = json.loads(self.rfile.read(n))
            key = f'{b["seed"]}/{b["id"]}'
            if "rating" in b and b["rating"] not in VALID:
                raise ValueError("unknown rating")
        except (ValueError, KeyError, TypeError):
            return self._send(400, json.dumps({"error": "bad request"}))
        with LOCK:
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
            RATINGS.parent.mkdir(parents=True, exist_ok=True)
            tmp = RATINGS.with_suffix(".tmp")
            tmp.write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(RATINGS)
        self._send(200, json.dumps(r))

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
