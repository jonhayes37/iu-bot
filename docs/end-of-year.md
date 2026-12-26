# End of year playbook

The whole end of year season in order, from category suggestions in the autumn to the all-time stats in late
December: what to run, what to check, and what went wrong in 2026 so it doesn't happen again. The dates are 2026's,
as a guide. What each command does is in the [README](../README.md#end-of-year-top-25-hall-of-fame-and-hmas), and
the stats scripts are explained in [stats/README.md](../stats/README.md).

**Who runs what.** You run every command in Discord, and anything that touches the live databases on the NAS
(`make db-snapshot`, scripts in the appdata folder, SQL). Claude works from the files on the Mac: the exports in
`stats/data/`, the reports in `stats/output/` and the snapshot in `stats/data/db/`. When the data needs fixing,
Claude writes a script or SQL for you to review and run.

## The season at a glance

| 2026 date | Step | Section |
| --- | --- | --- |
| October | Deploy, upgrade dependencies, check backups, gather last year's video files | [1](#1-before-the-season-october) |
| Nov 1 | Post the category suggestions, then change the categories | [2](#2-category-suggestions) |
| Nov 22 to Dec 1 | Post the nominations hub; nominations close December 1 | [3](#3-nominations) |
| Dec 1 to 3 | Export everything, clean the spellings, tally | [4](#4-exports-and-clean-up) |
| Dec 3 to 4 | Choose the HMA and Hall of Fame finalists | [5](#5-choose-the-finalists) |
| Dec 4 to 5 | Make the nominees video | [6](#6-the-nominees-video) |
| Dec 5 | Set the finalists in the bot, test, open voting | [7](#7-open-voting) |
| Dec 7 to 12 | Top 100 report, prediction polls, Top 100 and honourable mentions videos | [8](#8-top-100-and-honourable-mentions) |
| Dec 12 | Voting deadline: results and ties | [9](#9-get-the-results-at-the-deadline) |
| Dec 13 | HMAs video | [10](#10-the-hmas-video) |
| Dec 14 | Hall of Fame video and the lifetime achievement award | [11](#11-the-hall-of-fame-video) |
| After the last watch party, before Dec 31 | `/end-of-year-close`, lifetime award, Top 100 uploaded, snapshot, all-time stats, back up the files | [12](#12-wrap-up) |

**Two dates are fixed by the bot.** Run `/end-of-year-close` and `/add-lifetime-achiever` **before January 1**:
both use the calendar year, so on January 1 they would act on the next year.

## How the years work

- **Eligibility** runs December 1 to November 30, in Toronto time. The new-releases playlist for each year is
  created on its own.
- **The festivities year is the calendar year.** Everything posted or run in November and December 2027 is for
  the 2027 awards, until January 1.
- **Picks saved in December count for the next year.** A `/add-hma-nomination` made on December 10, 2027 goes into
  the 2028 awards. Members can save picks all year, and the 2027 HMA form opens with their picks filled in.

## 1. Before the season (October)

Do the risky jobs before anything is posted. In 2026 the Docker build broke twice mid-season (November 22 and
December 13), and the bot had an outage just before the December 1 deadline.

1. **Upgrade and deploy now, not in December.** Run `make upgrade-deps`, then the checks, then build, deploy and
   verify ([playbook 1.2 and 1.5 to 1.9](playbook.md#19-upgrade-the-dependencies)). After that, deploy only fixes
   until January.
2. **Check that CI is green on `main`.** The full suite runs in about 30 seconds (`uv run pytest -n 4 --cov=iu`).
3. **Check the backups**: there should be a recent Appdata Backup, and a copy off the NAS
   ([databases.md](databases.md#the-scheduled-backup-unraid)).
4. **Gather last year's video files** in one folder on the PC:
   - the nominees video script (`Script - 2026 HMA Nominees.docx`) and the Hall of Fame scripts of the last 3 years;
   - the Premiere projects of the nominees video and the HMAs video;
   - the title template, the background bed (Oh My Girl, "Secret Garden" instrumental) and the award order below.
5. **Write down your dates**: nominations deadline, voting deadline, and each video's premiere. No post from the
   bot shows a deadline, so every announcement has to say it.
6. **Read [Make next year easier](#make-next-year-easier)** and decide which of those to build first. Most of them
   save hours in December.

## 2. Category suggestions

1. Run `/end-of-year-hma-suggestions` in the announcements channel. Every end of year command posts where you run
   it, so try it in `#sandbox` first if you like. A deleted test post is harmless: `/end-of-year-close` later
   reports it as "already deleted".
2. When suggestions slow down, run `/hma-suggestions-export`.
3. Change the categories:
   - `/add-hma-category category_id family name`: the ID is lowercase letters, numbers and `_`, and the name can be
     up to 45 characters.
   - `/remove-hma-category category_id`: the category is retired. Its history is kept, and adding the same ID
     again brings it back.
   - Each family holds at most 25 categories.
4. **Note every new category's ID and where it goes in the video order.** In 2026, Best Retro Concept
   (`best_retro`) became the last Fun award.

### The 2026 categories, in video order

The number is the award's place in the nominees and HMAs videos. It's also the first half of every clip code
(see [section 6](#6-the-nominees-video)). Update this table when categories change.

| # | Award | ID | # | Award | ID |
| --- | --- | --- | --- | --- | --- |
| 01 | Best Boy Group | `best_bg` | 15 | Best Revival | `best_revival` |
| 02 | Best Girl Group | `best_gg` | 16 | Best Male Rookie | `best_m_rookie` |
| 03 | Best Band | `best_band` | 17 | Best Female Rookie | `best_f_rookie` |
| 04 | Best Male Soloist | `best_m_solo` | 18 | Most Meme-worthy Comeback | `meme_cb` |
| 05 | Best Female Soloist | `best_f_solo` | 19 | Best Anime Hair | `anime_hair` |
| 06 | Best Sub-unit | `best_subunit` | 20 | Most Missed Group | `missed_group` |
| 07 | Best Collaboration | `best_collab` | 21 | Biggest Concept Change | `concept_change` |
| 08 | Best Vocal Cover | `best_vocal_cover` | 22 | Craziest English Lyric | `crazy_lyric` |
| 09 | Best Dance Cover | `best_dance_cover` | 23 | Most Unique Music Video Concept | `unique_mv` |
| 10 | Best Boy Group Choreography | `best_bg_choreo` | 24 | Best Retro Concept | `best_retro` |
| 11 | Best Girl Group Choreography | `best_gg_choreo` | 25 | Song of the Year | `soty` |
| 12 | Best B-Track | `best_b_track` | 26 | Artist of the Year | `aroty` |
| 13 | Best OST | `best_ost` | 27 | Album of the Year | `aoty` |
| 14 | Best Non-Korean Release | `best_non_kr` | 28 | Music Video of the Year | `mvoty` |

01 to 17 are the Bonsangs, 18 to 24 the Fun awards and 25 to 28 the Daesangs.

## 3. Nominations

1. Run `/end-of-year-nominations` in the announcements channel. The hub has three buttons: **Top 25 Songs** (with
   3 honourable mentions), **HMA nominations** and **Hall of Fame**.
2. Announce the deadline (in 2026, December 1). Remind members that picks saved with `/add-hma-nomination` are
   already on their HMA form.
3. Redeploying while the hub is up is safe. Its buttons carry the year and keep working after a restart.

**The buttons stay open after the deadline.** Only `/end-of-year-close` turns them off, and it closes voting too.
So a member can still change a list after you've exported it. Announce the deadline clearly, and don't re-export
once you've started cleaning the files by hand, or you'll lose your corrections.

**If IU is down near the deadline**, collect the late nominations by DM. Then ask Claude for a one-off SQL insert
(give the member's Discord ID and their text as they sent it), and run it yourself
([databases.md](databases.md#from-the-containers-console)). That's what happened in 2026.

## 4. Exports and clean-up

1. **Export:**
   - `/export-end-of-year-nominations` gives `top_25_<year>.txt`, `honourable_mentions_<year>.txt` and
     `hall_of_fame_<year>.txt`.
   - `/hma-nomination-export` gives `<year>_hma_nominations.txt`.
2. **File them** (the folders are git-ignored, because the files hold usernames and Discord IDs):
   - the Top 25 and honourable mentions files in `stats/data/top_100/`;
   - the HMA nominations in `stats/data/hma/`;
   - the Hall of Fame nominations in `stats/data/hhof/`.
3. **Keep an untouched copy of each.** Name it `<file>_original.txt` and keep it in the same folder. In 2026 the
   raw HMA copy sat at the repo root, where it could have been committed with members' IDs in it.
4. **Have Claude review the spellings before running anything.** Ask Claude to read the HMA export (and the Top 25
   file) and list the inconsistencies for you to rule on. That covers artist spellings, title spellings, the same
   cover linked two ways, entries with no `-`, artist and title reversed, and entries in the wrong format for their
   category. Claude then edits the files, not the originals.
5. **Add new nicknames to both alias lists.** Common misspellings go in both:
   - `ARTIST_ALIASES` in `stats/common/normalize.py`, which the tallies and reports use;
   - `ARTIST_ALIASES` in `iu/utils/songs.py`, which the bot uses for credits and look-ups.

   Commit them, since aliases carry over to every later year.

## 5. Choose the finalists

### HMAs

1. Tally the nominations:

   ```bash
   uv run python -m stats.hma_nominations stats/data/hma/2027_hma_nominations.txt
   ```

   The targets are 13 to 15 for a Daesang, and 7 to 10 for a Bonsang or Fun award (`TARGETS` in the script). The
   hard Fun awards (Anime Hair, Lyric, Retro) may settle for 5 or 6. Nominees with one nomination are listed
   separately, A to Z.
2. **Ask Claude for the picks file**, `stats/output/2027_hma_picks.txt`. It has one `### Award ###  [id]` heading
   per award, nominees with 2 or more nominations kept, and single nominations commented out with `#`. Edit it
   freely: delete lines to drop nominees, remove `#` to add them, rename them, or add new lines.
3. **Settle the ballot names in that file, before any video work.** In 2026, names changed during editing, so
   about 20 `/hma-set-nominees` commands had to be run again. The rules you set in 2026:
   - **Song awards:** `Artist - Song`. **Artist awards:** just the artist. **Album of the Year:** `Artist - Album`.
     **Best Revival** is per artist.
   - **Members and sub-units:** put the group in brackets, `Haru (XLOV)`, `V8 (SEVENTEEN)`. Leave the brackets out
     when the group has disbanded or the member left. These brackets decide who a win counts for (see "Writing HMA
     nominees" in the [README](../README.md#writing-hma-nominees)).
   - **No extras on the ballot:** no lyrics (Craziest English Lyric is just `Artist - Song`), no hair descriptions
     (`Member (Group) - Song`), no original-artist credits on covers and no quotes around titles. Features stay
     only in Best Collaboration.
   - **Concept Change:** `Artist - Old → New`.
   - **Official spellings and capitals:** `ZEROBASEONE` not `ZB1`, `A2O LITE`, `ChRocktikal`, `J.Y. Park`, and no
     space before a colon in album names. Check the official name of anyone unfamiliar.
   - **Each cover in one award only.** In 2026, covers nominated in both kept only their Best Dance Cover entry.
4. **Ask Claude to check the picks and write the commands.** Claude checks every award against the ballot limits:
   3 to 25 nominees, at most 100 characters each, no duplicates and no `|`. Then it writes two files:
   - `stats/output/2027_hma_set_nominees.txt`: one ready-to-paste `/hma-set-nominees category_id:… nominees:A | B | …`
     per award;
   - `stats/output/2027_ballot_nominees.md`: each award's nominees A to Z, ignoring capitals, numbered.

   That file is the single source for the ballot, the script, the clip codes and the titles. When a name changes,
   change it there first.

### Hall of Fame

1. Run `make db-snapshot`, so the already-inducted check knows about last year's class.
2. Rank the nominations:

   ```bash
   uv run python -m stats.hall_of_fame stats/data/hhof/hall_of_fame_2027.txt
   ```

3. Choose 10 finalists, then run `/hall-of-fame-set-nominees nominees:A | B | …`. Running it again replaces the
   whole list.

## 6. The nominees video

This is the biggest job of the season (in 2026, 280 nominee clips from about 220 videos). The steps below are how
it was done with Claude in 2026. The helper scripts weren't saved, so Claude rebuilds them from this description
unless they've been added to the repo ([Make next year easier](#make-next-year-easier)).

### Clip codes

Every clip is named `NN-MM`:

- `NN` is the award's place in the [video order](#the-2026-categories-in-video-order);
- `MM` is the nominee's place in the reveal, which is A to Z ignoring capitals, the same as the ballot;
- Concept Change has two clips per nominee, `21-01a` (before) and `21-01b` (after).

Premiere's subclip names, the recordings and the XML all hang off these codes. You can add text after the code
(`03-05 lucy`), as long as the code comes first.

### Steps

1. **Clip plan.** Ask Claude for `stats/output/2027_clip_plan.csv` (one row per clip) and
   `stats/output/2027_downloads.csv` (one row per video to download). Base them on the set-nominees file, the
   nominations and last year's award order.
   - **Avoid repeats:** for artist and album awards, Claude should research each artist's other MVs, B-side videos
     and performance videos from the award year, so the same MV isn't used over and over. Only when there's no
     other video does a clip reuse one, taking a different section.
   - **One-word columns**, because you read them while editing:
     - feature: `GROUP · SOLO · BAND · CHORUS · DANCE · VOCAL · VISUAL · HAIR · LYRIC · MEME · BEFORE · AFTER`;
     - section: `CH1 · CH2 · CH3 · PRE · V1 · BREAK · ANY`.
   - **Award column:** the downloads file has one just before feature.
2. **Script.** Give Claude last year's script and ask for this year's with minimal changes: the year, the "Nth
   annual", the award counts, new and dropped awards, and the nominees under each award in reveal order. The voting
   deadline is a highlighted placeholder, and Toronto in December is EST.
3. **Record.** One take per award, named by number (`01.m4a` to `28.m4a`), with just the nominee names in reveal
   order and a clear pause of about 1.5 seconds after each. If you fluff a name, re-record the whole award.
4. **Download and clip.** Work down the downloads file, one video at a time:
   - in the Source Monitor, press **I** where the 7 seconds of MV audio should start (no Out point needed), then
     **Ctrl+U** and name the subclip with its code;
   - the name call-out plays over the 2 to 3 seconds before your In point, so keep at least 2.5 seconds of usable
     video before it.
5. **Claude checks the project against the ballot.** Save the project and tell Claude where it and the recordings
   are. Claude reads the subclips from the `.prproj` (gzipped XML) and lists:
   - any code with no subclip or with two;
   - any nominee you dropped while clipping, with the corrected `/hma-set-nominees` commands;
   - any clip with too little video before its In point.
6. **Claude builds the awards core** as an XML sequence to import (File > Import). This is how the 2026 version was
   laid out:
   - **Call-outs:** Claude splits each recording at its pauses, and checks every piece against its name by
     transcribing it on the Mac (faster-whisper, "base" model, about 145 MB, nothing leaves the machine).
   - **Per nominee:**
     - V1: one continuous MV clip from the call-out to In + 7 s, unlinked from its audio, so Ctrl+D adds
       transitions only between nominees;
     - A1: the MV audio from In to In + 7 s;
     - A4: the call-out, with 0.5 s of room before and after, normalised to a +1.5 dB peak;
     - A3: the background bed from 3:46.28, normalised to −27 dB;
     - V5: a copy of the title graphic from the call-out's start to the end of the MV clip, with a marker named
       with the title text.
   - **Concept Change:** the full 7 s of the before clip, then the full 7 s of the after clip.
   - **Leave out** the intro and outro. Those stay yours.
   - **Format:** Premiere 25.2 on Windows, main sequence 60 fps at 3840×2160. If Premiere says the XML "appears to
     be damaged", export a sequence from your project as XML and give it to Claude to copy Premiere's own format.
     That's what fixed it in 2026.
7. **Finish in Premiere.**
   - **Transitions:** select all, then press Ctrl+D (video) and Ctrl+Shift+D (audio).
   - **Titles:** type the text at each marker (Shift+M jumps to the next one). Claude can't set title text,
     because Premiere stores it in a protected format.
   - **Levels:** check them. If a bed clip is silent, it's playing past the end of the song file.

## 7. Open voting

1. **Set every finalist.** Paste the commands from `2027_hma_set_nominees.txt` and the Hall of Fame command. Each
   reply lists what was saved and who each nominee counts for, including artists nominated for the first time.
   Check those notes.
2. **Test in `#sandbox`.** Run `/end-of-year-voting` there and check:
   - the Hall of Fame ballot has its 10 names;
   - a few HMA awards, especially any you changed, are A to Z ignoring capitals (aespa near the top);
   - choosing a nominee as 1st removes it from the 2nd and 3rd menus.

   Your test votes are real: they're your ballot, and you can change them later. Then delete the test post.
3. **Post `/end-of-year-voting` in the announcements channel**, after the nominees video premieres. IU needs Send
   Messages and Embed Links there. Your announcement should give:
   - the deadline;
   - that ballots are private;
   - that votes can be changed until the deadline;
   - that the HMA categories are split across two menus (more than 25 categories don't fit in one).
4. **Don't rename a finalist once votes are in.** Votes are stored as the nominee's text, so votes under the old
   name stop counting. If you must, ask Claude for the `UPDATE hma_votes ...` SQL for that rename and run it
   yourself, straight after the new `/hma-set-nominees`.

## 8. Top 100 and honourable mentions

This runs while voting is open.

1. **Clean the Top 25 file by hand** (`stats/data/top_100/top_25_2027.txt`), then run the report:

   ```bash
   uv run python -m stats.ranked_lists top_100 stats/data/top_100/top_25_2027.txt
   ```

   The report ends with checks: one title under different artists (`IVE // Odd` and `Gaeul // Odd`), artists that
   look alike, and the raw listings. Fix the file and run it again until the checks are clean.
2. **Fix the seed once, and write it down.** Ties are put in order by a random draw, and every run without `--seed`
   draws again. In 2026 the report ran with several seeds before the final one (968204), which the video used.
   Pass the same `--seed N` to every script from here on.
3. **The upload file is written only once.** The report saves `stats/output/top_100_2027.txt` for `/top-100-set`
   and never replaces it. If you run the report again with a different seed or a corrected file, delete it first.
   Then add the groups in brackets (`Dayoung (WJSN) // What's a girl to do`), as in HMA nominees, and copy it to
   `stats/data/top_100/top_100_2027.txt` so it's kept.
4. **The honourable mentions clip list** gives each member 4 slots: their honourable mentions, topped up from
   their own Top 25.

   ```bash
   uv run python -m stats.honourable_mentions stats/data/top_100/top_25_2027.txt \
       stats/data/top_100/honourable_mentions_2027.txt --seed N
   ```

5. **The taste connections charts:**

   ```bash
   uv run python -m stats.connections top_100 stats/data/top_100/top_25_2027.txt --seed N
   ```

6. **Prediction polls** go up before the Top 100 video, as Discord polls. Ask Claude to work out this year's
   answers from the report with the same seed, using last year's options as tempting wrong answers. These are the
   questions from 2025 and 2026:
   1. Out of N song choices, how many different songs were submitted?
   2. How many different artists were submitted?
   3. Out of N lists, how many lists did the most-picked song make?
   4. What is the most different songs from a single artist?
   5. What is the most picks a single artist has across all their songs?
   6. Last year's #1 earned X% of all possible points. Will this year's #1 have a higher, the same or a lower share?
   7. What is the most #1 picks a single song received?
   8. Will the #1 song have any #1 picks?
   9. What is the most songs from a single Top 25 list that made the overall Top 100?
7. **Upload the Top 100 after its video is out**, since it's public the moment it's saved:
   `/top-100-set year:2027 file:<top_100_2027.txt>`. The reply lists new artists and groups; to fix anything,
   upload the whole file again.

**The database keeps the lists as members typed them.** Your hand corrections to the export don't reach
`eoy_list_songs`, which the all-time list stats read. In 2026 that took a one-off script
(`stats/data/history/fix_list_spellings.py`). For 2027, once the Top 100 is final, ask Claude to compare the
corrected file with the snapshot and write the same kind of script, with a preview and a backup.

## 9. Get the results at the deadline

Don't close anything yet. `/end-of-year-close` saves the winners, and saved winners show straight away in
`/hma-winners` and the other look-back commands, so it waits until after the last watch party
([section 12](#close-the-year)). Members know the deadline from your announcement, so the posts can stay up until then.

1. **Export the results.** Run `/end-of-year-results` and save the file as
   `stats/data/hma/2027_end_of_year_results.txt`. It has the top 5 of every award with points and 1st, 2nd and 3rd
   choices, and the number of HMA voters. Any tie for 1st on every count is flagged at the top. The HMAs and Hall
   of Fame videos are made from this file.
2. **Settle ties.** Ties for 1st need your call (an HMA can be shared); you record it when you close. A tie for the
   last finalist spot in the video (2026: Best Boy Group and Boy Group Choreography had 5 finalists) is also your
   call: show 5, or break it.

## 10. The HMAs video

1. **Finalist clips.** Ask Claude for each award's finalists as clip codes, from the results file and the nominees
   video's `.prproj`. Claude takes the subclip names from the project, since some were renamed or reused while
   editing (in 2026, YENA's Female Soloist clip was `25-17`). Ask for the format you need:
   - a plain list, one `NN-MM (name)` per line, A to Z by nominee within each award, with a blank line between
     awards;
   - a tab-separated version with code, name and points, which pastes into a spreadsheet.
2. **Import them** from the nominees project into the HMAs project. Claude can then make a copy of the HMAs project
   with a `clipped` bin: each clip from its In point for 120 frames (5 s), with "Restrict Trims to Subclip
   Boundaries" off so transitions have footage to use.
3. **Check the bin against the finalist list.** In 2026, Claude found 4 mismatches: a non-finalist clip, a clip from
   the wrong award, and the two 4th-place ties.

## 11. The Hall of Fame video

1. **Script.** Give Claude the last 3 years' scripts and the results, and ask for a draft in your style:
   - a mini deep dive on each inductee, including a brief, frank note on any controversy;
   - the lifetime achievement award;
   - a sentimental, hopeful ending quoting a song from this year's Top 100.

   Claude should ask its questions before writing.
2. **The lifetime achievement award** is your own choice: always an individual, never a group, and not someone
   already on the list. Past winners: IU (2020), Psy (2021), JYP (2022), Min Hee Jin (2023), Shinsadong Tiger
   (2024), Teddy (2025), Jaden Jeong (2026). Ask Claude for options, including non-artists and people who had a big
   year.
3. **Save it before January 1:** `/add-lifetime-achiever name:<name>`.

## 12. Wrap-up

### Close the year

After the last watch party, and before January 1, run `/end-of-year-close`. It greys out every post's buttons, saves
each HMA winner and inducts the top 3 of the Hall of Fame ballot. For a full tie it shows buttons to pick the winners
(in 2026, Apink took the tied third Hall of Fame place), or you can run it again later. Saved results are never
changed, and the close can't be undone from Discord. It attaches `2027_winners.txt` with who each win counts for:
check it matches the videos and that the brackets are right.

`/add-hall-of-famer` is no longer part of the routine, since the close inducts the class. Use it only for an
exception.

### Checklist

- [ ] `/end-of-year-close` has run and every tie is settled (before January 1).
- [ ] `/add-lifetime-achiever` has run (before January 1).
- [ ] The Top 100 is uploaded with `/top-100-set` (after its video).
- [ ] Any fix-up script for the lists has been run (section 8).
- [ ] `make db-snapshot`, then ask Claude to check the new year is complete: 100 Top 100 songs, a winner for every
      award, 3 Hall of Famers, the lifetime award, and credits for every finalist.
- [ ] All-time HMA stats: run `uv run python -m stats.hma_all_time` and post the lists in the stats thread (Discord
      takes 2,000 characters a message, so post a few lists at a time).
- [ ] **Back up `stats/data/` and `stats/output/` off the Mac.** They're git-ignored, so they're the only copy of
      the cleaned exports, the Top 100 upload files, the history scripts and the review pages.
- [ ] Delete leftover scripts and `*.before-*` backups from the appdata folder once you're happy.
- [ ] Update this playbook: dates, the award order table, the lifetime list, and anything that went wrong.

## Fixing live data

When something in the databases needs changing (a late nomination, a rename after votes, a list correction),
Claude writes a script or SQL. Claude never runs anything against the NAS itself.

1. The script previews by default, takes `--apply` (or `--import`) to change anything, makes a backup next to the
   database, refuses to run twice, and never deletes rows it doesn't have to.
2. Copy it into the appdata folder next to the databases, then on the Unraid terminal:

   ```bash
   docker exec IUBot python /app/data/<script>.py            # preview
   docker exec IUBot python /app/data/<script>.py --apply    # change
   ```

3. Run `make db-snapshot` and ask Claude to confirm the result. Then delete the script.

## Make next year easier

These came out of 2026. Each one removes manual work or a risk from the steps above. They're best done in October.

1. **Save the video helpers as `stats/` scripts.** In 2026, Claude built them in a scratch folder that has since
   been cleared:
   - the picks file and the `/hma-set-nominees` commands with their checks;
   - the alphabetical ballot list;
   - the clip plan and downloads list (the research part stays with Claude);
   - the voiceover splitter and the Premiere XML builder;
   - the finalist clip lists;
   - the `clipped` bin copy of a project.
2. **A way to close nominations alone** at the deadline, so members can't change a list after it's exported.
3. **Put the category ID and family in `/hma-nomination-export`**, so the picks file doesn't need the IDs looked up.
4. **One artist alias list** for the bot and `stats/`, instead of two to keep in step.
