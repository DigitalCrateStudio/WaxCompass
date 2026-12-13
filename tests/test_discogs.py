"""Offline tests for the pure helpers in scripts/discogs.py (no network, no token)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import discogs  # noqa: E402

SEARCH_RESULT = {
    "id": 111, "type": "master", "master_id": 111, "title": "Some Artist - Night Swim",
    "year": "1997", "country": "Japan", "label": ["Test Label", "Distributor"], "catno": "TL-001",
    "style": ["Deep House", "Ambient"], "community": {"have": 40, "want": 200},
    "uri": "/master/111-Some-Artist-Night-Swim", "user_data": {"in_wantlist": False},
}

RELEASE = {
    "id": 222, "master_id": 111, "title": "Night Swim", "year": 1997, "country": "Japan",
    "artists": [{"name": "Some Artist (2)"}],
    "labels": [{"name": "Test Label", "catno": "TL-001"}],
    "formats": [{"name": "Vinyl"}], "styles": ["Deep House"], "genres": ["Electronic"],
    "community": {"have": 10, "want": 35, "rating": {"average": 4.5, "count": 12}},
    "tracklist": [
        {"type_": "heading", "title": "Side A"},
        {"type_": "track", "position": "A1", "title": "Lumen (Original Mix)", "duration": "6:01"},
        {"type_": "index", "title": "Suite", "sub_tracks": [
            {"type_": "track", "position": "B1a", "title": "Tide", "duration": "3:00",
             "artists": [{"name": "Guest (3)"}]},
        ]},
    ],
    "videos": [
        {"title": "Some Artist - Tide", "uri": "https://www.youtube.com/watch?v=tide"},
        {"title": "Some Artist - Lumen", "uri": "https://www.youtube.com/watch?v=lumen"},
    ],
    "uri": "https://www.discogs.com/release/222",
}


class TestNormalisation(unittest.TestCase):
    def test_search_result(self):
        r = discogs.norm_search_result(SEARCH_RESULT)
        self.assertEqual(r["year"], 1997)
        self.assertEqual(r["label"], "Test Label")
        self.assertEqual(r["styles"], ["Deep House", "Ambient"])
        self.assertEqual((r["have"], r["want"], r["want_have"]), (40, 200, 5.0))
        self.assertEqual(r["url"], "https://www.discogs.com/master/111-Some-Artist-Night-Swim")
        self.assertNotIn("user_data", r)

    def test_search_result_missing_fields(self):
        r = discogs.norm_search_result({"id": 5, "type": "release", "master_id": 0})
        self.assertIsNone(r["year"])
        self.assertIsNone(r["label"])
        self.assertIsNone(r["master_id"])
        self.assertEqual((r["have"], r["want"], r["want_have"]), (0, 0, 0.0))

    def test_release(self):
        r = discogs.norm_release(RELEASE)
        self.assertEqual(r["artists"], ["Some Artist"])
        self.assertEqual(r["labels"], [{"name": "Test Label", "catno": "TL-001"}])
        self.assertEqual((r["rating"], r["votes"], r["want_have"]), (4.5, 12, 3.5))
        self.assertEqual([t["position"] for t in r["tracklist"]], ["A1", "B1a"])
        self.assertEqual(r["tracklist"][1]["artists"], ["Guest"])
        self.assertEqual(r["videos"][0], {"title": "Some Artist - Tide", "url": "https://www.youtube.com/watch?v=tide"})

    def test_clean_profile(self):
        text = "Producer from [b]Osaka[/b]. Member of [a=Some Group]. See [url=http://x]site[/url]. [a12345]"
        self.assertEqual(discogs.clean_profile(text), "Producer from Osaka. Member of Some Group. See site.")
        self.assertTrue(discogs.clean_profile("x" * 1000, limit=50).endswith("…"))
        self.assertEqual(len(discogs.clean_profile("x" * 1000, limit=50)), 50)

    def test_pick_by_name_prefers_exact(self):
        results = [{"id": 1, "title": "Mr. Someone Else"}, {"id": 2, "title": "Mr. Some (2)"}]
        self.assertEqual(discogs.pick_by_name(results, "mr some")["id"], 2)
        self.assertEqual(discogs.pick_by_name(results, "nobody")["id"], 1)
        self.assertIsNone(discogs.pick_by_name([], "x"))


class TestRatio(unittest.TestCase):
    def test_ratio(self):
        self.assertEqual(discogs.want_have_ratio(300, 100), 3.0)
        self.assertEqual(discogs.want_have_ratio(7, 3), 2.33)

    def test_zero_have_does_not_divide_by_zero(self):
        self.assertEqual(discogs.want_have_ratio(5, 0), 5.0)
        self.assertEqual(discogs.want_have_ratio(0, 0), 0.0)
        self.assertEqual(discogs.want_have_ratio(None, None), 0.0)


class TestStyleFilterAndDedupe(unittest.TestCase):
    def rows(self):
        def row(i, master, want, styles):
            return {"id": i, "type": "release", "master_id": master, "want": want, "styles": styles}
        return [
            row(1, 100, 50, ["Deep House", "Ambient"]),
            row(2, 100, 80, ["Deep House", "Ambient"]),  # repress of the same master, more wanted
            row(3, None, 10, ["Deep House"]),
            row(4, None, 20, ["deep house", "ambient", "Downtempo"]),
        ]

    def test_has_styles(self):
        rows = self.rows()
        self.assertEqual([r["id"] for r in rows if discogs.has_styles(r, ["Ambient"])], [1, 2, 4])
        self.assertEqual([r["id"] for r in rows if discogs.has_styles(r, ["Ambient", "Downtempo"])], [4])
        self.assertTrue(all(discogs.has_styles(r, []) for r in rows))

    def test_dedupe_by_master_keeps_most_wanted(self):
        ids = sorted(r["id"] for r in discogs.dedupe_by_master(self.rows()))
        self.assertEqual(ids, [2, 3, 4])


class TestTrackAndVideoMatching(unittest.TestCase):
    def setUp(self):
        self.tracks = discogs.flatten_tracklist(RELEASE["tracklist"])

    def test_find_track_ignores_version_suffix_and_case(self):
        self.assertEqual(discogs.find_track(self.tracks, "lumen")["position"], "A1")
        self.assertEqual(discogs.find_track(self.tracks, "Tide")["position"], "B1a")

    def test_find_track_missing(self):
        self.assertIsNone(discogs.find_track(self.tracks, "Lume"))
        self.assertIsNone(discogs.find_track(self.tracks, "Ocean"))

    def test_find_track_combined_title(self):
        tracks = [{"position": "1", "title": "Morning / Lumen", "artists": [], "duration": ""}]
        self.assertEqual(discogs.find_track(tracks, "Lumen")["position"], "1")

    def test_best_video(self):
        videos = discogs.norm_videos(RELEASE["videos"])
        self.assertEqual(discogs.best_video(videos, "Lumen", "Some Artist")["url"],
                         "https://www.youtube.com/watch?v=lumen")
        self.assertIsNone(discogs.best_video(videos, "Ocean"))
        self.assertIsNone(discogs.best_video([], "Lumen"))

    def test_best_video_prefers_artist_named(self):
        videos = [{"title": "Lumen (cover)", "url": "a"}, {"title": "Some Artist - Lumen", "url": "b"}]
        self.assertEqual(discogs.best_video(videos, "Lumen", "Some Artist (2)")["url"], "b")

    def test_artist_matches(self):
        track = discogs.find_track(self.tracks, "Tide")
        self.assertTrue(discogs.artist_matches(RELEASE, None, "Some Artist"))
        self.assertTrue(discogs.artist_matches(RELEASE, track, "guest"))
        self.assertFalse(discogs.artist_matches(RELEASE, track, "Somebody Else"))


class TestArgs(unittest.TestCase):
    def test_years(self):
        self.assertEqual(discogs.parse_years("1996-1998"), "1996-1998")
        with self.assertRaises(Exception):
            discogs.parse_years("96-98")

    def test_also_style_is_repeatable(self):
        args = discogs.build_parser().parse_args(
            ["search", "--style", "Deep House", "--also-style", "Ambient", "--also-style", "Dub"])
        self.assertEqual(args.also_style, ["Ambient", "Dub"])
        self.assertEqual(args.type, "master")


if __name__ == "__main__":
    unittest.main()
