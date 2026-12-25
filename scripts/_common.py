"""Shared helpers for the source tools: paths, a polite cached HTTP GET, JSON output.

Standard library only, Python 3.9+.

Personal data (recommendation lists, ratings, taste profile, caches) lives in the
data directory, which git ignores. It defaults to <repo>/data and can be moved by
setting the WAXCOMPASS_HOME environment variable.
"""
import hashlib
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("WAXCOMPASS_HOME") or ROOT / "data").expanduser()
RECS = DATA / "recs"
FEEDBACK = DATA / "feedback"
RATINGS = FEEDBACK / "ratings.json"
REQUESTS = FEEDBACK / "requests.json"   # the dig-from-here queue
CRATE = FEEDBACK / "crate.json"         # picks heard or set aside in needle drop
STEERING = DATA / "steering.json"       # settings the next research round obeys
FOLLOWS = DATA / "follows.json"         # radio shows and labels to keep an eye on
EXPLORED = RECS / "explore.json"        # finds rated in the Explore panel
CACHE = DATA / "cache"
EXAMPLES = ROOT / "examples" / "recs"

USER_AGENT = "waxcompass/0.1 (+local research tool)"
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

_last_request = {}
_throttle_lock = threading.Lock()


def _throttle(host, min_interval):
    # Reserve the next slot under a lock so parallel threads (the listening
    # page's server) still keep to the per-host rate.
    with _throttle_lock:
        slot = max(time.time(), _last_request.get(host, 0) + min_interval)
        _last_request[host] = slot
    wait = slot - time.time()
    if wait > 0:
        time.sleep(wait)


def fetch(url, *, source, headers=None, ttl_days=30, min_interval=1.0, retries=2, timeout=30):
    """GET a URL and return its text, caching the body under data/cache/<source>/.

    Never caches request headers, so tokens passed in headers are not written to disk.
    Raises urllib.error.HTTPError on a non-retryable HTTP error.
    """
    cdir = CACHE / source
    cdir.mkdir(parents=True, exist_ok=True)
    cfile = cdir / (hashlib.sha1(url.encode()).hexdigest() + ".txt")
    if cfile.exists() and (ttl_days is None or time.time() - cfile.stat().st_mtime < ttl_days * 86400):
        return cfile.read_text(encoding="utf-8")
    host = urllib.parse.urlsplit(url).netloc
    hdrs = {"User-Agent": USER_AGENT}
    hdrs.update(headers or {})
    last = None
    for attempt in range(retries + 1):
        _throttle(host, min_interval)
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read().decode("utf-8", "replace")
            cfile.write_text(body, encoding="utf-8")
            return body
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(3 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise
    raise last  # pragma: no cover


def fetch_json(url, **kw):
    return json.loads(fetch(url, **kw))


def out(obj):
    """Print a result as JSON on stdout (the tools' only stdout output)."""
    json.dump(obj, sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write("\n")


def log(*a):
    """Progress and warnings go to stderr so stdout stays valid JSON."""
    print(*a, file=sys.stderr)


def norm(s):
    """Loose key for matching artist and track names across sources."""
    s = (s or "").lower()
    for ch in ".,'\"!?()[]:;-_/&":
        s = s.replace(ch, " ")
    return " ".join(s.split())
