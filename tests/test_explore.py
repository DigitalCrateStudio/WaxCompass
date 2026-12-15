"""Offline tests for the pure helpers behind the Explore panel."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import explore  # noqa: E402


class HelperTest(unittest.TestCase):
    def test_parse_discogs_url(self):
        self.assertEqual(explore.parse_discogs_url("https://www.discogs.com/release/224939-Distance-Sentiment"),
                         ("release", 224939))
        self.assertEqual(explore.parse_discogs_url("https://www.discogs.com/fr/master/536651"), ("master", 536651))
        self.assertEqual(explore.parse_discogs_url("https://example.com/x"), (None, None))

    def test_base_title(self):
        self.assertEqual(explore.base_title("Sentiment (Xtra Mix)"), "Sentiment")
        self.assertEqual(explore.base_title("Ten Days of Blue (start with Collage of Dreams)"), "Ten Days of Blue")
        self.assertEqual(explore.base_title("(Untitled)"), "(Untitled)")

    def test_youtube_id(self):
        self.assertEqual(explore.youtube_id("https://www.youtube.com/watch?v=U6WXLMhgJrA"), "U6WXLMhgJrA")
        self.assertIsNone(explore.youtube_id("https://vimeo.com/1"))

    def test_match_video_prefers_the_named_version(self):
        videos = [{"title": "Distance - Sentiment (Original Mix)", "url": "https://www.youtube.com/watch?v=AAAAAAAAAAA"},
                  {"title": "Distance   Sentiment (Xtra Mix)", "url": "https://www.youtube.com/watch?v=BBBBBBBBBBB"}]
        self.assertEqual(explore.match_video(videos, "Sentiment (Xtra Mix)", "Distance")["url"][-11:], "BBBBBBBBBBB")
        self.assertEqual(explore.match_video(videos, "Sentiment (Original Mix)", "Distance")["url"][-11:], "AAAAAAAAAAA")
        self.assertIsNone(explore.match_video(videos, "Closer", "Distance"))

    def test_listing_finds_ranks_by_want_and_merges_pressings(self):
        rows = [
            {"id": 1, "type": "release", "artist": "A (2)", "title": "Low", "year": 1994,
             "stats": {"community": {"in_wantlist": 5, "in_collection": 50}}},
            {"id": 2, "type": "release", "artist": "A", "title": "High", "year": 1995,
             "stats": {"community": {"in_wantlist": 500, "in_collection": 20}, "user": {"in_wantlist": 1}}},
            {"id": 3, "type": "release", "artist": "A", "title": "High", "year": 1995, "format": "Promo",
             "stats": {"community": {"in_wantlist": 9, "in_collection": 2}}},
            {"id": 9, "type": "master", "main_release": 4, "artist": "A", "title": "Album", "year": 1996,
             "stats": {"community": {"in_wantlist": 100, "in_collection": 10}}},
        ]
        finds = explore.listing_finds(rows, 10)
        self.assertEqual([f["title"] for f in finds], ["High", "Album", "Low"])
        self.assertEqual(finds[0]["release_id"], 2)
        self.assertEqual(finds[1]["release_id"], 4)  # a master points at its main release
        self.assertEqual(finds[2]["artist"], "A")    # Discogs "(2)" suffix stripped
        self.assertTrue(all(f["record"] for f in finds))

    def test_release_finds_one_per_track(self):
        r = {"id": 7, "title": "EP", "year": 1993, "artists": ["X"], "labels": [{"name": "L", "catno": "L1"}],
             "have": 3, "want": 30, "url": "https://www.discogs.com/release/7",
             "tracklist": [{"position": "A", "title": "One (Ambient Mix)", "artists": [], "duration": "7:00"},
                           {"position": "B", "title": "Two", "artists": ["Y"], "duration": ""}],
             "videos": [{"title": "X - One (Ambient Mix)", "url": "https://www.youtube.com/watch?v=CCCCCCCCCCC"}]}
        finds = explore.release_finds(r)
        self.assertEqual([(f["artist"], f["title"]) for f in finds], [("X", "One (Ambient Mix)"), ("Y", "Two")])
        self.assertEqual(finds[0]["youtube_id"], "CCCCCCCCCCC")
        self.assertNotIn("youtube_id", finds[1])
        self.assertEqual(finds[0]["context"], "A · 7:00")


if __name__ == "__main__":
    unittest.main()
