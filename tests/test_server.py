"""Offline test of the listening page server: serving lists and persisting ratings."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"


def call(path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp())
        env = dict(os.environ, WAXCOMPASS_HOME=str(cls.home))
        cls.proc = subprocess.Popen([sys.executable, str(ROOT / "app" / "server.py"), "--no-open", "--port", str(PORT)],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                urllib.request.urlopen(BASE + "/api/ratings", timeout=1)
                break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=5)
        shutil.rmtree(cls.home, ignore_errors=True)

    def test_shows_examples_when_user_has_no_lists(self):
        lists = call("/api/recs")
        self.assertTrue(lists)
        self.assertTrue(all(x["example"] for x in lists if x["file"] != "explore"))

    def test_rating_round_trip_persists_to_disk(self):
        call("/api/rate", {"seed": "s", "id": "one", "rating": "love", "note": "great", "evidence": ["DJ tracklists"]})
        saved = json.loads((self.home / "feedback" / "ratings.json").read_text())
        self.assertEqual(saved["s/one"]["rating"], "love")
        self.assertEqual(saved["s/one"]["note"], "great")
        self.assertIn("updated", saved["s/one"])
        changed = saved["s/one"]["rated_at"]
        after = call("/api/rate", {"seed":"s", "id":"one", "note":"Edited"})
        self.assertEqual(after["ratings"]["s/one"]["rated_at"], changed)
        # Clearing both the rating and the note removes the entry.
        after = call("/api/rate", {"seed": "s", "id": "one", "rating": "", "note": ""})
        self.assertNotIn("s/one", after["ratings"])

    def test_rejects_unknown_rating_and_foreign_origin(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            call("/api/rate", {"seed": "s", "id": "x", "rating": "banana"})
        self.assertEqual(e.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as e:
            call("/api/rate", {"seed": "s", "id": "x", "rating": "love"}, {"Origin": "https://example.com"})
        self.assertEqual(e.exception.code, 403)

    def test_serves_page_assets(self):
        for path in ("/", "/app.js", "/drop.js", "/app.css"):
            with urllib.request.urlopen(BASE + path, timeout=5) as r:
                self.assertEqual(r.status, 200, path)

    def test_page_moves_to_localhost_where_youtube_plays(self):
        with urllib.request.urlopen(BASE + "/", timeout=5) as r:
            self.assertEqual(r.geturl(), f"http://localhost:{PORT}/")

    def test_rating_an_explored_find_adds_it_to_the_explore_list(self):
        find = {"artist": "Ronin", "title": "Distant Bar", "release": "Distant Bar", "year": 2000,
                "label": "Placktown Sounds", "discogs": "https://www.discogs.com/release/10324",
                "youtube_id": "QLoNe9OyXXA", "context": "right after Dino Pacifici", "kind": "sets",
                "from": "Trumpet Thing – Need You"}
        r = call("/api/rate", {"seed": "explore", "id": "new", "rating": "love", "item": find})
        iid = r["id"]
        self.assertTrue(iid.startswith("x-ronin-distant-bar"))
        self.assertEqual(r["ratings"]["explore/" + iid]["rating"], "love")
        lists = {d["file"]: d for d in call("/api/recs")}
        item = lists["explore"]["items"][0]
        self.assertEqual((item["tier"], item["evidence"]), ("sets", ["Explore: DJ sets"]))
        self.assertEqual(item["links"]["youtube_id"], "QLoNe9OyXXA")
        self.assertIn("explored from", item["why"])
        # Rating the same find again reuses the item rather than adding a copy.
        again = call("/api/rate", {"seed": "explore", "id": "new", "rating": "like", "item": find})
        self.assertEqual(again["id"], iid)
        self.assertEqual(len({d["file"]: d for d in call("/api/recs")}["explore"]["items"]), 1)
        # A script URL in a link field is dropped.
        bad = dict(find, title="Other", discogs="javascript:alert(1)", set_url="javascript:x")
        bid = call("/api/rate", {"seed": "explore", "id": "new", "rating": "no", "item": bad})["id"]
        item = next(i for i in {d["file"]: d for d in call("/api/recs")}["explore"]["items"] if i["id"] == bid)
        self.assertNotIn("discogs", item["links"])
        self.assertNotIn("url", item["links"])

    def test_request_queue(self):
        q = call("/api/requests", {"action": "add", "request": {"type": "more", "seed": "s", "item_id": "one",
                                                                 "artist": "A", "title": "T", "note": "the pads"}})
        self.assertEqual((q[-1]["type"], q[-1]["status"], q[-1]["note"]), ("more", "open", "the pads"))
        q = call("/api/requests", {"action": "remove", "id": q[-1]["id"]})
        self.assertFalse([x for x in q if x.get("artist") == "A"])
        with self.assertRaises(urllib.error.HTTPError) as e:
            call("/api/requests", {"action": "add", "request": {"type": "delete-everything"}})
        self.assertEqual(e.exception.code, 400)

    def test_follows(self):
        f = call("/api/follows", {"action": "add", "follow": {"type": "host", "name": "Show", "nts": "some-show"}})
        self.assertEqual(f["hosts"][0]["url"], "https://www.nts.live/shows/some-show")
        f = call("/api/follows", {"action": "add", "follow": {"type": "label", "name": "Lab", "discogs_id": 7}})
        self.assertEqual(f["labels"][0]["discogs_id"], 7)
        f = call("/api/follows", {"action": "remove", "follow": {"type": "host", "name": "Show", "nts": "some-show"}})
        self.assertEqual(f["hosts"], [])
        with self.assertRaises(urllib.error.HTTPError):
            call("/api/follows", {"action": "add", "follow": {"type": "host", "name": "x", "nts": "../../etc"}})
        self.assertEqual(len(call("/api/state")["follows"]["labels"]), 1)

    def test_steering(self):
        s = call("/api/steering", {"steering": {"max_have": "300", "year_from": 1990, "beats": "beats",
                                                "more_of": "dreamy mixes", "filter_explore": True, "junk": 1}})
        self.assertEqual((s["max_have"], s["year_from"], s["beats"], s["filter_explore"]), (300, 1990, "beats", True))
        self.assertNotIn("junk", s)
        self.assertEqual(call("/api/state")["steering"]["more_of"], "dreamy mixes")
        with self.assertRaises(urllib.error.HTTPError):
            call("/api/steering", {"steering": {"max_have": "lots"}})

    def test_reasons_are_saved_with_a_rating(self):
        r = call("/api/rate", {"seed": "s", "id": "two", "rating": "close", "tags": ["a bit plain"], "blind": True})
        self.assertEqual((r["ratings"]["s/two"]["tags"], r["ratings"]["s/two"]["blind"]), (["a bit plain"], True))
        r = call("/api/rate", {"seed": "s", "id": "two", "tags": []})
        self.assertNotIn("tags", r["ratings"]["s/two"])
        with self.assertRaises(urllib.error.HTTPError):
            call("/api/rate", {"seed": "s", "id": "two", "tags": "plain"})

    def test_crate(self):
        call("/api/crate", {"key": "s/one", "action": "heard"})
        c = call("/api/crate", {"key": "s/one", "action": "aside"})
        self.assertEqual(set(c["s/one"]), {"heard", "aside"})
        call("/api/crate", {"key": "s/one", "action": "unaside"})
        self.assertEqual(set(call("/api/state")["crate"]["s/one"]), {"heard"})
        with self.assertRaises(urllib.error.HTTPError):
            call("/api/crate", {"key": "s/one", "action": "burn"})

    def test_choosing_and_refusing_a_video(self):
        path = self.home / "recs" / "mine.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"seed": {"name": "Mine"}, "tiers": [{"id": "a", "name": "A"}], "items": [
            {"id": "one", "tier": "a", "artist": "X", "title": "Y", "why": "z", "evidence": ["Curators"],
             "links": {"youtube_id": "AAAAAAAAAAA", "youtube_title": "old", "discogs": "https://www.discogs.com/release/1"}}]}))
        self.addCleanup(path.unlink)
        links = call("/api/video/set", {"seed": "mine", "id": "one", "blocked": "AAAAAAAAAAA"})["links"]
        self.assertNotIn("youtube_id", links)
        self.assertEqual(links["youtube_blocked"], ["AAAAAAAAAAA"])
        pick = {"id": "BBBBBBBBBBB", "title": "Y", "start": 95}
        links = call("/api/video/set", {"seed": "mine", "id": "one", "video": pick})["links"]
        self.assertEqual((links["youtube_id"], links["youtube_start"]), ("BBBBBBBBBBB", 95))
        self.assertIn("discogs", links)
        self.assertEqual(json.loads(path.read_text())["items"][0]["links"], links)
        self.assertIn("error", call("/api/video", {"url": "https://example.com/nope"}))
        for bad in ({"seed": "../feedback/ratings", "id": "one"}, {"seed": "mine", "id": "none"},
                    {"seed": "mine", "id": "one", "video": {"id": "<script>"}}):
            with self.assertRaises(urllib.error.HTTPError):
                call("/api/video/set", bad)


if __name__ == "__main__":
    unittest.main()
