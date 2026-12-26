# Stats

Fun stats for the community list videos, made from the files IU exports. Nothing here runs in the bot
or ships in the Docker image; the charts need matplotlib and networkx, which are in the `dev` group (`uv sync`).

Run everything from the repo root. Each report is printed and saved in `stats/output/` (git-ignored),
with the chart for the Top 100 and the Top 15 So Far. For when to run each one during the end of year season,
and what to do with the results, see the [end of year playbook](../docs/end-of-year.md).

| Video | Get the file with | Run |
| --- | --- | --- |
| End of year Top 100 | `/export-end-of-year-nominations` → `top_25_<year>.txt` | `uv run python -m stats.ranked_lists top_100 stats/data/top_100/top_25_2025.txt` |
| Honourable mentions video (clip list) | the same command → `top_25_<year>.txt` and `honourable_mentions_<year>.txt` | `uv run python -m stats.honourable_mentions stats/data/top_100/top_25_2026.txt stats/data/top_100/honourable_mentions_2026.txt --seed N` |
| Taste connections, end of year | the same file | `uv run python -m stats.connections top_100 stats/data/top_100/top_25_2025.txt` |
| Top 15 So Far (mid-year) | `/export-lists <event_id>` → `<event_id>_stats.txt` | `uv run python -m stats.ranked_lists mid_year stats/data/mid_year/mid_year_2026_stats.txt` |
| Taste connections, mid-year | the same file | `uv run python -m stats.connections mid_year stats/data/mid_year/mid_year_2026_stats.txt` |
| All-Time Top 15 | `/export-lists <event_id>` | `uv run python -m stats.ranked_lists all_time stats/data/all_time/all_time_2026_stats.txt` |
| What Are You Listening To | `/export-lists <event_id>` | `uv run python -m stats.waylt stats/data/waylt/waylt_2026_10_stats.txt` |
| HMA nominees (choosing them) | `/hma-nomination-export` → `<year>_hma_nominations.txt` | `uv run python -m stats.hma_nominations stats/data/hma/2026_hma_nominations.txt` |
| Hall of Fame nominees (choosing them) | `/export-end-of-year-nominations` → `hall_of_fame_<year>.txt`, and `make db-snapshot` | `uv run python -m stats.hall_of_fame stats/data/hhof/hall_of_fame_2026.txt` |
| What Are You Listening To, all time | the old spreadsheet (`.csv`) and/or every `/export-lists` file, oldest first | `uv run python -m stats.waylt_all_time Picks.csv stats/data/waylt/*_stats.txt` |
| All-time HMA stats (to post in Discord) | `make db-snapshot` → a copy of the bot's databases | `uv run python -m stats.hma_all_time` |

The HMA and Hall of Fame results come from `/end-of-year-results` in Discord.

## The database snapshot

`make db-snapshot` copies every database from the bot's container over SSH into `stats/data/db/`. The stats use
`hmas.db`, `top_songs.db` and `hall_of_fame.db`; the rest are for checking their state. The folder is git-ignored:
the files hold members' IDs, ballots and secret poll votes. Set the server once, in `stats/data/nas.mk`:

```make
NAS := root@192.168.0.10
NAS_REMOTE := root@100.64.0.10
CONTAINER := IUBot
```

`NAS` is the server's address on the home network and `NAS_REMOTE` its Tailscale address. Away from home, connect to
Tailscale and run `make db-snapshot REMOTE=true`. The first time, run `ssh root@<Tailscale address>` once and accept
the server's key: the snapshot never asks questions, so it fails with "Host key verification failed" until you have.

It opens the live databases read-only, and only replaces the earlier snapshot once every copy has passed SQLite's
integrity check. It needs your SSH key on the server (it never asks for a password). Run it when the data has
changed: after `/end-of-year-close` for the HMA stats, and before ranking the Hall of Fame nominations. **It reads the live databases, so it's for the admin to
run, not an assistant.**

## All-time HMA stats

`stats.hma_all_time` prints every list ready to paste into Discord and saves it in `stats/output/` (Discord takes
2,000 characters a message, so post a few lists at a time). `--places N` sets how many places each list has.

