# WaxCompass

Music recommendations that work the way they used to: by digging, and by asking people whose taste matches yours.

You give [Claude Code](https://claude.com/claude-code) something you love: an artist, an album or a single track. It researches that seed from several independent angles, keeps what more than one angle agrees on, checks that every pick is real, and hands you a page where you can play each one and say what you think. Your ratings then steer the next round.

Everything about you (your lists, ratings and taste profile) stays in a folder on your own computer.

## How it works

Each angle is a separate piece of research, so that agreement between them means something:

| Method | The question it answers | Source |
|---|---|---|
| **DJ tracklists** | What do radio hosts and DJs play right next to this? | NTS Radio, MixesDB |
| **Fan collections** | What else do the people who bought this own? | Bandcamp supporter pages |
| **Scene graph** | Who shared its labels, compilations and remixes? | Discogs, MusicBrainz |
| **Sound match** | What do reviewers describe in the same words, anywhere? | Reviews and shop notes |
| **Mechanics** | For a single track: what is built the same way musically? | Published analyses |
| **Discogs dig** | What shares its styles and era, is rated highly, and is wanted by more collectors than own it? | Discogs API |

A pick found by three methods ranks above a pick found by one. Before you see anything, a verification pass confirms each release exists and corrects the album, year and credits. In the first full run, every checked pick was real, but about a third had a wrong detail, which is why that step exists.

A DJ who plays your seed is the closest thing to a friend with your taste, so WaxCompass also tells you which hosts and labels to follow.

## What you need

- [Claude Code](https://claude.com/claude-code)
- Python 3.9 or newer (nothing to install; the tools use only the standard library)
- Optional: a free Discogs account, for the Discogs dig and for verification

## Getting started

```bash
git clone https://github.com/<owner>/waxcompass.git
cd waxcompass
claude
```

Then ask for recommendations:

```
/dig Mr. YT
/dig "Ponta de Areia" by Milton Nascimento and Wayne Shorter
/dig Broadcast quick
```

Claude will ask what it is you love about the seed, since two people can love the same record for different reasons, and that changes what counts as a good recommendation.

There are three depths:

| Depth | What runs | Roughly |
|---|---|---|
| `quick` | Tracklists plus one other method, no parallel agents | 15 picks |
| `standard` (default) | Seed profile, four methods in parallel, verification | 40 picks |
| `deep` | Every method including the Discogs dig | 60+ picks |

Standard and deep run several research agents at once and use a lot of tokens. Start with `quick` if you want to see how it goes.

## Listening and rating

```bash
python3 app/server.py
```

This opens the listening page at http://127.0.0.1:8791. Before you have any lists of your own it shows two bundled examples.

- Each seed has a tab; picks are grouped from closest matches to long shots.
- Each pick has a play button, links to YouTube, Bandcamp or Discogs, one sentence on why it was chosen, and tags for the methods that found it.
- Rate each pick: **Love it**, **Like it**, **Close, not quite**, **Not for me**, **Knew it, like it**, or **Knew it, not for me**, with an optional note. Ratings save as you click.
- The **Library** tab collects everything you loved or liked. `python3 scripts/recs.py library` prints the same list as text.

When you have rated some, tell Claude ("I've rated the Mr. YT list"). It works out which methods found your favourites, what your loves and misses have in common, and updates your taste profile. The next round starts from there, and a pick you loved makes a good next seed.

## Your data

Everything personal lives in `data/`, which git ignores, so it is never committed or pushed:

```
data/
  recs/<seed>.json        your recommendation lists
  feedback/ratings.json   your ratings and notes
  taste-profile.md        what Claude has learned about your taste
  research/               notes and candidates held for later rounds
  cache/                  saved responses from the sources
```

To keep it somewhere else (a synced folder, say), set `WAXCOMPASS_HOME` to that path. To start over, delete the folder. To move to another computer, copy it.

The listening page runs only on your machine and accepts connections only from it. Nothing is sent anywhere except the lookups the research itself makes (to NTS, MixesDB, Bandcamp, Discogs, MusicBrainz, YouTube and web search), which contain the seed and candidate names, not anything about you.

## Optional: Discogs token

1. Log in to Discogs and open https://www.discogs.com/settings/developers.
2. Click **Generate new token** and copy it.
3. Save it where the tools look for it:

```bash
mkdir -p ~/.config/discogs && pbpaste > ~/.config/discogs/token && chmod 600 ~/.config/discogs/token
```

(`pbpaste` is macOS; on Linux use `xclip -o` or paste into the file with an editor.) Or set the `DISCOGS_TOKEN` environment variable.

The token acts as your Discogs account. WaxCompass only ever makes read-only requests with it, never prints it, and does not read your collection or wantlist unless you ask.

## The tools

Each is a small standalone script that prints JSON, so you can use them without Claude. Run any with `--help`.

| Script | What it does |
|---|---|
| `scripts/nts.py` | Finds NTS Radio episodes that play an artist or track, and what was played either side |
| `scripts/mixesdb.py` | The same for DJ sets on MixesDB |
| `scripts/bandcamp_fans.py` | Tallies what a release's Bandcamp supporters also own |
| `scripts/discogs.py` | Artist and alias lookup, label catalogues, style searches ranked by demand, release details, verification |
| `scripts/resolve_youtube.py` | Finds a playable video for each pick in a list |
| `scripts/recs.py` | Validates lists, summarises feedback by method, exports your library |

## Limits and manners

- The sources are other people's websites. The tools cache what they fetch, wait between requests and cap how much they read. Please keep it that way.
- Sites change. If a source stops working, the other methods still run; open an issue.
- Video matching takes the first search result, and roughly one in eight is the wrong track or version. Claude checks the titles, but some slip through; the YouTube link beside each player lets you find the right one.
- Fan-collection counts lean toward recent releases, because a public Bandcamp fan page shows only recent purchases.
- Coverage is uneven. Tracklist data is richest for electronic, jazz, soul and global music; a mainstream pop seed will get less from that method.
- Recommendations are leads, not guarantees. The rating loop exists because the first round is never the best one.

## Development

```bash
python3 -m unittest discover -s tests
```

The tests run offline. The research method itself is written as two Claude Code skills in `.claude/skills/`: `dig` (find recommendations) and `dig-feedback` (learn from ratings). Improvements to either are as welcome as code.

## Licence

MIT. See [LICENSE](LICENSE).
