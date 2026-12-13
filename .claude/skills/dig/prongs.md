# The prongs

Each prong is an independent way of finding candidates. Run them separately so their agreement means something: do not show one prong's results to another.

Every prong returns a table: artist, track or release (year, label), the signal that led there, a listening link if found, a tier guess (obvious, deeper, long shot), and a confidence mark for whether the release exists as stated (**page read**, **snippet only**, **from memory**). End with a top ten.

Brief every subagent with: the verified seed profile, the qualities the user loves and what they don't care for, the too-obvious list and whether to include it, which tools to use, and "never invent a release; drop what you cannot confirm".

## Tracklists (DJ and curator co-occurrence)

Someone who plays the seed is a stand-in for a friend with the same taste; what they play beside it is their recommendation.

1. Run `python3 scripts/nts.py neighbours --artist "…" [--alias "…"] [--track "…"]` and the same for `scripts/mixesdb.py`. Include every alias from the profile.
2. Read `cooccurrence` (artists within three positions of the seed, counted across distinct tracklists) and `hosts` (who plays the seed repeatedly).
3. Rank by number of independent tracklists and hosts, not raw plays: one DJ repeating a pairing is one opinion.
4. For the two or three hosts who play the seed most ("taste twins"), look at one or two more of their recent tracklists for further matches.
5. If the user dislikes part of the seed's genre, split neighbours into that genre and everything else, and rank the rest.

Report the taste-twin hosts with URLs: following them is a recommendation in itself.

## Fan collections

1. Find the seed's Bandcamp pages (artist page, label page, reissue label page) from the profile.
2. Run `python3 scripts/bandcamp_fans.py --url … --url …`.
3. Rank by how many distinct fans own each item. A public fan page shows only about the 20 most recent purchases, so new releases are over-counted: an older record that still recurs deserves extra weight, and this year's most-owned item may just be this year's hype.
4. Note labels and artists that many fans follow.

No Bandcamp presence means no data for this prong; say so and skip it.

## Scene graph

Follow the edges out from the seed's releases, scoring each candidate against the qualities the user loves and not against how closely it is connected:

- labelmates from the same years, and the catalogue numbers either side of the seed's releases
- parent labels and sublabels
- other artists on the same compilations, and those artists' own releases
- who remixed the seed and whom the seed remixed
- labels that later reissued the seed: reissue labels are curators with consistent taste, so their other titles are candidates
- people working in the same sound now

Tools: `scripts/discogs.py artist|releases|label` when there is a token; the MusicBrainz API without one; label and record-shop pages.

## Sound match

Ignore who is connected to whom. Start from how reviewers and shops describe the seed, and find records described the same way, from any country or era, including recent producers with no link to the seed. Quote the phrase that justifies each match, with its source. Split the search into threads (same era elsewhere, the seed's country, working now, each alias's sound) and label each candidate with its thread.

This prong leans on web search, so give it most of the search budget.

## Mechanics (single-track seeds)

Pin down what is technically going on in the track, with sources: meter and how the bar divides, scale and melody shape, harmony, instrumentation, the regional or historical forms it draws on. Then search on those mechanisms in any tradition: the same uneven meter under a folk tune, the same scale, the same voice-and-instrument doubling, the source forms themselves. This finds matches nobody would label as similar. Mark analyses you could not source as your own reading.

## Discogs dig (deep mode; needs a token)

1. `discogs.py artist` then `releases --aliases`: the full picture of the seed, including remixes and compilation appearances the profile missed.
2. `discogs.py label … --details` for the seed's labels within its active years: which neighbours share its styles and are rated highly.
3. `discogs.py search --style … --also-style … --years …`: the same style combination and era outside those labels, sorted by how many people want each record. Repeat for the seed's country, and for recent years to find current producers.
4. Rank by rating (at least 20 votes) together with the want-to-have ratio: a record far more people want than own is sought after.
5. `discogs.py release ID` for the shortlist only, to get ratings and the YouTube videos listed on the release.

## Verification (always last, not a prong)

One pass over the final shortlist: `discogs.py verify --artist … --track …` for each pick. Correct the album, year, label and credits; take the listening link from the release's video list when one matches. Report every correction and everything that could not be confirmed.
