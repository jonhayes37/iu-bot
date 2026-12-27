# Databases

The bot keeps everything it remembers in thirteen small SQLite files. This guide covers what is in
them, how to look inside, how to fix their file permissions, how to back them up and restore them,
and how to add a new one. Settings and paths are in the [setup guide](setup.md); deploying and
Unraid are in the [playbook](playbook.md).

## What is stored where

All files live in the container's `/app/data` folder, which is mapped to a folder on the NAS (for
example `/mnt/user/appdata/iu-bot`).

| File | Holds | Main tables |
| --- | --- | --- |
| `merch.db` | Hearts, transactions and the Merch Booth | `users`, `transactions`, `merch_items`, `user_inventory`, `milestone_messages` |
| `listen_game.db` | The Listen Game: games, players, rounds, songs and rankings | `listen_games`, `listen_players`, `listen_rounds`, `listen_submissions`, `listen_round_rankings` |
| `tournaments.db` | Bracket tournaments, votes and voting rewards | `tournaments`, `tournament_entrants`, `tournament_matches`, `tournament_votes`, `tournament_rewards_ledger` |
| `lists.db` | List events and members' submissions | `list_events`, `list_submissions` |
| `potpourri.db` | K-Potpourri: each one's picks post and playlist, members' picks, and the videos of every playlist (which decide what counts as already played) | `potpourri_events`, `potpourri_picks`, `potpourri_playlist_videos` |
| `releases.db` | Links posted in `#new-releases` and the yearly playlists | `new_releases`, `youtube_playlists` |
| `roles.db` | The self-assign roles, their aliases and the `#roles` messages | `role_categories`, `assignable_roles`, `role_aliases`, `display_messages` |
| `top_songs.db` | End of year Top 25 lists and honourable mentions since 2020: as typed, and one row per song in one agreed spelling (for statistics). Also each year's final Top 100 and who its songs count for | `eoy_top_songs`, `eoy_list_songs`, `eoy_top_100`, `eoy_top_100_artists` |
| `hall_of_fame.db` | Hall of Fame nominations, finalists and votes, and who has been inducted (Hall of Famers and lifetime achievement awards) | `hall_of_fame_nominations`, `hof_official_nominees`, `hall_of_fame_votes`, `hall_of_famers`, `lifetime_achievers` |
| `hmas.db` | HallyU Music Awards categories (retired ones too, inactive), nominations, finalists, votes, winners and suggestions | `hma_categories`, `hma_nominations`, `hma_final_nominees`, `hma_votes`, `hma_winners`, `hma_nominee_artists`, `hma_category_suggestions` |
| `trivia.db` | Trivia nights: uploaded games with their clues and answers, who played, and every buzz, wager and ruling (scores are added up from these) | `trivia_games`, `trivia_players`, `trivia_clues`, `trivia_answers`, `trivia_adjustments` |
| `biases.db` | Members' bias cards | `ultimate_biases`, `artist_biases` |
| `bot.db` | The saved status message, which dates of scheduled events have had their reminder thread, which K-Potpourri dates have had their picks reminder, the end of year posts with buttons and which years are closed, and secret polls with their options and votes | `statuses`, `notified_events`, `potpourri_reminders`, `end_of_year_posts`, `end_of_year_closed`, `secret_polls`, `secret_poll_options`, `secret_poll_votes` |

