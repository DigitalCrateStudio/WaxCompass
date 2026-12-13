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
        self.assertTrue(all(x["example"] for x in lists))

    def test_rating_round_trip_persists_to_disk(self):
        call("/api/rate", {"seed": "s", "id": "one", "rating": "love", "note": "great", "evidence": ["DJ tracklists"]})
        saved = json.loads((self.home / "feedback" / "ratings.json").read_text())
        self.assertEqual(saved["s/one"]["rating"], "love")
        self.assertEqual(saved["s/one"]["note"], "great")
        self.assertIn("updated", saved["s/one"])
        # Clearing both the rating and the note removes the entry.
        after = call("/api/rate", {"seed": "s", "id": "one", "rating": "", "note": ""})
        self.assertNotIn("s/one", after)

    def test_rejects_unknown_rating_and_foreign_origin(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            call("/api/rate", {"seed": "s", "id": "x", "rating": "banana"})
        self.assertEqual(e.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as e:
            call("/api/rate", {"seed": "s", "id": "x", "rating": "love"}, {"Origin": "https://example.com"})
        self.assertEqual(e.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
