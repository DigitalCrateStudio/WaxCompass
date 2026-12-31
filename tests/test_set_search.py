"""Offline examples for the set search. No user data or web requests."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import explore
import set_search
from tracklists import title_matches, version_matches


def song(a, t):
    return dict(artist=a, title=t)


def record(label, *tags):
    return dict(labels=[dict(name=label)], styles=list(tags))


class SetSearch(unittest.TestCase):
    def test_recording_names(self):
        self.assertTrue(title_matches("One / Two", "One / Two"))
        self.assertTrue(version_matches("One/Two", "One / Two"))
        self.assertFalse(version_matches("Two", "One / Two"))
        self.assertTrue(version_matches("Loop - Part I", "Loop (Part I)"))
        self.assertFalse(version_matches("Loop - Part III", "Loop (Part I)"))
        self.assertTrue(version_matches("Song (A 13 Mix)", "Song (A13 Mix)"))
        self.assertFalse(version_matches("Song", "Song (A13 Mix)"))
        self.assertTrue(version_matches("Loop", "Loop (Original Mix)"))
        self.assertFalse(version_matches("Loop (Club Mix)", "Loop (Original Mix)"))

    def test_same_episode_and_wrong_mix(self):
        near = [song("Act "+str(i),str(i)) for i in range(4)]
        show = dict(host="One",date="2001-01-01",url="a",tracks=near[:2]+[song("Band","Track (One)")]+near[2:])
        other = dict(show,url="b",host="Two")
        wrong = dict(show,url="c",tracks=near+[song("Band","Track (Two)")])
        with patch("nts.search_episodes",return_value={}), patch("nts.fetch_tracklists",return_value=([show],0)), \
                patch("mixesdb.search_pages",return_value=[]), patch("mixesdb.fetch_tracklists",return_value=([wrong,other],0)):
            view=explore.sets("Band","Track (One)",exact=True)
        self.assertEqual(view["matches"],1)
        self.assertEqual(len(view["finds"]),4)
        self.assertTrue(all(x["sets"]==1 for x in view["finds"]))

    def test_show_weak_clues_separately(self):
        picks=[song("First","One"),song("Second","Two")]
        both=song("Both","Together")
        only=song("Once","Before")
        result=set_search.rank(picks,[dict(finds=[both,only,only]),dict(finds=[both])],[{},{}],{},[],{})
        self.assertEqual([r["track"] for r in result["shared"]],[both])
        self.assertEqual(result["shared"][0]["via"],[0,1])
        self.assertEqual(result["related"],[])
        self.assertEqual([r["track"] for r in result["neighbours"]],[only])

    def test_research_and_release_overlap(self):
        picks=[song("First","One"),song("Second","Two")]
        candidates=[dict(song("Name "+str(i),"New"),id=str(i),why=why,
                         links={"discogs":"https://www.discogs.com/release/42"})
                    for i,why in enumerate(["From an earlier session","Wistful synth melodies","Soft pads"])]
        groups=[dict(seed={"name":"First"},file="test",items=candidates)]
        result=set_search.rank(picks,[dict(finds=[]),dict(finds=[])],[{},record("Label","IDM")],
            {42:record("Label","IDM")},groups,{"test/2":{"rating":"no"}},["hazy"])
        self.assertEqual([r["track"]["artist"] for r in result["shared"]],["Name 1","Name 0"])
        self.assertEqual(result["shared"][0]["via"],[0,1])

    def test_duplicate_or_empty_search(self):
        for picks in [[],[song("A","")],[song("A","One"),song("A","One (Original Mix)")]]:
            with self.assertRaises(ValueError):
                set_search.search(picks,[],{},online=False)