- **Members and sub-units count towards their group**, so `Yeji (Itzy) - River` is a nomination for Itzy, and an
  artist without a group counts as themselves. `--own` counts artists only for what names them. The groups are the
  brackets in the nominee names (see "Writing HMA nominees" in the [README](../README.md)).
- **Win %** needs a minimum number of nominations, so one lucky win doesn't top the list: Daesang 3, Bonsang 4,
  Fun 3 (`MINIMUM_NOMINATIONS`). The average is awards won out of all nominations in that family.
- **Share of ballots** is how many of an award's ballots had the nominee in their top 3. It is split by award
  family, since it's easier to reach in awards with few nominees.
- **Closest wins** lists every award tied on points, grouped by how far the tie went, the furthest first: a shared
  award, a tiebreak vote, then 3rd, 2nd and 1st choices. `(4 to 3)` is the count that decided it. For a winner the
  ballots didn't pick, the row says what everyone in the tie was level on.
- **Winners are the official ones**, even if a tie was settled another way.
- **Least Bad Label** is left out, since labels aren't artists.

## Input format

Both export commands write each member's list under a `--- username ---` header, numbered, with a blank
line between lists:

```text
--- HallyU ---
1. KiiiKiii // Pop Off Pop Off
2. Odd Youth // can't go back

--- AdamShorts ---
1. Ateez // Bad
```

A file that isn't laid out like this (a pick before any header, a member twice, numbering that skips,
or the wrong number of picks for the video) is refused with every problem listed. IU accepts a pick
without `//` rather than make members retype their list; the stats count it as a song with no artist
and list it under **Data notes**. The `_urls.txt` files are the link sheets for editing the video;
the stats don't read them.

`stats/data/` is git-ignored, so the end of year exports stay on your machine. The repo keeps an example of the
list exports (mid-year, all-time, What Are You Listening To); the all-time file's member names are placeholders.
The tests read the Top 100 report from their own fictional export, `tests/stats/testdata/top_25_2024.txt`,
so adding or replacing files in `stats/data/` doesn't change them.

## How it counts

- **Points:** 1st place is worth as many points as there are ranked picks (25 for the Top 25, 15 for
  the Top 15), down to 1 for last. The mid-year honourable mention scores nothing but counts as a pick.
- **Ties** in a points ranking go to the most #1 picks, then the most picks, then a random draw. Drawn
  places are marked `*`, and the report gives the seed: `--seed N` repeats the same draw. If the draw
  decides who makes the video (the Top 100 or Top 15 cutoff), **Data notes** says so and names the songs.
- **The final Top 100** is also written to `stats/output/top_100_<year>.txt`, for the bot's `/top-100-set`. Add
  groups in brackets to that file first: `Dayoung (WJSN) // What's a girl to do`. Running the report again leaves
  the file alone, so your changes are safe; delete it to get a new one.
- **The All-Time Top 15 ranks artists**, since few songs repeat on all-time lists.
- **Checking the data:** the ranked-list reports end with checks and raw listings for finding typos and
  mismatched picks. The checks list one title under different artists (`IVE // Odd` and `Gaeul // Odd`),
  artist names that look alike or contain one another (`Jiwon` and `Huh Jiwon`), and titles by one artist that
  look alike. The raw listings give every artist with all their songs, every song by picks, and every
  artist by total picks, including anything picked once.
- **Names** are matched however they were typed: capitals, spacing, punctuation, curly quotes,
  `feat.` credits, a trailing `(Eng. Ver.)` and nicknames (`SKZ`, `i-dle`, ...). Each is shown in its
  most common spelling. Spellings merged beyond capitals are listed under **Data notes**; add new
  nicknames to `ARTIST_ALIASES` in `common/normalize.py`.
- **Closest lists** compares each pair of members by the share of songs in common, and again weighting
  each shared song by how close the two lists placed it. **Closest to the overall Top 25** (or Top 15)
  compares each member's list with the community's top songs the same two ways, and for the Top 100,
  **Picks in the overall Top 100** gives how many of each member's 25 made the video, and what share.
