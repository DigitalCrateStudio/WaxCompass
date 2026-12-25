# Sources and tools

All tools are in `scripts/`, run from the repo root, print one JSON object on stdout and progress on stderr, and cache responses under `data/cache/`. Run any with `--help`. None of them spends web-search budget.

## Tracklists: `nts.py` and `mixesdb.py`

```
python3 scripts/nts.py neighbours --artist NAME [--track TITLE] [--alias NAME ...] [--any-artist] [--window 3] [--max-episodes 100]
python3 scripts/mixesdb.py neighbours --artist NAME [--track TITLE] [--alias NAME ...] [--any-artist] [--window 3] [--max-pages 60]
```

- `--alias` repeats: pass every name and spelling the artist uses ("Mr. YT", "Mr YT", "Missing Project"). MixesDB search is an exact phrase match, so spelling variants matter there.
- `--track` limits to plays of one track. Add `--any-artist` to count that title by anyone (covers and other versions).
- Output: `tracklists` (each play with `host`, `date`, `url`, `before`, `after`), `cooccurrence` (artists within the window, with `lists` = number of distinct tracklists, `hosts`, `tracks`), `hosts` (who plays the seed most), `notes`.
- All counts are distinct tracklists, not plays. Rank by `lists` and by how many different `hosts` are behind it.
- Artist matching is exact on the credited name, which avoids false positives from similarly named artists. The cost: do not pass an artist's real name as an alias if another person shares it (a same-named game composer polluted one run).
- Zero results usually means the credit is spelled differently on the site, not that nobody plays the artist: NTS credits "Carlos Aguirre Trío", not "Carlos Aguirre Grupo". Look at the raw search (`https://www.nts.live/api/v2/search?q=NAME&version=2&types[]=track`) to see how the artist is credited, then pass those spellings as `--alias`.
- NTS `host` is the show name; for shared slots ("Guests") the DJ's name is in the tracklist's `title`. MixesDB hosts come from the page title, so back-to-back sets appear as "A, B".
- NTS covers 2013 onward and is strongest for electronic, jazz, soul and global music. MixesDB covers DJ sets back to the 1990s, mostly electronic. A seed with no plays on either gets nothing from this prong: say so and lean on the others.
- Not available: 1001tracklists (blocks automated access). Other stations (dublab, Worldwide FM, The Lot Radio) have no usable tracklist API; reach them through web search when a host there matters.

## Fan collections: `bandcamp_fans.py`

```
python3 scripts/bandcamp_fans.py --url ALBUM_URL [--url ...] [--max-fans 150] [--min-count 2] [--seed-name ALIAS ...]
```

- Pass every Bandcamp page for the seed (artist, own label, reissue label). `--seed-name` marks aliases as the seed's own so they land in `seed_related`, not in the results.
- Output: `items` (releases with `fans` count and `kind` owned/wishlist/mixed), `artists` (artists recurring across fans), `followed_artists`, `seed_related`, `notes`.
- Limits, stated in `notes`: only the first batch of supporters shown on a page, and only each fan's roughly 20 most recent purchases. Counts therefore favour recent releases. With 25 fans the counts are thin (top items at 2); use 100 or more for a usable signal.
- It reads public pages only and waits 1.5 seconds between requests. Do not work around its limits.

## Discogs: `discogs.py`

Needs a token in `DISCOGS_TOKEN` or `~/.config/discogs/token`; without one the tool explains how to create it. Read-only: never print the token, never call collection or wantlist endpoints. 60 requests a minute; the tool throttles and backs off.

```
python3 scripts/discogs.py artist "NAME"
python3 scripts/discogs.py releases ARTIST_ID [--aliases]
python3 scripts/discogs.py label "NAME|ID" [--from YEAR] [--to YEAR] [--details] [--max 150]
python3 scripts/discogs.py search --style S [--also-style S ...] [--year Y | --years A-B] [--country C] [--type master|release] [--pages N] [--min-want N]
python3 scripts/discogs.py release ID [--master]
python3 scripts/discogs.py verify --artist A --track T [--release R] [--year Y] [--candidates 5]
```

