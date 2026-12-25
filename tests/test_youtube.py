"""Offline tests for video matching."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import resolve_youtube as ry  # noqa: E402


def video(title, channel="", length="6:00"):
    return {"id": "AAAAAAAAAAA", "title": title, "channel": channel, "length": length}


class ScoreTest(unittest.TestCase):
    def sure(self, v, artist, title, **kw):
        return ry.score(v, artist, title, **kw) >= ry.SURE

    def test_artist_may_be_in_the_title_or_the_channel(self):
        self.assertTrue(self.sure(video("Basalt - Passing Time"), "Basalt", "Passing Time"))
        self.assertTrue(self.sure(video("Passing Time", "Basalt - Topic"), "Basalt", "Passing Time"))
        self.assertFalse(self.sure(video("Passing Time", "Someone Else"), "Basalt", "Passing Time"))

    def test_another_track_by_the_artist_does_not_count(self):
        self.assertEqual(ry.score(video("Yabemilk - flow at time"), "Yabemilk", "Evening Staff"), 0)

    def test_the_wrong_mix_is_offered_but_not_assumed(self):
        title = "Exhalation (DJ Sprinkles' Deep Breath Mix)"
        plain = video("Parallax Beat Brothers - Exhalation")
        self.assertGreater(ry.score(plain, "Parallax Beat Brothers", title), 0)
        self.assertFalse(self.sure(plain, "Parallax Beat Brothers", title))
        self.assertTrue(self.sure(video("Parallax Beat Brothers - Exhalation (DJ Sprinkles Deep Breath Mix)"),
                                  "Parallax Beat Brothers", title))

    def test_length_counts_for_and_against(self):
        v = video("Basalt - Passing Time", length="11:05")
        self.assertGreater(ry.score(v, "Basalt", "Passing Time", 665), ry.score(v, "Basalt", "Passing Time", 240))

    def test_accents_and_non_latin_titles(self):
        self.assertTrue(self.sure(video("MARIA CREUZA - ODUM"), "Maria Creuza", "Odum"))
        self.assertTrue(self.sure(video("7FO - Ougon No Yuge"), "7FO", "黄金の湯気 (Ougon No Yuge)"))

    def test_whole_record_is_only_ever_a_suggestion(self):
        v = video("Kiyoshi Izumi - Orange Sunshine [Full Album]", length="1:13:47")
        s = ry.score(v, "Kiyoshi Izumi", "Humming Way", album="Orange Sunshine")
        self.assertTrue(0 < s < ry.SURE)


class RecordTest(unittest.TestCase):
    TRACKS = [{"title": "One", "duration": "5:00"}, {"title": "Two (Dub)", "duration": "6:00"},
              {"title": "Two (Dream Mix)", "duration": "7:00"}]

    def test_finds_this_version_on_the_record(self):
        self.assertEqual(ry.place_in_record(self.TRACKS, "Two (Dream Mix)"), (420, 660, 1080))
        self.assertEqual(ry.place_in_record(self.TRACKS, "Missing"), (None, None, None))

    def test_no_start_without_every_length(self):
        tracks = [{"title": "One", "duration": ""}] + self.TRACKS[1:]
        self.assertEqual(ry.place_in_record(tracks, "Two (Dub)"), (360, None, None))

    def test_start_needs_an_upload_as_long_as_the_record(self):
        self.assertEqual(ry.start_in("18:05", 660, 1080), 660)
        self.assertIsNone(ry.start_in("30:00", 660, 1080))
        self.assertIsNone(ry.start_in("7:00", 660, 1080))

    def test_queries_have_no_repeats(self):
        qs = ry.queries("As One (Kirk Degiorgio)", "Reflections", "As One Reflections", "Reflections, 1994, New Electronica")
        self.assertEqual(len(qs), len(set(q.lower() for q in qs)))
        self.assertIn("As One Reflections", qs)


if __name__ == "__main__":
    unittest.main()