- **Artists by points in the Top 100** (and **in the Top 15** for the Top 15 So Far) scores each song in
  the video by its place (100 points at #1 down to 1 at #100, or 15 down to 1) and adds up each artist's
  songs, listing them as `Song (points)`. A collaboration counts for its whole credit (`A & B`), as
  everywhere else in the stats, and a song typed without `//` has no artist, so it isn't counted. The
  All-Time report doesn't have it, since it already ranks artists.
- **Chains** (What Are You Listening To) link members whose lists share a song, each by a different
  song, to give the video an order. The search tries every arrangement, which is quick for the ~20
  lists a video gets.

## Honourable mentions video

`stats.honourable_mentions` makes the clip list for the honourable mentions video that goes with the Top
100. Every member gets 4 slots: their 3 honourable mentions, except any that made the Top 100, topped up
with the highest picks on **their own** Top 25 that didn't make it (so a member whose 3 honourable mentions
all made the Top 100 gets their 4 highest picks outside it). A song in more than one member's slots is one
clip crediting all of them, members in file order. The clips are listed A to Z by artist, one per line:

```text
Billlie - ZAP: DoctorQuackerzzz (HM), AdamShorts (#14)
```

`(HM)` marks an honourable mention and `(#14)` the song's place on that member's Top 25. The report then lists
each member's 4 slots, the honourable mentions that made the Top 100 (with their place), and **Data notes**
(spellings counted as one, an honourable mention also on the member's own Top 25, a member missing from
one file, a member left with fewer than 4 slots). The Top 100 is the same ranking as `ranked_lists top_100`:
pass that report's `--seed` so the places match. Without it, the script refuses only when the draw decides
the cutoff, since that changes who's in the Top 100.

## HMA nominations

`stats.hma_nominations` tallies `/hma-nomination-export` to help choose each category's nominees. Each
nominee counts once per member who nominated it, with names matched as in **How it counts**, and
`IVE - Bang Bang`, `IVE // Bang Bang` and `IVE Bang Bang` count as the same entry. Links are left out of the
names, and in the cover categories two nominations linking the same YouTube video count as one nominee
(the video ID is found with a copy of `YT_REGEX` from `iu/services/youtube.py`).

Nominees with 2 or more nominations are ranked, with a divider where the category's aim is reached (Daesang
15, at least 13; Bonsang and Fun 10, at least 7; `TARGETS` in the script). **Nominees with one nomination are
listed separately, A to Z**, because a ranking says nothing about them. The summary gives each category's
status: `ranked`, `ranked, tie at cut`, `pick N of M singles` (the ranking runs out before the aim, so N
spots are your call), or `short by N` (fewer different nominees than the minimum).

