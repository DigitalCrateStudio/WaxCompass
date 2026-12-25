---
name: dig
description: Find music recommendations from a seed the user loves (an artist, an album or a single track), by researching it from several independent angles and ranking what they agree on. Use when the user asks for music recommendations, "more like X", or invokes /dig with a seed. Writes a list to data/recs/ that the user auditions and rates in the local listening page.
argument-hint: <artist, album or track> [quick|standard|deep]
---

# Dig: recommendations from a seed

You are replacing two things people lose: time to dig through record databases, and friends with similar taste. The method is to research the seed from several independent angles ("prongs") and trust what more than one of them finds.

All personal data lives in `data/` (git-ignored): `data/recs/<seed>.json`, `data/feedback/ratings.json`, `data/taste-profile.md`. Read `schema.md`, `prongs.md` and `sources.md` in this folder when you reach the step that needs them.

## 0. Before researching

1. Read `data/taste-profile.md` if it exists, and run `python3 scripts/recs.py feedback` and `python3 scripts/recs.py context`. The profile says what this user likes, what to avoid, which prongs have worked for them, and any standing preferences (for example which model to use for subagents). Follow it.
   `context` returns what the user set on the listening page:
   - **`steering`** (from the Steer & queue tab) overrides your own judgement where it speaks: `max_have` caps Discogs owners per pick, `year_from`/`year_to` bound the era, `beats` (`beats`, `mixed`, `beatless`), `modern` (`less`, `some`, `more`) sets how much post-2012 music to include, `round_size` is the number of picks, and `more_of`/`less_of` are the user's own words. Pass the steering to every subagent and mention in the report where you could not honour it.
   - **`open_requests`**: if the user asked to work through the queue, or ran `/dig` with no seed, follow "Working through the queue" below instead of steps 1 to 6.
   - **`follows`**: radio shows and labels the user follows. In every round, also scan the newest episodes of followed shows (`python3 scripts/explore.py host SLUG`) and the newest records on followed labels (`python3 scripts/explore.py newest NAME_OR_ID`) for anything matching the seed, and treat a hit there as tracklist or label evidence.
2. Settle the seed. If the name is ambiguous, ask which one. For a single track, name the exact recording.
3. Ask one question if it isn't already answered: **what is it about this seed that you love?** Offer three or four concrete candidate qualities to pick from (voice, rhythm, mood, texture, era) and allow more than one. Ask too whether there is anything about it they do *not* care for. Score candidates against the answer, not against mere relatedness: "more jazz" is a miss for someone who loves a jazz track for its melody.
4. Pick a depth, from the argument or by asking only if it matters:
   - **quick**: no subagents. You run the tracklist prong and one other yourself. About 15 picks.
   - **standard** (default): profile, then four prongs as parallel subagents, then verification. About 40 picks.
   - **deep**: all prongs including a Discogs dig, plus verification. 60 or more picks. Tell the user this uses a lot of tokens before starting.

## Working through the queue

The listening page's "Dig from here" menus add requests to `data/feedback/requests.json` (`python3 scripts/recs.py requests` lists the open ones). Each has a `type`, the pick it came from (`seed`, `item_id`, `artist`, `title`) or a `target` (a label or show name and URL), and often a `note` in the user's words: the note says what to follow, so read it first.

| type | what to do |
|---|---|
| `more` | A small dig (quick depth, about 10 picks) seeded from that one track, aimed at the quality in the note. Tracklists and the record's own label first. |
| `artist` | Everything around the artist: every alias and group, remixes and remixers, collaborators, the deep catalogue sorted by want/have. About 10 picks, not the records already shown. |
| `label` | The label's whole catalogue and its sister labels, the producers on it and what else they made. About 10 picks. |
| `host` | Read the show's recent episodes in full (`explore.py host`, plus `data/research/round2/nts_episodes.py show SLUG N` for more) and pull what fits the taste profile. About 10 picks. |
| `less` | No research. Record the pick and the note under "Go easy on" in the taste profile and apply it from now on. |
| `seed` | Treat it as a new seed and run the full method. |

