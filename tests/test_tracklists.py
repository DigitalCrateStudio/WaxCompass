"""Offline tests for the DJ / curator co-occurrence tools (scripts/nts.py, scripts/mixesdb.py).

Run from the repo root:  python3 -m unittest discover -s tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from mixesdb import page_meta, parse_tracklist  # noqa: E402
from tracklists import Seed, artist_matches, build_report, key, neighbours, title_matches  # noqa: E402


def t(artist, title):
    return {"artist": artist, "title": title}


def tracklist(host, url, tracks):
    return {"host": host, "title": f"{host} episode", "date": "2024-01-01", "url": url,
            "host_url": f"https://example.org/{host}", "tracks": tracks}


class ArtistMatching(unittest.TestCase):
    names = {key("Mr. YT"), key("Missing Project")}

    def test_spelling_variants_match(self):
        for a in ["Mr. YT", "Mr YT", "MR. YT", "Mr.YT", "Missing Project"]:
            self.assertTrue(artist_matches(a, self.names), a)

    def test_seed_as_one_of_several_credits(self):
        for a in ["Missing Project, Yuji Technouchi", "Mr. YT & Someone", "Someone feat. Mr. YT",
                  "Wayne Shorter vs Mr YT", "Someone x Mr. YT"]:
            self.assertTrue(artist_matches(a, self.names), a)

    def test_substring_is_not_a_match(self):
        for a in ["YT", "YT, Fimiguerrero", "Mr. YTT", "Mr. Fingers", "The Missing Projectors",
                  "Yuji Takenouchi, Junya Nakano"]:
            self.assertFalse(artist_matches(a, self.names), a)

    def test_accents_are_folded(self):
        self.assertTrue(artist_matches("Milton Nascimento & Lô Borges", {key("Lo Borges")}))


class TitleMatching(unittest.TestCase):
    def test_loose_variants(self):
        for title in ["Ponta De Areia", "“Ponta de Areia”", "Ponta de Areia - 2003 Remaster",
                      "Ponta De Areia (Live)", "01 Ponta de Areia", "Brazilian Rhyme (Aka Ponta de Areia)",
                      "Ponta De Areia ~Apenas Um Apenas Voce", "Cais / Ponta de Areia"]:
            self.assertTrue(title_matches(title, "Ponta de Areia"), title)

    def test_different_titles(self):
        for title in ["Ponta de Areias", "Areia", "Tarde Demais"]:
            self.assertFalse(title_matches(title, "Ponta de Areia"), title)

    def test_track_seed_needs_artist_unless_any_artist(self):
        strict = Seed("Milton Nascimento", track="Ponta de Areia")
        loose = Seed("Milton Nascimento", track="Ponta de Areia", any_artist=True)
        self.assertTrue(strict.matches("Wayne Shorter feat. Milton Nascimento", "Ponta De Areia"))
        self.assertFalse(strict.matches("Esperanza Spalding", "Ponta De Areia"))
        self.assertTrue(loose.matches("Esperanza Spalding", "Ponta De Areia"))
        self.assertFalse(loose.matches("Milton Nascimento", "Cais"))


class Windows(unittest.TestCase):
    seed = Seed("Seed")
    tracks = [t("A", "1"), t("Seed", "s1"), t("B", "2"), t("C", "3"), t("D", "4"), t("E", "5")]

    def test_window_clipped_at_edges(self):
        [(i, before, after)] = neighbours(self.tracks, self.seed, 2)
        self.assertEqual(i, 1)
        self.assertEqual([x["artist"] for x in before], ["A"])
        self.assertEqual([x["artist"] for x in after], ["B", "C"])

    def test_every_seed_play_is_reported(self):
        tracks = self.tracks + [t("Seed", "s2")]
        self.assertEqual([h[0] for h in neighbours(tracks, self.seed, 1)], [1, 6])


class Tally(unittest.TestCase):
    def setUp(self):
        self.seed = Seed("Mr. YT", ["Missing Project"])
        self.lists = [
            tracklist("Show One", "u1", [t("Larry Heard", "Solitude"), t("Mr. YT", "Evening"),
                                         t("Unknown Artist", "?"), t("Missing Project", "Poisson"),
                                         t("Larry Heard", "Solitude"), t("", "?"), t("Far Away", "x")]),
            tracklist("Show Two", "u2", [t("Mr YT", "Morning"), t("Larry Heard", "Burning 4 Love"),
                                         t("Kink", "Bedroom Jam")]),
            tracklist("Show One", "u3", [t("KiNK", "Bedroom Jam"), t("Missing Project", "Poisson")]),
            tracklist("Show Three", "u4", [t("YT", "Not The Seed"), t("Larry Heard", "Solitude")]),
        ]
        notes = []
        self.report = build_report("test", {}, self.lists, self.seed, 2, notes)
        self.by_artist = {c["artist"]: c for c in self.report["cooccurrence"]}

    def test_counts_distinct_tracklists(self):
        larry = self.by_artist["Larry Heard"]
        self.assertEqual(larry["lists"], 2)
        self.assertEqual(larry["hosts"], ["Show One", "Show Two"])
        self.assertEqual(larry["tracks"], [{"title": "Burning 4 Love", "count": 1},
                                           {"title": "Solitude", "count": 1}])

    def test_artist_spellings_merge_and_sort(self):
        self.assertEqual(self.by_artist["Kink"]["lists"], 2)
        self.assertEqual([c["artist"] for c in self.report["cooccurrence"]], ["Kink", "Larry Heard"])

    def test_seed_aliases_unknowns_and_outside_window_excluded(self):
        for a in ["Mr. YT", "Missing Project", "Unknown Artist", "Far Away", "YT"]:
            self.assertNotIn(a, self.by_artist)

    def test_entries_hosts_and_notes(self):
        r = self.report
        self.assertEqual(len(r["tracklists"]), 4)  # u1 has two seed plays, u4 none
        first = r["tracklists"][0]
        self.assertEqual((first["position"], first["length"]), (2, 7))
        self.assertEqual(first["seed"], {"artist": "Mr. YT", "title": "Evening"})
        self.assertEqual(r["hosts"][0], {"host": "Show One", "plays": 2, "url": "https://example.org/Show One"})
        self.assertEqual(r["notes"], ["seed not found in tracklist: u4"])


WIKITEXT = """== File details ==
{{StandardShow2h}}