**Data notes** lists the spellings it counted as one nominee, nominees counted separately that look alike
(merge those by hand if they're the same), nominees counted as one but linked to different videos, and anything a member nominated twice. The tests use their
own made-up exports.

## Hall of Fame nominations

`stats.hall_of_fame` ranks the Hall of Fame nominations by how many members nominated each one, with names
matched as in **How it counts**. A line can hold several nominees separated by commas. As in the HMA tally,
nominees with one nomination are listed separately, A to Z. **Data notes** lists anyone already inducted
(from the [database snapshot](#the-database-snapshot), so run `make db-snapshot` first), spellings counted as one, and names that look alike or contain one
another (`Beast/Highlight` and `Highlight`).

## Taste connections

`stats.connections` shows how everyone's lists overlap. Run it for both the end of year Top 25 and the
Top 15 So Far (it takes any ranked list file, with the same formats as `ranked_lists`; the mid-year
honourable mention counts as a shared song). Besides the report, it saves seven charts:

- **Taste network** (`*_taste_network.png`): each member is a dot, sized by how many members they share
  at least one song with. A line joins two members who share at least one song, thicker for more, and the
  strongest links carry their number. The layout pulls members with more in common closer together.
- **Shared-songs map** (`*_shared_songs_map.png`): members around a ring, and every song on 3 or more
  lists in the middle, sized by how many lists it's on and pulled toward the members who picked it. A
  song coloured like a taste group was picked only inside that group; grey ones were picked across groups.
- **Overlap matrix** (`*_overlap_matrix.png`): the exact number of songs every pair shares, darker for
  more, with members grouped by taste group.
- **Closest to the community** (`*_consensus_target.png`): the community's Top 25 (or Top 15) in the
  middle, and each member as a dot whose distance from it shows how many of their ranked picks made it:
  closer means more in common, with rings every 5 songs (every 3 for a Top 15). Each taste group has its
  own slice of the circle, closest member first, so you can see when a whole group sits far from the
  consensus. The community Top N is the points ranking from `ranked_lists`, with the same tiebreaks: when
  the draw decides its last places, **Data notes** gives the seed, and `--seed N` repeats it (pass the same
  seed as the ranked-list report to match its Top N).
- **The same by artist** (`*_artist_network.png`, `*_shared_artists_map.png`, `*_artist_overlap_matrix.png`):
  the network, map and matrix again with looser matching, where two members connect when they picked any
  song by the same artist, even if not the same song. Someone may not love an artist's song enough to list
  it, but still like the artist. A pick with no `//` has no artist, so it never matches here. These charts
  find their own taste groups from the shared artists, so their colours don't line up with the song charts.

**Taste groups** come from the data, not from any labels: community detection (Louvain, with a fixed seed
so the same lists always give the same groups) splits the members so that people share more songs inside
their group than across groups. How many groups there are depends on the lists: up to three, since only
three colours stay distinct for colour-blind readers (blue, orange, aqua). When the standard split finds
more, the closest groups are merged until three are left. Someone who shares too little with anyone to
belong to a group is shown grey, "in no group". On the sample files, the Top 25 and mid-year lists
split into three groups, the all-time lists into three with two members on their own, and October's What
Are You Listening To into two. The report lists each group's members and the songs most of them picked,
the songs picked across groups, the strongest pairs with their shared songs, each member's
connections, and the table behind the community chart (songs shared, and the same weighted by how close
each member ranked them to the community). It then gives the taste groups and strongest pairs by artist, and
the pairs who share artists but no songs.

Charts can't draw colour emoji, so names like "Alexrandia 🖤🩶🤍💜" appear as "Alexrandia" on them (the
report keeps the full name). Korean, Japanese and Chinese titles are drawn with a fallback font when one
is installed (macOS and Windows have one; `common/fonts.py` lists the fonts it looks for).

Songs are matched the same way as everywhere else (see **How it counts**), so the same song typed two
ways still counts as shared.

## Code

| Module | What it does |
| --- | --- |
| `ranked_lists.py` | The Top 100, Top 15 So Far and All-Time Top 15 reports. `FORMATS` sets each video's picks, honourable mentions, cutoff and chart |
| `honourable_mentions.py` | The honourable mentions video's clip list |
| `hma_nominations.py` | The HMA nominations tally |
| `hall_of_fame.py` | The Hall of Fame nominations ranking |
| `waylt.py`, `waylt_all_time.py` | The What Are You Listening To reports |
| `hma_all_time.py` | The all-time HMA stats |
| `snapshot.py` | Copies the bot's databases (`make db-snapshot`) |
| `common/database.py` | Reads the snapshot. The only module with SQL |
| `common/parsing.py` | Reads the export files |
| `common/normalize.py` | Matches names; `ARTIST_ALIASES` |
| `common/tally.py` | Counts points, picks and #1s; ranks with the tiebreaks |
| `common/sections.py` | The sections every report shares (most picked songs and artists, data notes) |
| `common/similarity.py`, `common/chains.py` | Closest lists; chains |
| `connections.py`, `common/network.py`, `common/network_charts.py` | Taste connections: shared songs (and artists), taste groups, and the charts |
| `common/report.py` | Lays out the text report (aligned for Hangul and emoji) |
| `common/plot.py` | The scatter chart. Labels are placed deterministically: each is measured and tried around its dot, nearest first, until it is clear of every dot, label, line and the legend. A label not right beside its dot gets a leader line. The network charts reuse it (`LabelPlacer`) |

Tests are in `tests/stats/`, and pylint covers this folder (`uv run pylint iu tests stats`).
