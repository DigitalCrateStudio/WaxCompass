"""Offline tests for the list validator, the feedback summary and the bundled examples."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import recs  # noqa: E402
from resolve_youtube import parse_results  # noqa: E402


def good():
    return {
        "seed": {"name": "Seed"},
        "tiers": [{"id": "a", "name": "A"}],
        "items": [{"id": "one", "tier": "a", "artist": "X", "title": "Y", "why": "because",
                   "evidence": ["DJ tracklists"], "links": {"bandcamp": "https://x.bandcamp.com"}}],
    }


class ValidateTest(unittest.TestCase):
    def test_valid_list_has_no_problems(self):
        self.assertEqual(recs.validate(good()), [])

    def test_duplicate_id(self):
        d = good()
        d["items"].append(dict(d["items"][0]))
        self.assertTrue(any("duplicate" in e for e in recs.validate(d)))

    def test_unknown_tier(self):
        d = good()
        d["items"][0]["tier"] = "zzz"
        self.assertTrue(any("tier" in e for e in recs.validate(d)))

    def test_bad_id_and_missing_fields(self):
        d = good()
        d["items"][0].update(id="Not Valid", why="", evidence=[])
        errs = " ".join(recs.validate(d))
        for word in ("id must", "why", "evidence"):
            self.assertIn(word, errs)

    def test_link_must_be_https_and_known(self):
        d = good()
        d["items"][0]["links"] = {"bandcamp": "http://x", "mystery": "y"}
        errs = " ".join(recs.validate(d))
        self.assertIn("https", errs)
        self.assertIn("unknown link key", errs)

    def test_bundled_examples_are_valid(self):
        files = sorted((ROOT / "examples" / "recs").glob("*.json"))
        self.assertTrue(files)
        for f in files:
            self.assertEqual(recs.validate(json.loads(f.read_text(encoding="utf-8"))), [], f.name)


class SummariseTest(unittest.TestCase):
    def test_breakdown_by_method(self):
        d = good()
        d["items"].append({"id": "two", "tier": "a", "artist": "P", "title": "Q", "why": "w",
                           "evidence": ["DJ tracklists", "Fan collections"]})
        d["items"].append({"id": "three", "tier": "a", "artist": "R", "title": "S", "why": "w",
                           "evidence": ["Fan collections"]})
        ratings = {"s/one": {"rating": "love"}, "s/two": {"rating": "knew_like", "note": "old favourite"},
                   "s/three": {"rating": "no"}}
        s = recs.summarise([(Path("s.json"), d)], ratings)
        self.assertEqual(s["total_rated"], 3)
        dj = s["by_method"]["DJ tracklists"]
        self.assertEqual((dj["love"], dj["knew_like"], dj["rated"], dj["shown"]), (1, 1, 2, 2))
        self.assertEqual(dj["hit_rate"], 1.0)
        self.assertEqual(dj["discovery_rate"], 0.5)
        self.assertEqual(s["by_method"]["Fan collections"]["hit_rate"], 0.5)
        self.assertEqual(s["by_agreement"]["2+ methods"]["rated"], 1)
        self.assertEqual(s["by_tier"]["s:a"]["rated"], 3)

    def test_close_counts_as_rated_but_not_a_hit(self):
        s = recs.summarise([(Path("s.json"), good())], {"s/one": {"rating": "close", "note": "too slow"}})
        row = s["by_method"]["DJ tracklists"]
        self.assertEqual((row["close"], row["rated"], row["hit_rate"], row["discovery_rate"]), (1, 1, 0.0, 0.0))

    def test_unrated_items_are_ignored(self):
        s = recs.summarise([(Path("s.json"), good())], {})
        self.assertEqual(s["total_rated"], 0)
        self.assertEqual(s["by_method"], {})


class YouTubeParseTest(unittest.TestCase):
    def test_extracts_first_video(self):
        data = {"contents": [{"videoRenderer": {"videoId": "abc123", "title": {"runs": [{"text": "A - B"}]},
                                                "lengthText": {"simpleText": "4:05"}}},
                             {"videoRenderer": {"videoId": "zzz", "title": {"runs": [{"text": "other"}]}}}]}
        html = "<script>var ytInitialData = " + json.dumps(data) + ";</script>"
        self.assertEqual(parse_results(html)[0], ("abc123", "A - B", "4:05"))

    def test_no_data_block(self):
        self.assertEqual(parse_results("<html></html>"), [])


if __name__ == "__main__":
    unittest.main()
