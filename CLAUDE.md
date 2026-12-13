# WaxCompass

A music recommendation method run by Claude Code: research a seed the user loves from several independent angles, rank what the angles agree on, let the user audition and rate the picks in a local page, and learn from the ratings.

## Start of every session

1. Read `data/taste-profile.md` and run `python3 scripts/recs.py feedback` (both may be empty for a new user).
2. If there are ratings newer than the profile, use the `dig-feedback` skill before recommending anything.
3. For new recommendations, use the `dig` skill.

## Layout

- `.claude/skills/dig/` — the research method (`SKILL.md`, `prongs.md`, `sources.md`, `schema.md`).
- `.claude/skills/dig-feedback/` — turning ratings into a taste profile and a next round.
- `scripts/` — source tools, standard-library Python 3.9+, each prints JSON: `nts.py`, `mixesdb.py`, `bandcamp_fans.py`, `discogs.py`, `resolve_youtube.py`, `recs.py`. Shared helpers in `_common.py` and `tracklists.py`.
- `app/` — the listening page (`python3 app/server.py`, http://127.0.0.1:8791).
- `examples/recs/` — two complete example lists, shown in the page when the user has none.
- `data/` — the user's own data, git-ignored: `recs/`, `feedback/ratings.json`, `taste-profile.md`, `research/`, `cache/`. Can be relocated with `WAXCOMPASS_HOME`.
- `tests/` — `python3 -m unittest discover -s tests` (offline).

## Rules

- Never write personal data (lists, ratings, taste notes, tokens) outside `data/`, and never commit `data/`.
- Never invent a release. Verify picks before showing them, and say what was not verified.
- Never change the `id` of an item in a recommendation list: ratings are keyed by it.
- The Discogs token (`DISCOGS_TOKEN` or `~/.config/discogs/token`) is for read-only GET requests to api.discogs.com. Never print it, and never read the user's collection or wantlist unless they ask.
- Keep the tools standard-library only so the project runs with no install step.