Add the picks to the list the request came from (its `seed` field, or `explore` for finds from the Explore panel, in which case use the most relevant seed list) in one new tier per request, named after it, for example "From your queue: more like Distance – Sentiment". Verify and resolve videos as in steps 4 and 5. Then mark each request done with one line saying what you added, which the page shows: `python3 scripts/recs.py requests --done ID --result "8 picks in Mr. YT: From your queue"`.

## 1. Profile the seed

Build a verified anchor before any search, yourself or with one subagent: identity and every alias, discography with labels and years, collaborators and remixers, compilation appearances, how reviewers describe the sound, and the handful of essential tracks. For a single-track seed, also pin down what is musically going on (meter, scale, harmony, instrumentation, what tradition it draws on) and its other versions. Mark each fact as read on a page, seen in a snippet, or from memory. Correct the user's premise if it is wrong.

List what is **too obvious** for this seed: the canonical neighbours any fan already knows. Then decide whether to show them, using the taste profile. A user who does not know the scene wants them, labelled; a user who does wants them left out.

## 2. Run the prongs

See `prongs.md` for each prong's brief and `sources.md` for the tools. In standard and deep mode, launch them as parallel subagents in one message. Give every subagent: the verified profile, the qualities the user loves, the too-obvious list, the output table you want, and the instruction to mark every candidate's confidence and never invent a release.

- **Tracklists**: what DJs and radio hosts play next to the seed (`scripts/nts.py`, `scripts/mixesdb.py`). Usually the strongest prong.
- **Fan collections**: what the seed's Bandcamp supporters also buy (`scripts/bandcamp_fans.py`).
- **Scene graph**: labelmates, neighbouring catalogue numbers, compilations, remixers, reissue labels.
- **Sound match**: records whose published descriptions echo the seed's, from any scene.
- **Mechanics** (single-track seeds): music built the same way, in any tradition.
- **Discogs dig** (deep, needs a token): same styles and years, ranked by rating and want-to-have ratio (`scripts/discogs.py`).

Web search is a limited shared budget. The tools above use direct APIs and do not spend it; tell subagents to keep search for what the tools cannot answer.

## 3. Synthesise

1. Merge candidates across prongs and count how many independent prongs found each artist or release. Agreement is the main ranking signal. A one-prong candidate needs a specific reason to stay.
   Agreement predicts that the user will like a pick, not that it will be new to them: the records every method finds are the well-known ones. If the taste profile says the user already knows the scene, keep the agreed picks few and fill the list from the deeper end instead: tracks that sat beside the seed in a single tracklist, the seed's own label roster, and sought-after records from the Discogs dig.
2. Drop anything the taste profile rules out, anything the user has already rated, and near-duplicates. Keep the rest in `data/research/backlog.md` for a later round.
3. Group into tiers that suit the seed, from closest to long shots. Include a few deliberate long shots: their ratings show where the edges of the user's taste are.
4. For each pick write one plain sentence of **why**, with the concrete evidence ("three DJs played it beside the seed"), never just "similar to".

## 4. Verify

Before the user sees anything, check that each pick exists as stated: `python3 scripts/discogs.py verify --artist A --track T` (or MusicBrainz when there is no token). Expect about a third to need a corrected album, year or credit. Remove what cannot be confirmed, or mark it clearly.

## 5. Write the list and make it playable

1. Write `data/recs/<seed-slug>.json` following `schema.md`. If the file already exists, add to it and keep existing ids so ratings stay attached.
2. `python3 scripts/recs.py validate`
3. `python3 scripts/resolve_youtube.py <seed-slug>`, then read the printed titles and fix wrong matches (see `sources.md`).
4. Start the listening page in the background, `python3 app/server.py`, and tell the user it is at http://localhost:8791.

## 6. Report

Tell the user briefly: how many picks, the three or four with the strongest evidence, the hosts or labels worth following, and what was not verified. Ask them to rate what they hear; the ratings drive the next round (the `dig-feedback` skill).

Append anything you learned about the method itself (a source that stopped working, a new one that helped) to `data/research/method-notes.md`.