== Tracklist ==
;Part 1
# [000:00] A Reminiscent Drive - New Jerusalem [F Communications - F 065, 1997]
# [008:10] [[Mr. YT]] - Morning [Generations - GEN 011, 1997]
# [012:55] ?
# Bob Cunningham - 'Lover's Theme'
;Part 2
<list>
[00] Moodymann - Conolia [KDJ]
...
[21] Larry Heard - Solitude (Live Mix) [Alleviated]
</list>

== Notes ==
# Not - A Track

[[Category:House]]
"""


class MixesDBParser(unittest.TestCase):
    def test_parses_both_tracklist_styles(self):
        self.assertEqual(parse_tracklist(WIKITEXT), [
            t("A Reminiscent Drive", "New Jerusalem"),
            t("Mr. YT", "Morning"),
            t("", "?"),
            t("Bob Cunningham", "Lover's Theme"),
            t("Moodymann", "Conolia"),
            t("Larry Heard", "Solitude (Live Mix)"),
        ])

    def test_page_without_tracklist(self):
        self.assertEqual(parse_tracklist("== Notes ==\nnothing here"), [])

    def test_page_meta(self):
        self.assertEqual(page_meta("2017-05-17 - Fish Go Deep - Go Deep Podcast 2017-10"),
                         ("2017-05-17", "Fish Go Deep"))
        self.assertEqual(page_meta("1997-02-15 - Laurent Garnier @ Tubes Club, Bordeaux"),
                         ("1997-02-15", "Laurent Garnier"))
        self.assertEqual(page_meta("1998-09 - Dylan Drazen @ The Cervix, Brooklyn"), (None, "Dylan Drazen"))


if __name__ == "__main__":
    unittest.main()
