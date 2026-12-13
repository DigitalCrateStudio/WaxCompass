"""Offline tests for scripts/bandcamp_fans.py, using small synthetic HTML fixtures (invented fans)."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import bandcamp_fans as bc  # noqa: E402

FIXTURES = HERE / "fixtures"
ALBUM_URL = "https://seedartist.bandcamp.com/album/first-light?from=search"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def seed_from_album():
    info = bc.parse_release_page(fixture("bandcamp_album.html"), ALBUM_URL)
    return {
        "urls": {info["url"]},
        "band_ids": set(info["band_ids"]),
        "hosts": {info["host"]},
        "names": {bc.norm(n) for n in info["names"]},
    }


def fan(owned=(), wishlist=(), following=()):
    def item(entry):
        artist, title, url, band_id = entry
        return {"artist": artist, "title": title, "url": url, "band_id": band_id}
    return {
        "username": "x", "collection_count": None,
        "owned": [item(e) for e in owned], "wishlist": [item(e) for e in wishlist],
        "following": [{"name": n, "url": u, "band_id": b} for n, u, b in following],
    }


class TestReleasePage(unittest.TestCase):
    def test_seed_facts(self):
        info = bc.parse_release_page(fixture("bandcamp_album.html"), ALBUM_URL)
        self.assertEqual(info["url"], "https://seedartist.bandcamp.com/album/first-light")
        self.assertEqual((info["artist"], info["title"]), ("Seed Artist", "First Light"))
        self.assertEqual(info["band_ids"], [500, 600])
        self.assertEqual(info["host"], "seedartist.bandcamp.com")

    def test_supporters_from_embedded_json(self):
        fans, more = bc.parse_supporters(fixture("bandcamp_album.html"))
        self.assertEqual([f["username"] for f in fans], ["fan_beta", "fan_alpha", "fan_gamma"])
        self.assertEqual(fans[0]["name"], "Fan Beta")
        self.assertEqual(fans[0]["url"], "https://bandcamp.com/fan_beta")
        self.assertTrue(more)

    def test_supporters_fallback_to_links(self):
        fans, more = bc.parse_supporters(fixture("bandcamp_album_no_blob.html"))
        self.assertEqual([f["username"] for f in fans], ["fan_beta", "fan_alpha", "fan_gamma"])
        self.assertFalse(more)

    def test_page_without_supporters(self):
        self.assertEqual(bc.parse_supporters("<html><body>nothing</body></html>"), ([], False))


class TestFanPage(unittest.TestCase):
    def test_parse(self):
        page = bc.parse_fan_page(fixture("bandcamp_fan.html"))
        self.assertEqual(page["username"], "fan_alpha")
        self.assertEqual([i["title"] for i in page["owned"]], ["Deep Water", "Second Light", "First Light"])
        self.assertEqual(page["owned"][0]["url"], "https://otherartist.bandcamp.com/album/deep-water")
        self.assertEqual([i["artist"] for i in page["wishlist"]], ["Quiet Person"])
        urls = {b["name"]: b["url"] for b in page["following"]}
        self.assertEqual(urls["Other Artist"], "https://otherartist.bandcamp.com")
        self.assertEqual(urls["Custom Domain Band"], "https://music.example.org")

    def test_not_a_fan_page(self):
        self.assertIsNone(bc.parse_fan_page(fixture("bandcamp_album.html")))


class TestHelpers(unittest.TestCase):
    def test_clean_url(self):
        self.assertEqual(bc.clean_url("https://A.bandcamp.com/album/x/?from=fanpub#t"), "https://a.bandcamp.com/album/x")

    def test_artist_parts(self):
        self.assertEqual(bc.artist_parts("Alpha, Mr.Seed & Beta feat. Gamma"), {"alpha", "mr seed", "beta", "gamma"})
        self.assertEqual(bc.artist_parts("Seed Artist / Other"), {"seed artist", "other"})
        self.assertEqual(bc.artist_parts(""), set())


class TestTally(unittest.TestCase):
    def test_fixture_fan(self):
        seed = seed_from_album()
        result = bc.tally([bc.parse_fan_page(fixture("bandcamp_fan.html"))], seed, min_count=1)
        titles = [i["title"] for i in result["items"]]
        self.assertEqual(sorted(titles), ["Deep Water", "Fog Lines"])  # seed page itself excluded
        self.assertEqual([r["title"] for r in result["seed_related"]], ["Second Light"])
        self.assertEqual([b["name"] for b in result["followed_artists"]], ["Custom Domain Band", "Other Artist"])

    def test_counts_kinds_and_threshold(self):
        seed = {"urls": set(), "band_ids": {500}, "hosts": {"seedartist.bandcamp.com"}, "names": {"seed artist"}}
        a = ("Artist A", "Record A", "https://a.bandcamp.com/album/ra", 1)
        b = ("Artist B", "Record B", "https://b.bandcamp.com/album/rb", 2)
        c = ("Artist C", "Record C", "https://c.bandcamp.com/album/rc", 3)
        fans = [
            fan(owned=[a, b], following=[("Artist A", "https://a.bandcamp.com", 1)]),
            fan(owned=[a], wishlist=[b, c], following=[("Artist A", "https://a.bandcamp.com", 1)]),
            fan(owned=[a], wishlist=[a]),  # the same fan counts once
            fan(wishlist=[c]),
        ]
        result = bc.tally(fans, seed, min_count=2)
        rows = {r["title"]: (r["fans"], r["kind"]) for r in result["items"]}
        self.assertEqual(rows, {"Record A": (3, "owned"), "Record B": (2, "mixed"), "Record C": (2, "wishlist")})
        self.assertEqual(result["items"][0]["title"], "Record A")
        self.assertEqual({r["name"]: r["fans"] for r in result["artists"]}, {"Artist A": 3, "Artist B": 2, "Artist C": 2})
        self.assertEqual(result["followed_artists"], [{"name": "Artist A", "url": "https://a.bandcamp.com", "fans": 2}])
        self.assertEqual(bc.tally(fans, seed, min_count=3)["items"], [{"artist": "Artist A", "title": "Record A",
                                                                     "url": "https://a.bandcamp.com/album/ra",
                                                                     "fans": 3, "kind": "owned"}])

    def test_seed_artist_and_label_are_separated(self):
        seed = {"urls": {"https://seedartist.bandcamp.com/album/first-light"}, "band_ids": {500},
                "hosts": {"seedartist.bandcamp.com"}, "names": {"seed artist"}}
        own_label = ("Labelmate", "Label Comp", "https://ownlabel.bandcamp.com/album/comp", 700)
        collab = ("Someone, Seed Artist", "Collab", "https://ownlabel.bandcamp.com/album/collab", 700)
        same_account = ("Side Project", "Side", "https://seedartist.bandcamp.com/album/side", 500)
        seed_page = ("Seed Artist", "First Light", "https://seedartist.bandcamp.com/album/first-light", 500)
        various = ("Various Artists", "Sampler", "https://x.bandcamp.com/album/sampler", 9)
        fans = [fan(owned=[own_label, collab, same_account, seed_page, various],
                    following=[("Own Label", "https://ownlabel.bandcamp.com", 700)])] * 2
        result = bc.tally(fans, seed, min_count=2)
        self.assertEqual([i["title"] for i in result["items"]], ["Sampler"])
        reasons = {r["title"]: r["reason"] for r in result["seed_related"]}
        self.assertEqual(reasons, {"Collab": "seed artist", "Label Comp": "seed label", "Side": "seed account"})
        self.assertEqual(result["seed_label_hosts"], ["ownlabel.bandcamp.com"])
        self.assertEqual(result["followed_artists"], [])
        self.assertEqual(result["artists"], [])  # only known through seed-related releases

    def test_empty(self):
        result = bc.tally([], {"urls": set(), "band_ids": set(), "hosts": set(), "names": set()})
        self.assertEqual(result, {"items": [], "seed_related": [], "artists": [], "followed_artists": [],
                                  "seed_label_hosts": []})


if __name__ == "__main__":
    unittest.main()
