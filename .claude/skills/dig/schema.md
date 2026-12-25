# Recommendation list format

One file per seed: `data/recs/<seed-slug>.json`. The slug is lowercase with hyphens (`mr-yt`, `ponta-de-areia`). Check with `python3 scripts/recs.py validate`. See `examples/recs/` for complete files.

```json
{
 "seed": {
  "name": "Short name shown on the tab",
  "description": "One or two sentences: what the seed is, which qualities the user loves, the date researched."
 },
 "tiers": [
  {"id": "closest", "name": "Closest neighbours", "description": "Found independently by two or more research methods."}
 ],
 "items": [
  {
   "id": "beltran-ten-days",
   "tier": "closest",
   "artist": "John Beltran",
   "title": "Ten Days of Blue (start with Collage of Dreams)",
   "release": "1996, Peacefrog",
   "why": "One plain sentence with the concrete evidence.",
   "evidence": ["Label graph", "Fan collections", "DJ tracklists"],
   "play": "John Beltran Collage of Dreams",
   "links": {
    "youtube_id": "…",
    "youtube_title": "…",
    "bandcamp": "https://…",
    "discogs": "https://www.discogs.com/release/…",
    "url": "https://…",
    "url_label": "Mixcloud"
   }
  }
 ]
}
```

Rules:

- **`id`** is lowercase letters, digits and hyphens, unique within the file. Ratings are stored under `<seed-slug>/<id>`, so never change or reuse an id once the user may have rated it. To retire a pick, delete the item; its rating stays in the ratings file.
- **`tier`** must match a tier `id`. Tiers display in the order listed. Choose tiers that suit the seed; end with long shots.
- **`title`** names a track where possible. For an album, say which track to start with.
- **`release`** is "album, year, label" as verified. Leave it empty rather than guess.
- **`why`** is one sentence a listener can check: who played it, who owns it, what a reviewer said. No "similar to".
- **`evidence`** lists the research methods that found the pick, using the same names every time, because feedback is tallied by these names: `DJ tracklists`, `Fan collections`, `Label graph`, `Sound match`, `Mechanics`, `Discogs dig`, `Profile`, `Curators`, `Scene graph`. Items the listening page adds to `explore.json` use `Explore: same record`, `Explore: artist`, `Explore: label`, `Explore: DJ sets` and `Explore: following`. Two or more entries show an "N methods agree" badge.
- **`play`** is the YouTube search query used to find a playable video: artist plus one specific track. Make it more specific when the first result is wrong.
- **`links`**: `youtube_id` is filled in by `scripts/resolve_youtube.py` or copied from a Discogs release's video list. `youtube_skip: true` marks an item with no sure match, so the resolver leaves it alone unless run with `--gaps`; `youtube_maybe` holds the likely videos the page offers instead, `youtube_blocked` the ids that won't play on the page, and `youtube_start` the second a track begins at inside an upload of the whole record. All other links must be https URLs you actually saw. Omit what you don't have.

Ratings (`data/feedback/ratings.json`, written by the listening page):

| Value | Meaning |
|---|---|
| `love` | New to them and they love it. The target. |
| `like` | New to them and they like it. |
| `close` | New to them and near what they want, but not quite: the direction is right and something specific is off. The most useful place for a note. |
| `no` | New to them, not for them. |
| `knew_like` | Already knew it and like it: the method is on target, but this was not a discovery. |
| `knew_no` | Already knew it and don't like it: a confident miss. |

Each entry may also have a free-text `note`. `tags` lists the one-tap reasons the user chose (such as "great atmosphere" or "a bit plain"), and `blind: true` means the artist and title were hidden when they rated it.

## Other files the listening page writes

- **`data/recs/explore.json`**: an ordinary list (seed name "Explored") holding finds the user rated in the Explore panel or the Following tab. Item ids start with `x-`; tiers are `record`, `artist`, `label`, `sets`, `host`, `newest`; `why` says where the find was and which pick the exploring started from. Do not add researched picks to it.
- **`data/feedback/crate.json`**: needle drop's memory, `{"<seed>/<id>": {heard, aside}}` with timestamps. `aside` marks a pick set aside to hear in full.
- **`data/feedback/requests.json`**: the dig-from-here queue, a list of `{id, type, seed, item_id, artist, title, target, target_url, note, created, status, done, result}`. `type` is `more`, `artist`, `label`, `host`, `less` or `seed`; `status` is `open` or `done`. Change it only with `recs.py requests --done`.
- **`data/steering.json`**: `{max_have, year_from, year_to, beats, modern, round_size, more_of, less_of, filter_explore, updated}`; every key is optional.
- **`data/follows.json`**: `{hosts: [{name, nts, url, why}], labels: [{name, discogs_id, why}]}`.
