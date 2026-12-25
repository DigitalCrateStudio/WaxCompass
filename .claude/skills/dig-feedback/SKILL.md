---
name: dig-feedback
description: Read the user's ratings from the listening page, update their taste profile, and plan or run the next round of recommendations. Use when the user says they have rated or listened to recommendations, asks what their ratings show, asks for "more like the ones I loved", or at the start of a session when data/feedback/ratings.json has changed since the taste profile was last updated.
---

# Learn from ratings

Ratings are the only ground truth this project has. The point of this skill is to turn them into better recommendations next time, not to report statistics.

## 1. Read

1. `python3 scripts/recs.py feedback` gives ratings broken down by research method, by tier and by whether one or several methods agreed, plus every rated item with its note.
2. Read `data/taste-profile.md`. Create it from the template at the end of this file if it does not exist.

Ratings on the `explore` list (keys `explore/x-...`) are finds the user rated while wandering in the Explore panel or the Following tab. Their evidence names (`Explore: same record`, `Explore: artist`, `Explore: label`, `Explore: DJ sets`, `Explore: following`) show which directions the user enjoys wandering in; their `why` says where each was found. A love there is a strong signal, because the user chose to go that way: consider it as a seed or follow-up.

Rating meanings: `love` and `like` are discoveries. `knew_like` means the method was on target but the pick was not new. `knew_no` is a confident miss. `no` is a first-listen miss. `close` is a near miss: the method found the right neighbourhood but something is off (tempo, production, vocal, mood). Treat it as evidence about direction, not a hit; compare each `close` pick with the loves nearest to it to work out what differs, and ask about it when there is no note. `reasons` are one-tap words the user chose for a rating, and `by_reason` tallies them: read them like short notes, and look for a reason that recurs across lists. `by_listening` compares ratings made with the names hidden and shown; a clear gap over 20 or more hidden ratings suggests names or explanations are swaying them. Under `needle_drop`, `set_aside` picks caught the user's ear and are worth asking about; `heard_and_passed` is at most a faint sign of indifference, never a miss. Notes outrank counts: one sentence about why something missed is worth more than ten ratings.

## 2. Work out what the ratings show

With fewer than about eight ratings for a seed, say what you see but do not draw conclusions about methods; ask for more ratings or work from the notes.

- **Which methods find discoveries.** Compare `discovery_rate` (loves and likes over rated) across methods. A method with a high `hit_rate` but a low `discovery_rate` is accurate but only finds what the user already knows: push it deeper (rarer records, lower have counts, smaller hosts) instead of dropping it.
- **How much of the scene the user already knows.** Many `knew_like` ratings in the closest tiers mean the obvious neighbours should be left out from now on for this kind of seed.
- **What the loves share and what the misses share.** Look across loved items for common qualities (era, tempo, texture, voice, mood, region, label, a particular host) and the same for misses. Name the pattern concretely and treat it as a hypothesis until a second round confirms it.
- **Where the edges are.** Long-shot ratings show how far from the seed the user will follow, and in which direction.
- **Single ratings are weak evidence.** Do not ban an artist, label or method over one `no`.

## 3. Update the taste profile

Edit `data/taste-profile.md`. Keep it short enough to read at the start of every session. Record:

- what the user loves and dislikes, in their own words where they gave notes, with the date
- your interpretations, labelled as yours
- per-method findings ("tracklists: accurate but mostly known; go deeper")
- standing preferences they have stated (how obscure, formats, model to use for research)
- artists, labels and hosts to follow up, and those to stop suggesting

Replace conclusions that later ratings contradict; do not just append.

## 4. Next round

Tell the user in a few sentences what you learned, then offer or run the next step:

- **More from a seed**: rerun the methods that produced discoveries, steered by the profile, starting from `data/research/backlog.md`. Add items to the existing `data/recs/<seed>.json` with new ids; never change existing ids.
- **Use a loved pick as a new seed**: often the best next move, because it moves the centre of the search toward the user's taste. Run the `dig` skill on it.
- **Follow a taste twin**: if picks from one radio host or label keep landing, mine that host's or label's other output directly.

## Taste profile template

```markdown
# Taste profile

Updated YYYY-MM-DD.

## Seeds and what they love about each

## Standing preferences
(how obscure, formats, what to leave out, model for research agents)

## What the ratings show
(per method; what loves share; what misses share; your interpretations labelled as such)

## Follow up / stop suggesting
```