- `artist` returns aliases, groups and up to five alternative matches: check you have the right one before going on.
- `releases --aliases` is the fastest way to find remixes, compilation appearances and aliases a web profile missed.
- `label --details` costs one request per release (about a second each); set `--max` and expect a large label to take minutes the first time.
- `search` sorts by how many people want each result. The API does not combine several styles with AND, so the tool queries `--style` and filters `--also-style` locally. A narrow combination may match only a few of the top 200: raise `--pages`, or search the rarer style first.
- Have and want counts on a master are totals across pressings; on a single release they are for that pressing only. Compare like with like, and dedupe by master before ranking on want-to-have, since represses inflate it.
- `release` includes the `videos` list: YouTube links chosen by Discogs contributors, more reliable than a search result.
- `verify` returns `confirmed`, `release found, track not in tracklist` or `not found`, with the matched release and a matching video if one is listed.

## Live neighbourhoods: `explore.py`

The listening page's Explore panel calls this; it is also handy in research. Output is a "view": a title and a list of finds with have/want counts, a context line and a video where Discogs lists one.

```
python3 scripts/explore.py record RELEASE_ID          # every track on a release, with matching videos
python3 scripts/explore.py artist RELEASE_ID|NAME     # artist + aliases + groups, most wanted first
python3 scripts/explore.py label RELEASE_ID|NAME      # label catalogue, most wanted first (exact label id via the release)
python3 scripts/explore.py sets "ARTIST" "TITLE"      # NTS + MixesDB sets that played it, 2 tracks either side
python3 scripts/explore.py host NTS_SLUG              # a show's 3 newest episodes, full tracklists
python3 scripts/explore.py newest LABEL_NAME|ID       # a label's newest records
```

`artist` and `label` use the exact-id listings (`/artists/{id}/releases`, `/labels/{id}/releases`), which carry community have/want counts, so they never mix up two artists with one name the way a name search does. Prefer a numeric label id when the name is ambiguous (`BPM (16)` vs the Japanese BPM, id 1817225).

## MusicBrainz (no tool; no token needed)

`https://musicbrainz.org/ws/2/artist/?query=NAME&fmt=json`, then `/ws/2/artist/MBID?inc=aliases+artist-rels+release-groups&fmt=json`, `/ws/2/label/MBID?inc=releases&fmt=json`, `/ws/2/recording/?query=…&fmt=json`. Send a descriptive User-Agent and at most one request a second. Good for identity, aliases, label catalogues and verification when there is no Discogs token; it has no style tags or demand counts.

## YouTube: `resolve_youtube.py`

```
python3 scripts/resolve_youtube.py [SEED ...] [--force] [--only ID ...] [--clear ID ...]
python3 scripts/resolve_youtube.py [SEED ...] --gaps
```

Tries the videos on the item's Discogs release, then several searches, and scores each result on title, artist, named version and track length. A confident match is saved; otherwise up to six likely ones go in `links.youtube_maybe`, and the page asks the user to choose by ear. `--gaps` also retries skipped items and replaces deleted videos. It cannot see region or label blocks (oEmbed passes them); the page catches those on playback and records them in `links.youtube_blocked`. Don't fetch `youtube.com/watch` pages in bulk: about 280 quick requests got this rate-limited. Read every printed title and length afterwards. Typical wrong matches: a different track by the same artist, a one-minute label trailer, a live version, a full-album upload when a track was wanted (acceptable for album picks), another volume of a compilation. Fix by making `play` more specific and rerunning with `--only ID`, or remove a bad match with `--clear ID` so the item falls back to its search link. Prefer a video from the Discogs release when `verify` returned one: set `links.youtube_id` directly.

## Web search and page fetches

A limited budget shared by every agent in the session; eight parallel agents exhausted it in one run. Spend it on what the tools cannot answer: reviews and shop notes (Resident Advisor, Bandcamp Daily, The Quietus, Pitchfork, Boomkat, Piccadilly, Rush Hour, Juno), interviews, academic analyses of a track, and non-English sources (search in the seed's own language too). Many review sites refuse direct fetches; a search snippet is weaker evidence than a page read, so mark it.

## Checking and summarising: `recs.py`

```
python3 scripts/recs.py validate [SEED ...]
python3 scripts/recs.py list
python3 scripts/recs.py feedback [--seed S]
python3 scripts/recs.py context                       # steering, open queue requests, follows
python3 scripts/recs.py requests [--all]              # the dig-from-here queue
python3 scripts/recs.py requests --done ID --result "what you added"
python3 scripts/recs.py library
```