Next to them is `token.json`, the YouTube sign-in ([youtube.md](youtube.md)). Losing the folder loses
all of this, which is why the [backups](#back-up-and-restore) below matter.

The databases are created and brought up to date automatically each time the bot starts. You never
create them by hand.

## Look inside the databases

### From Windows (DB Browser for SQLite or similar)

1. **Fix the file permissions** first, if the files aren't visible or won't open (next section).
2. **Work on a copy.** Copy the `.db` file off the share and open the copy. That way you can't lock
   or corrupt the live file, and the bot is never held up.
3. If you must open the file on the share, open it **read-only** (in DB Browser for SQLite:
   File → Open Database Read Only) and close it when you're done.
4. **Don't edit a live database from Windows.** Editing over the network while the bot runs risks
   locks and corruption. To change data, stop the container, edit a backed-up copy, put it back and
   start the container.
5. A `-journal` file next to a database is SQLite working. Leave it alone.

### From the container's console

The image has no `sqlite3` program, but it has Python. Open the container's **Console** in the
Docker tab and run:

```bash
python - <<'EOF'
import sqlite3
db = sqlite3.connect("/app/data/merch.db")
for row in db.execute("SELECT user_id, balance FROM users ORDER BY balance DESC LIMIT 10"):
    print(row)
EOF
```

Only read (`SELECT`) while the bot is running.

### Useful queries

| Question | Database | Query |
| --- | --- | --- |
| Who has the most hearts? | `merch.db` | `SELECT user_id, balance FROM users ORDER BY balance DESC LIMIT 10;` |
| What happened to a balance recently? | `merch.db` | `SELECT timestamp, sender_id, receiver_id, amount, reason FROM transactions ORDER BY id DESC LIMIT 20;` |
| Where is the Listen Game up to? | `listen_game.db` | `SELECT round_id, host_id, status, reveal_step FROM listen_rounds ORDER BY round_id DESC LIMIT 5;` |
| Listen Game scores | `listen_game.db` | `SELECT user_id, score FROM listen_players WHERE game_id = (SELECT MAX(game_id) FROM listen_games) ORDER BY score DESC;` |
| Tournaments and their state | `tournaments.db` | `SELECT tournament_id, name, status FROM tournaments;` |
| Release links not yet on the playlist | `releases.db` | `SELECT video_id, original_url FROM new_releases WHERE processed = 0;` |
| The saved status | `bot.db` | `SELECT * FROM statuses ORDER BY id DESC LIMIT 3;` |
| Event dates whose reminder thread was posted, one row per event ID and start time (delete a row to have it posted again) | `bot.db` | `SELECT * FROM notified_events ORDER BY notified_at DESC LIMIT 5;` |
| K-Potpourri dates whose picks reminder was posted (delete a row to have it posted again, if it's still before the end of that Friday) | `bot.db` | `SELECT * FROM potpourri_reminders ORDER BY event_date DESC LIMIT 5;` |
| Everyone's picks for a K-Potpourri | `potpourri.db` | `SELECT user_id, position, title, video_id FROM potpourri_picks WHERE number = 37 ORDER BY user_id, position;` |
| K-Potpourri videos played more than once | `potpourri.db` | `SELECT video_id, MAX(title), GROUP_CONCAT(number) FROM potpourri_playlist_videos WHERE status = 'added' GROUP BY video_id HAVING COUNT(*) > 1;` |
| All-time points per song (25 for a 1st place, 1 for a 25th) | `top_songs.db` | `SELECT artist, title, SUM(26 - position) AS points FROM eoy_list_songs WHERE section = 'top_25' GROUP BY artist, title ORDER BY points DESC LIMIT 25;` |
| HMA wins per artist, under their own name | `hmas.db` | `SELECT a.artist, COUNT(*) AS wins FROM hma_winners AS w JOIN hma_nominee_artists AS a ON a.award_year = w.award_year AND a.category_id = w.category_id AND a.nominee_name = w.winner_name WHERE a.relation = 'credited' GROUP BY a.artist ORDER BY wins DESC;` |
| HMA wins per group, counting its members and sub-units | `hmas.db` | the same query without the `WHERE` |
| Closed end of year festivities (delete a year's row to reopen it; its posts stay greyed out) | `bot.db` | `SELECT * FROM end_of_year_closed;` |

### The end of year history

The lists, nominations, ballots and winners of 2020-2025 were collected with Google Forms and imported in
one go, so they have a few differences from later years:

- 2020 has no nominations or honourable mentions. Its ballots were anonymous, so each has a made-up `user_id`:
  -2020001 to -2020012 for the HMAs and -2020101 to -2020115 for the Hall of Fame. The two can't be matched up.
- Some ballots up to 2023 have no 2nd or 3rd choice (`NULL`).
- Members who left and whose ID isn't known also have a negative `user_id` (-1 and -2).
- `hma_winners` is the official result. It can differ from the ballots, because ties were sometimes
  settled by another vote; `tiebreak` says how. `/end-of-year-close` adds each year's winners.
- `hma_nominee_artists` says who each nominee, and so each winner, counts for. `credited` is an artist the
  nominee names. `related` is the group in brackets after them, "Yeji (Itzy)". `/hma-set-nominees` fills it in
  (see "Writing HMA nominees" in the [README](../README.md)); 2020-2026 were checked by hand.
- Three people called Chaewon and two called Nana have been nominated, so their names include their group:
  `Chaewon (April)`.

### The "What Are You Listening To?" history

A list event counts as a WAYLT when its name has "listening to" in it, which is how `/my-listening-to-picks` finds
them. The 12 editions from April 2023 to January 2026 were kept in a spreadsheet and imported in one go, so
they have no links or announcement, and their dates are just the 1st of the edition's month. The three from
April to October 2026 have the spreadsheet's wording in `cleaned_text`; `raw_text` is what the member typed.

Discord user IDs are stored as numbers. In Discord, right-click a member with Developer Mode on and
choose Copy User ID to look one up.

## Fix the file permissions

The bot runs as `nobody:users` (`99:100`) inside the container, the same owner Unraid's shares use,
so new files normally open fine from Windows. Files the bot created before it ran as that user, or
that were copied in by hand, may still belong to `root`, and the bot can't write to those. Fix it in
the Unraid terminal (adjust the path to your data folder):

```bash
cd /mnt/user/appdata/iu-bot
ls -l                                   # look at the owner and permissions
chown -R nobody:users .                 # the account Unraid's SMB shares use
chmod -R u+rwX,g+rwX,o+rX .             # owner and group read/write, others read
```

Unraid also has a built-in **Tools → New Permissions** page that resets ownership and permissions
on shares. It does the same job for the whole share; stop the Docker service or the container first.
*(Check the exact wording on your version.)*

Make sure the `appdata` share is visible to Windows (**Shares → appdata → SMB**). For a private
share, use a Windows login that has read/write access to it.

New databases are created as `99:100` with owner read/write and read-only for everyone else, so a
Windows login that is not the owner can open them read-only. Run the commands above again if you
need to edit them there.

> **Running the container as a different user with `--user`** works only if that account can write
> to the data folder. The image's headless browser (used for tournament brackets) is installed
> where any user can run it.

## Back up and restore

Back up **the whole data folder**: all thirteen `.db` files, and `token.json`.

### One consistent copy (recommended)

Some changes span two files at once (a tournament vote reward changes both `tournaments.db` and
`merch.db`, and a list with a bonus pick changes both `lists.db` and `merch.db`). The bot makes those
all-or-nothing, but a backup only keeps them consistent if the files are copied at the same moment.
So for a backup you can rely on, stop the container, copy the folder, and start it again:

```bash
docker stop iu-bot
cp -a /mnt/user/appdata/iu-bot /mnt/user/backups/iu-bot-$(date +%F)
docker start iu-bot
```

Use your container's name and your own backup location. The Listen Game reveal resumes by itself
after a restart, so this is safe, but it is kinder not to do it in the middle of one.

### Copy while the bot is running

This uses SQLite's own backup, which is safe to do on a live database. Each file is a consistent
snapshot, but the files are taken a moment apart. The snapshots go into a dated folder inside the
data folder:

```bash
docker exec -i iu-bot python - <<'EOF'
import datetime, pathlib, sqlite3

data = pathlib.Path("/app/data")
target = data / "backups" / datetime.date.today().isoformat()
target.mkdir(parents=True, exist_ok=True)

for path in sorted(data.glob("*.db")):
    source = sqlite3.connect(path)
    backup = sqlite3.connect(target / path.name)
    source.backup(backup)
    backup.close()
    source.close()
    print("backed up", path.name)
EOF
```

Delete old ones so they don't pile up (this removes backup folders older than 14 days):

```bash
find /mnt/user/appdata/iu-bot/backups -mindepth 1 -maxdepth 1 -type d -mtime +14 -exec rm -r {} +
```

### The scheduled backup (Unraid)

The production backup is the **Appdata Backup** plugin (Settings -> Appdata Backup), not the
commands above, which are for one-off copies and for checking. Its settings:

| Setting | Value | Why |
| --- | --- | --- |
| Backup type | Stop, backup, start for each container | The container is stopped while its folder is copied, so all thirteen databases are captured at the same moment (the consistent copy described above). |
| Schedule | Daily at 04:00 | The quietest time of day; the bot is offline for only a moment. The Listen Game resumes anything interrupted after a restart. |
| Destination | `/mnt/user/backups/` | The `backups` share is set to **Array** only, so backups are on parity-protected disks, not on the cache SSD that holds the live data. |
| Retention | Delete after 7 days, keep at least 3 | Bounds the space used. |
| Notifications | Errors only | Silence means success, or that it never ran. See the check below. |

The container is not on the plugin's exclude list. If you add a second data folder or move the
container's data mapping, make sure it is still under an appdata source the plugin covers.

**Check it works** (worth doing now and then, and after changing the plugin's settings):

1. Look in `/mnt/user/backups/` for a recent dated backup that contains the iu-bot data.
2. Extract the archive somewhere temporary and check every database:

   ```bash
   for f in extracted/*.db; do echo "$f"; sqlite3 "$f" "PRAGMA integrity_check;"; done
   ```

   Each should print `ok`.

**What it does not cover:** it doesn't protect against the whole NAS being lost (fire, theft, a
power surge). Copy the newest backup off the NAS from time to time. It also keeps only about a
week, so a problem noticed later than that can't be undone from this backup.

### Restore

1. Stop the container.
2. Copy the backed-up `.db` files (and `token.json`) back into the data folder, replacing the
   current ones. Restore all the databases from the same backup.
3. Fix the file permissions if you use Windows tools, then start the container.
4. Check the logs for the usual healthy start.

## Adding a new database

For a new feature that needs its own file:

1. Add a member to the `Database` list in [iu/config.py](../iu/config.py). Its value is the schema
   file name (`EXAMPLE = "example"` means `iu/db/schema/example.sql`, and the environment variable is
   `DB_PATH_EXAMPLE`).
2. Write the schema in `iu/db/schema/example.sql`, using `CREATE TABLE IF NOT EXISTS`.
3. Add `DB_PATH_EXAMPLE=/app/data/example.db` to the `ENV` block in the Dockerfile. If you override paths on the
   Unraid container or in your local `.env`, add it there too.
4. Write the data functions in `iu/db/example.py` using `db_connection(Database.EXAMPLE)`. They
   raise on failure and return `None`, `[]` or a bool for real outcomes (the contract is in
   `iu/db/connection.py`).
5. Build and deploy. The bot creates the file on its first start.
6. [Fix the permissions](#fix-the-file-permissions) of the new file if you use Windows tools.
7. Add the file to the table at the top of this page.

A feature that must change several databases at once can attach the others to one connection
(`db_connection(Database.A, attach=(Database.B,))`); see `iu/db/lists.py` for an example.

## Changing an existing database

The schema files use `CREATE TABLE IF NOT EXISTS`, which does nothing to a table that already
exists, so a change to a live database needs a migration that runs at startup:

- **A new table or index:** add it to the schema file. It is created the next time the bot starts.
- **A new column:** add it to the schema file for new installs, and add an entry to
  `COLUMN_MIGRATIONS` in `iu/db/initialize.py` so existing databases get it.
- **Anything else** (removing or changing a constraint, changing a column's type): SQLite can't do
  this in place. Rebuild the table at startup, only when it has the old shape: save a copy of the database, then
  in one transaction rename the table, create the new one, copy **every** row across, check the counts match and
  drop the old table. `_allow_partial_ballots` is an example, kept in the git history:
  `git show 20227f5:iu/db/initialize.py`.

Once a migration has run on the live databases, it can be removed. The ones up to December 2026 were, so
**a backup from before December 21, 2026 may need them**: after restoring one, start the bot once on the image
`jonhayes37/iu-bot:823f255`, check the log for `Failed to`, then go back to the latest image. (That image also
clears old event reminders in a `bot.db` from before December 13, 2026, after saving a copy of it.)

Those migrations left safety copies in the data folder: `releases.db.before-release-migration`, and
`hmas.db.before-partial-ballots`, `hall_of_fame.db.before-partial-ballots` and
`hmas.db.before-nominee-artists`. Once the bot has run fine for a while, you can delete them.

Some rules for anyone writing queries:

- Foreign keys are enforced and `ON DELETE CASCADE` really cascades, so never use
  `INSERT OR REPLACE` on a table that other tables refer to (it deletes the old row first and wipes
  its children); use `INSERT ... ON CONFLICT DO UPDATE`.
- Keep the default journal mode. Don't switch the databases to WAL, which would make transactions
  across two files no longer all-or-nothing.
