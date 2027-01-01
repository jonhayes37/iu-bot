# IU bot

IU is the HallyU Discord server's bot. She welcomes new members, replies to keywords with GIFs,
runs the server's heart economy and Merch Booth, hosts the Listen Game, and runs the community's
lists, bracket tournaments and end-of-year awards.

Most features are used through Discord's `/` commands. A few only work in a particular channel
(noted in each section), and IU will tell you if you're in the wrong one. In the tables below,
**Admin** commands are visible only to server administrators, and **GM** commands need the
`Listen Game GM` role.

- [Welcoming members](#welcoming-members)
- [Keyword replies](#keyword-replies)
- [Roles](#roles)
- [Hearts and the Merch Booth](#hearts-and-the-merch-booth)
- [Listen Game](#listen-game)
- [Lists](#lists)
- [Tournaments](#tournaments)
- [End of year: Top 25, Hall of Fame and HMAs](#end-of-year-top-25-hall-of-fame-and-hmas)
- [Secret polls](#secret-polls)
- [Bias cards](#bias-cards)
- [New releases playlist](#new-releases-playlist)
- [Watch parties and events](#watch-parties-and-events)
- [Potpourri playlists](#potpourri-playlists)
- [Trivia nights](#trivia-nights)
- [Bot status](#bot-status)

## Welcoming members

When someone joins the server, IU gives them the `Trainee` role and posts a welcome message in
`#welcome`. The message points them to the rules, the roles channel, the introductions channel,
and an explanation of the heart economy.

## Keyword replies

IU replies to messages that contain certain words or phrases, usually with a GIF or image and
sometimes a line of text. Some replies only appear some of the time, some pick randomly between a
few variations, and a few only trigger in the right context (for example, "ballad" only when the
message includes a link). IU stays quiet in `#roles` and `#dispatch-news`. If you `@` her directly
she'll answer too, anywhere but `#announcements`, where she never replies.

## Roles

The `#roles` channel lists every self-assignable role, grouped by category, with any shorthand
names (aliases) you can use. To change your roles, type a message in that channel:

| Message | What it does |
| --- | --- |
| `add <role>` or `+<role>` | Gives you the role |
| `remove <role>` or `-<role>` | Takes the role away |

You can use the role's name or any of its aliases. IU deletes your message and confirms briefly
so the channel stays tidy.

| Command | Who | Description |
| --- | --- | --- |
| `/register-role role category [aliases]` | Admin | Adds a role to the list under a category (those already in `#roles` are suggested as you type, or type a new one to create it; aliases are comma-separated, and each must not already belong to another role) and refreshes `#roles` |
| `/sync-roles` | Admin | Rebuilds the role list in `#roles` |

## Hearts and the Merch Booth

Hearts are the server's currency. Spend them on perks in the Merch Booth.

### Earning hearts

- **Daily heart:** react to someone's message with the heart emoji (`aGiveHeart` / `giveHeart`) to
  give them a heart. You can give one heart per day, and not to yourself.
- **Popular posts:** when a message gets reactions from 5 different people, its author earns 3 hearts.
- **Tournaments:** vote in every matchup of a round to earn a heart, and one voter wins a bonus
  in each tournament's raffle (see [Tournaments](#tournaments)).
- **Trivia nights:** 15 hearts for 1st place, 10 for 2nd, 5 for 3rd and 3 for everyone else who played
  (see [Trivia nights](#trivia-nights)).
- **Events and giveaways:** admins can award hearts directly or run a random draw.

IU announces heart rewards in `#dispatch-news`.

### Spending hearts

Each Merch Booth item has a short code (SKU), a price, and sometimes a limit
per person. Sold-out items (ones you've hit the limit on) are shown struck through.

| Command | Who | Where | Description |
| --- | --- | --- | --- |
| `/check-balance` | Everyone | `#merch-booth` | Shows how many hearts you have |
| `/view-merch` | Everyone | `#merch-booth` | Lists the perks for sale and what you can still buy |
| `/purchase item_id` | Everyone | `#merch-booth` | Buys one of an item using its code |
| `/purchase-history` | Everyone | `#merch-booth` | Shows everything you've bought |
| `/add-merch item_id name description price [max_per_user]` | Admin | `#dispatch-news` | Adds an item, or updates it if the code already exists. Codes are up to 32 characters, names 100 and descriptions 500, so the booth always fits on screen |
| `/modify-balance users amount reason` | Admin | `#dispatch-news` | Adds or removes the same number of hearts for every mentioned user, each counted once (use a negative amount to remove); everyone is tagged |
| `/random-award users amount reason` | Admin | `#dispatch-news` | Picks a random winner from the mentioned users (each counted once) and awards them hearts; the announcement lists everyone who could have won |
| `/draw-raffle` | Admin | `#dispatch-news` | Draws a winner from everyone holding `RAFFLE` items (more tickets, better odds), announces them, and resets the tickets |

## Listen Game

A turn-based music game. Everyone takes a turn as the **listener**. The listener sets a ruleset,
the other players each submit a YouTube song that fits it, and the listener ranks them all.
Rankings earn points, and whoever has the most points after everyone has had a turn wins.

All Listen Game commands work in `#listen-game`.

### How a game runs

1. **Registration.** A GM opens the game with `/listen-game-create`, choosing a substitute GM who
   runs the GM duties for the round when the GM is the listener. Players press **Join Listen Game!**
   (which gives them the `Listen Game Player` role) or **Leave**.
2. **Start.** The GM runs `/listen-game-start`. IU randomises the turn order and posts and pins it.
3. **Ruleset.** The current listener runs `/listen-game-post-ruleset` to write their ruleset. It
   can be edited while submissions are still open; IU announces any change.
4. **Submissions.** Players run `/listen-game-submit-song url` with a YouTube link (Shorts work too). You can
   resubmit to swap your song. A video someone else has already submitted this round is rejected,
   and the listener doesn't submit. IU adds each song to that round's YouTube playlist (creating
   it automatically) and keeps a live "submissions so far" counter in the channel. The GM is
   notified of each submission.
5. **Approval.** When everyone has submitted, the GM gets a summary, whether the last song came
   from a player, a GM force-submit, or removing the last player who still owed one. They can reject
   duplicates or bad picks, then run `/listen-game-gm-approve-playlist` to close the round. The
   listener receives the playlist by DM. (A round that hits its deadline closes on its own.)
6. **Ranking.** The listener runs `/listen-game-submit-ranking`. They choose songs one at a time,
   starting from last place and working up to first, writing commentary for each. Each pick is
   saved as it's made, so if the bot restarts (or the message is dismissed) the listener can run the
   command again and carry on, or press **Start over**. When the list is complete they press
   **Confirm & Publish Results**.
7. **Reveal.** IU counts the results down in the channel, one song every 15 seconds (with its YouTube embed) and the
   listener's commentary, then posts the round's points and the current standings, and announces
   the next listener. If the bot is restarted mid-reveal it picks up where it left off.
8. **Finish.** After the last turn's points IU posts the final leaderboard (instead of the current standings) and
   links to every round's playlist.

**Scoring:** in a round with N songs, first place earns N points, second N-1, and so on down to 1.

**Reminders and deadlines.** Players who haven't submitted are sent a DM reminder after 48 hours,
then once a day. If the GM set `max_round_days`, submissions close automatically when the time is up
and the listener is told.

### Player commands

| Command | Who | Description |
| --- | --- | --- |
| `/listen-game-post-ruleset` | Listener | Post or update the ruleset for your round |
| `/listen-game-submit-song url` | Players | Submit or replace your song for the current round |
| `/listen-game-submit-ranking` | Listener | Rank the submissions and write commentary. If the reveal was interrupted, run it again to resume |

### GM commands

| Command | Description |
| --- | --- |
| `/listen-game-create substitute_gm [max_round_days]` | Open a new game for registration. `max_round_days` (1 to 14) closes a round automatically after that many days |
| `/listen-game-start` | Close registration and start the game |
| `/listen-game-gm-approve-playlist` | Approve the playlist once everyone has submitted and send it to the listener |
| `/listen-game-gm-reject-song player reason` | Remove a player's submission and DM them the reason |
| `/listen-game-gm-force-start-round skipped_users` | Move to ranking without waiting for late players. You must mention exactly the players who haven't submitted |
| `/listen-game-gm-force-submit player url` | Submit a song on a player's behalf, skipping the usual checks |
| `/listen-game-gm-sync-playlist` | Add any submitted songs that are missing from the YouTube playlist (for example after a YouTube quota limit) |
| `/listen-game-gm-skip-turn player reason` | Skip the current listener's turn, even if they have left the server |
| `/listen-game-gm-remove-player player reason` | Remove a player from the game (not the current listener; skip their turn first). Works for someone who has left the server |
| `/listen-game-gm-swap-players player1 player2` | Swap the turn order of two players who haven't been listener yet |

## Lists

Lists let members submit ranked lists (favourite songs of the year, "what are you listening to",
and so on) through a button and a form, and give admins a clean export.

**For members.** Click **Submit Your List** on an announcement. Enter one entry per line, in the
form `Artist // Song`, with an optional YouTube link:

```text
1. Berry Good // Don't Believe
2. IVE // All Night (https://youtu.be/xU8mQMLx0tk?t=27)
```

Numbering is optional and IU tidies up the formatting. You must enter exactly the number of entries
the event asks for. If something's wrong, IU explains and gives you a **Fix my list** button that
reopens the form with what you typed (it's attached as a file too). Click the button on the
announcement again any time before the event closes to edit your list.

For "What Are You Listening To" events, you can add one bonus entry by owning the **What Are You
Listening To Bonus Pick** perk (`WAYLT`) from the Merch Booth, which is used up when you submit the extra pick.
`/my-listening-to-picks` shows what you picked in every edition since April 2023, and IU mentions it on each new
WAYLT announcement.

| Command | Who | Description |
| --- | --- | --- |
| `/my-listening-to-picks` | Everyone | Shows you (privately) all your "What Are You Listening To" picks, newest first. If they don't all fit in the message, the full list is attached as a file |
| `/create-list-event event_id event_name [expected_count] [placeholder]` | Admin | Posts the announcement with a **Submit Your List** button in the current channel. The event ID can use letters, numbers, `-` and `_`; the name and the placeholder are up to 100 characters (Discord's limit for the form's placeholder). Leave `expected_count` out (or 0) to accept lists of any length |
| `/close-list-event event_id` | Admin | Closes the event and disables its button |
| `/export-lists event_id` | Admin | Uploads two text files: the cleaned lists, and a reference sheet of every entry's link with its start time |

## Tournaments

Bracket tournaments decided by community votes, using Discord's built-in polls in `#tournaments`.

1. An admin starts a tournament with a title, a description, and the entrants in seed order.
   The number of entrants must be a power of two (4, 8, 16, 32, ...).
2. IU posts the bracket image and one poll per Round 1 matchup. Each round lasts a set number of
   days (2 by default).
3. When the polls close, IU tallies the votes, advances the winners, posts the updated bracket,
   and opens the next round. Ties go to the higher seed.
4. After the final, IU announces the champion and posts the completed bracket.

**Rewards:** vote in every matchup of a round to earn a heart. Every vote across the tournament is
also a raffle ticket, and one voter wins 5 hearts when it finishes.

| Command | Who | Description |
| --- | --- | --- |
| `/new-tournament title description entrants [days_per_round]` | Admin | Creates the tournament. Entrants are separated by `\|`, from seed 1 to the lowest seed. The title is up to 100 characters and the description up to 1500, so the start announcement always fits |
| `/force-close-round tournament_id` | Admin | Ends the current round's polls early so IU resolves them on her next check (within about 5 minutes) |

## End of year: Top 25, Hall of Fame and HMAs

The server's end-of-year activities run in phases. Admins post the buttons or run the commands
below, and members respond. Members can change their answers any time before the deadline.
Although the eligibility window ends on November 30, the festivities that follow in December (deadlines on
December 1, voting, exports) still count for that year: everything posted or run for the 2026 awards stays
2026 until the new calendar year.

### Phase 1: Nominations and suggestions

- **The nominations hub.** Admins post one hub with three buttons: a member's ranked **Top 25 Songs**
  of the year (plus 3 honourable mentions, in the same `Artist // Song` format as [Lists](#lists);
  a song can only be on them once, and a refused list comes back with a **Fix my lists** button), their
  **HMA Nominations**, and their **Hall of Fame** nominations. The Hall of Fame form lists everyone
  already inducted, by year, so they aren't nominated again.
- **HallyU Music Awards (HMAs).** The HMA button opens a private menu of pages. Each award family
  (**Daesang**, **Bonsang**, **Fun**) has its own pages of up to 5 categories, in alphabetical order (the
  17 Bonsangs make pages of 5, 5, 5 and 2). A page is a form with a box per category, where members type
  as many nominees as they like, one per line, or leave it blank. Saving a page replaces their nominations
  in those categories and brings the menu back with filled pages ticked and the next empty page in
  green. Pressing a page again shows what they saved, to edit. Nominees in Best Dance Cover and Best
  Vocal Cover need a YouTube link; lines without one aren't saved and are listed so they can be fixed.
- **Saving HMA nominations through the year.** Members don't have to wait for the hub:
  `/add-hma-nomination category nomination` saves nominees in a category, from any channel, at any
  time (the category is suggested as you type). Several can go in at once, separated by `|`
  (`IVE | BABYMONSTER | KiiiKiii`); commas are left alone, since titles like "Love, Money, Fame" have them,
  and a single nominee with commas in it is saved as typed with a tip about `|`. Each pick goes in that
  member's HMA nominations for the awards year it's made in (a pick made in December counts for the next
  year's awards), after any they already have in that category. So the HMA form opens with them filled
  in, one per line, ready to edit, and they count as nominations even if the member never opens the form.
  Each nominee is checked on its own, and the reply says which were saved and why any weren't: a repeat of
  a pick already saved in that category is skipped, a nominee is at most 300 characters, Best Dance Cover
  and Best Vocal Cover picks need a YouTube link, and a category takes picks until they fill its
  1000-character box on the form. `/my-hma-nominations` lists the year's picks and
  `/remove-hma-nomination` deletes one.
- **Category suggestions.** Admins can open a button for members to suggest categories to add or drop.
  Admins then change the category list with `/add-hma-category` and `/remove-hma-category`. A removed
  category disappears from nominations, the ballot and the results, but its data is kept, and adding it
  again with the same ID brings it back. Each family holds at most 25 categories (one menu).

### Phase 2: Voting

After admins set the finalists, `/end-of-year-voting` posts the voting buttons. Ballots are
ranked: 1st choice is worth 3 points, 2nd choice 2, and 3rd choice 1.

- **Hall of Fame:** rank your top 3 nominees.
- **HMAs:** choose a category and rank your top 3 finalists. Categories still waiting for your
  vote are marked with a clock, and finished ones with a tick. A category needs at least 3
  finalists before it can be voted on.

### Writing HMA nominees

`/hma-set-nominees` also records who each nominee counts for in the all-time stats, so how you write a
nominee matters. **Put a member's or sub-unit's group in brackets, straight after their name:**

| You write | Credited | Related group |
| --- | --- | --- |
| `IVE - HEYA` | IVE | |
| `Minho (SHINee)` | Minho | SHINee |
| `Yeji (Itzy) - River` | Yeji | Itzy |
| `Taeyong (NCT 127, NCT) - Ay-yo` | Taeyong | NCT 127, NCT |
| `Irene & Seulgi (Red Velvet)` | Irene & Seulgi | Red Velvet |
| `Yena ft. Bibi - Smiley` | Yena, Bibi | |

- Leave the brackets out when the group has disbanded or they have left it. Nothing is filled in for you.
- `&`, commas, `ft.`, `feat.`, a small `x` and `+` separate artists, and a guest in the title, `(feat. X)`, is credited.
- Brackets in the title are just part of it: `Maniac (orig. Stray Kids)`.
- The group goes after the member: write `Lily (NMIXX)`, not `NMIXX Lily`.

IU's reply lists who each nominee counts for, and points out artists nominated for the first time, an artist
with a group they haven't had before, and anyone who had a group last time but not now. To fix something, run
the command again with the whole list.

### Phase 3: Closing and results

Once final voting is over, `/end-of-year-close` closes the year: every end of year post's buttons are
greyed out, and any button, form or ballot still open for that year refuses. It also saves the results
for good: the winner of each HMA, and the top 3 of the Hall of Fame ballot as that year's Hall of Famers.
If nominees are level on every count, it asks you to pick who won (an HMA can be shared); you can leave
that for later and run the command again. Results already saved are never changed. Closing
can't be undone from Discord, and the year's winners show in the [look-back commands](#looking-back-at-past-hmas)
straight away, so close after the HMAs video if you don't want them spoiled (see the
[end of year playbook](docs/end-of-year.md#close-the-year)). `/end-of-year-results` then exports the top 5 of the Hall of Fame and
every HMA category, with how many people cast at least one HMA ballot. Ties on points go to the nominee with the most 1st choices, then 2nd, then 3rd;
nominees level on every count share a place (marked `T`), and a full tie for 1st is flagged at the
top of the file for a tiebreaker.

| Command | Who | Description |
| --- | --- | --- |
| `/add-hma-nomination category nomination` | Everyone | Saves HMA nominations for this awards year, any time, from any channel; separate several with `\|`. They fill in that category on your HMA nomination form. Each nominee is up to 300 characters; Best Dance Cover and Best Vocal Cover picks need a YouTube link |
| `/my-hma-nominations` | Everyone | Lists the HMA nominations you've saved for this awards year, by category |
| `/remove-hma-nomination nomination` | Everyone | Removes one of your saved HMA nominations for this awards year (picked from a list of them as you type) |
| `/end-of-year-nominations` | Admin | Posts the Top 25, HMA and Hall of Fame nomination buttons |
| `/end-of-year-hma-suggestions` | Admin | Posts the category suggestions button |
| `/export-end-of-year-nominations` | Admin | Exports the Top 25 lists, honourable mentions and Hall of Fame nominations |
| `/hma-nomination-export [year]` | Admin | Exports the HMA nominations, grouped by category |
| `/hma-suggestions-export` | Admin | Exports the category suggestions |
| `/hma-set-nominees category_id nominees` | Admin | Sets the finalists for an active HMA category (the category is suggested as you type) (separated by `\|`): 3 to 25, each up to 100 characters, so the ballot menus can show them |
| `/hall-of-fame-set-nominees nominees` | Admin | Sets the Hall of Fame finalists (separated by `\|`): 3 to 25, each up to 100 characters |
| `/add-hall-of-famer name` | Admin | Inducts someone into the Hall of Fame for the current calendar year (so run it before January 1). Only for exceptions: `/end-of-year-close` inducts the top 3 of the ballot. The Hall of Fame nomination form lists everyone inducted so far, so members don't nominate them again |
| `/add-lifetime-achiever name` | Admin | Gives someone the lifetime achievement award for the current calendar year (so run it before January 1) |
| `/add-hma-category category_id family name` | Admin | Adds an HMA category (or restores a removed one with that ID). The ID is lowercase letters, numbers and `_`; the name is up to 45 characters (the most a form box's title shows) |
| `/remove-hma-category category_id` | Admin | Removes an HMA category from nominations, the ballot and the results, keeping its data |
| `/end-of-year-voting` | Admin | Posts the voting buttons |
| `/end-of-year-close` | Admin | Closes the year's festivities (run it before January 1), greys out the buttons on its suggestions, nominations and voting posts, and saves the HMA winners and new Hall of Famers, asking you about full ties |
| `/end-of-year-results [year]` | Admin | Exports the top 5 in the Hall of Fame and every HMA category and the number of HMA voters, with tiebreaks applied and full ties for 1st flagged |

### Looking back at past HMAs

Anyone can look up past results, and the replies are posted for everyone to see. Awards, artists and years are
suggested as you type, and retired awards are included. A year appears once `/end-of-year-close` has saved its winners, so
nothing shows while voting is open. How people voted is never shown.

A win counts for the artists the nominee names and for the group in its brackets, so `Gaeul (IVE) - Odd` is a win for
both Gaeul and IVE.

| Command | Who | Description |
| --- | --- | --- |
| `/hma-results award year` | Everyone | Every nominee for one award in one year with their points, winner first, and how a tie on points was decided |
| `/hma-winners year` | Everyone | The winner of every award in one year |
| `/hma-award-history award` | Everyone | Who won one award each year |
| `/hma-artist artist` | Everyone | Everything an artist has won, by year, with totals and their best year |
| `/hma-artist-year artist year` | Everyone | What an artist won in one year |

### The Top 100

The server's 100 top songs of each year, from everyone's Top 25 lists. Anyone can look them up, and the replies are
posted for everyone to see. A year appears once an admin has uploaded its final ranking, so upload it after the
video is out. Songs by members and sub-units count for their group too.

| Command | Who | Description |
| --- | --- | --- |
| `/top-100 year [places]` | Everyone | The year's top 25 songs with their points, or places 26-50, 51-75, 76-100 or all of them |
| `/top-100-artist artist` | Everyone | An artist's songs in every year's Top 100, with their total, highest place and best year |
| `/top-100-artists [year]` | Everyone | The 25 artists with the most Top 100 songs, of all time or in one year |
| `/top-100-artist-points` | Everyone | The 25 artists with the most Top 100 points of all time. Every year, a song scores 100 points at #1 down to 1 at #100 (whatever its points in the votes), and a collaboration's points go to everyone in it |
| `/top-100-number-ones` | Everyone | Every year's #1 song |
| `/top-100-set year file` | Admin | Saves a year's final Top 100 from a text file, instead of any saved before for that year |

The Top 100 report writes the file for `/top-100-set` (see [stats/README.md](stats/README.md)). It has one song per
line, in order, and the points can be left out:

```text
25. Blackpink // Go | 42
26. Dayoung (WJSN) // What's a girl to do | 40
```

Put a member's or sub-unit's group in brackets, with the same rules as for
[HMA nominees](#writing-hma-nominees). IU's reply attaches who each song counts for and points out new artists, new
groups, and anyone who had a group before but not this time. If a line can't be read, nothing is saved. To fix
something, upload the whole file again.

## Secret polls

A vote whose result only the admin who started it sees, for things like a tiebreaker revealed later
in a video. IU posts the question with a button per option. Members press one to vote (they're told
privately what they picked and can change it), and nobody sees any counts. When time runs out, IU
greys out the buttons, changes the post to "Voting has closed." and DMs the results to the admin who
started the poll. If the bot was down at closing time, it closes the poll as soon as it's back.

| Command | Who | Description |
| --- | --- | --- |
| `/secret-poll title options [hours]` | Admin | Posts a secret poll in the current channel. Options are separated by `\|`: 2 to 25, each up to 80 characters. Voting stays open for `hours` (24 by default, up to a week) |
| `/secret-poll-results poll` | Admin | Privately shows a poll's votes, open or closed (the poll is suggested as you type). Use it if the DM didn't arrive |

## Bias cards

Show off your favourites with a card once an admin has set yours up.

| Command | Who | Description |
| --- | --- | --- |
| `/my-ultimate-bias [member]` | Everyone | Shows your ultimate bias card (name, group, position, birthday, hometown and why), or another member's |
| `/my-bias-group [member]` | Everyone | Shows your bias group card (group info, your bias, title track, B-track, album and why), or another member's |
| `/create-ultimate-bias member ...` | Admin | Creates a member's ultimate bias card. Each detail is up to 100 characters and the reason up to 3000, so the whole card fits |
| `/update-ultimate-bias member ...` | Admin | Changes selected fields on a member's ultimate bias card |
| `/create-bias-group member ...` | Admin | Creates a member's bias group card. Details are up to 100 characters (members 300, tracks and album 200) and the reason up to 2000, so the whole card fits |
| `/update-bias-group member ...` | Admin | Changes selected fields on a member's bias group card |

If a member's card doesn't exist yet, IU says they haven't unlocked one.

## New releases playlist

Post YouTube links in `#new-releases` and IU adds them to an unlisted YouTube playlist for that
award year, named like "2026 K-Pop Releases". She reacts to your message when a video
is added. A video only counts if it was published in the same award year as your post (an award year
runs from December 1 to November 30). Duplicates are ignored.

The first video of a new award year starts that year's playlist, and IU posts the link in the channel and pins it.

| Command | Who | Description |
| --- | --- | --- |
| `/backfill-new-releases start_date` | Admin | Scans `#new-releases` from a date (`YYYY-MM-DD`) and adds any links that were missed |

## Watch parties and events

IU adds some extras to Discord's scheduled events:

- **Custom length.** Start an event's description with a duration in square brackets, like
  `[1h 30m] Movie night`, and IU sets the event's end time and removes the bracket text.
- **Announcement.** When an event is created, IU announces it in `#community-events`, pings the
  `Watch Parties` role and links the RSVP page.
- **Start-of-event thread.** About 15 minutes before an event begins, IU opens a thread for it
  in `#community-events` and pings everyone who RSVP'd (if anyone did). A repeating event gets a
  thread for each date.
- **K-Potpourri picks.** For an event named "K-Potpourri" and its number (like `K-Potpourri 37`), IU also
  posts a button for sending picks under the announcement; see [Potpourri playlists](#potpourri-playlists).
- **K-Potpourri picks reminder.** IU posts in `#watch-parties` on the Wednesday before at 3pm (Toronto
  time), pinging the `Watch Parties` role to submit their picks by the end of Friday, with a link to the
  button. If the event is created later that week, or IU was offline, the reminder goes out as soon as
  possible, up to the end of Friday. Each date gets one reminder, and there is none once the playlist is made.

## Potpourri playlists

**Sending picks.** Press **Submit Your Picks** on the K-Potpourri post in `#community-events` and enter up to 25
YouTube links, one per line, in the order you want them played. Please keep each video under 10 minutes (IU
doesn't check). Press it again to change them, or send an empty
form to withdraw them. Picks stay open until the playlist is made.

If any line has a problem, nothing is saved, and a button reopens the form with what you typed. A line is
refused when it isn't exactly one YouTube video link, the video is private or deleted, someone else (or you, on
another line) already picked it this time, or it was in one of the last 5 playlists. A video from an older
playlist is accepted, and IU tells you which K-Potpourri it was in.

Whenever someone sends, changes or withdraws picks, IU DMs the admin with how many videos each member has sent.

| Command | Who | Description |
| --- | --- | --- |
| `/create-potpourri-playlist [number] [playlist_title]` | Admin | Shows you who sent picks, lets you choose members to skip, and makes an unlisted YouTube playlist. It uses the earliest unfinished K-Potpourri and the title "K-Potpourri 37" unless you say otherwise. Making it closes the picks |

Members take turns in a fixed order (`POTPOURRI_ORDER` in [iu/config.py](iu/config.py)). Anyone not in it goes
last, in a random order that stays the same for the whole playlist, and IU gives you the lines to add for next
time. Videos in the playlist then count as played; a skipped member's picks, and videos YouTube refused, don't.
If YouTube's daily limit stops it partway, run the command again after it resets to carry on.

## Trivia nights

A hosted, Jeopardy-style game for up to 8 players: two boards of 6 categories with 5 clues each (200 to 1000, then
400 to 2000) and a Final. The host reads the clues, plays any clips and judges the answers; IU runs the board, the
buzzers and the scores.

![The board](docs/trivia/board-preview-clue-picked.png)

### How a game runs

1. **Prepare.** The host writes the game in a text file laid out like [docs/trivia/example.txt](docs/trivia/example.txt)
   and loads it with `/trivia-upload`. Several games can be loaded ahead, and uploading a title again replaces it
   until it starts. A file is only accepted when the whole game is there, with one Daily Double (`*` after the value)
   on the first board and two on the second, and no category name twice on the same board.
2. **Join.** The host runs `/trivia-start` in the event's thread. Players press **Join** (latecomers can too, until
   the game ends), and the host gets a private panel by DM. **Start the game** posts the board and draws who picks first.
3. **Play a clue.** The player whose name is highlighted picks. The host chooses the category and value on the panel,
   reads the clue out, and presses **Post clue**, which shows the clue and the buzzer together.
4. **Buzz.** A second after the first press the buzzers lock, and IU lists everyone who pressed in the order Discord
   received them. There is no time limit on answering: IU waits for the host to press **Right** or **Wrong**.
   - **Right** earns the clue's value and the next pick.
   - **Wrong** costs nothing. The next fastest is up, or the buzzers reopen for whoever hasn't tried. Nobody can buzz
     twice on the same clue.
5. **Daily Doubles** (one on the first board, two on the second) are played only by whoever picked them, for a wager
   of at least 1 (0 for someone without points) and up to their score or the board's highest value, whichever is
   more. A wrong answer loses the wager.
6. **The Final.** Everyone wagers in secret (up to their score, or 1000 if that's more). Once the host posts the clue,
   players have 60 seconds to type an answer, which they can change until time is up. The answers then lock by
   themselves, or earlier if the host locks them. The host judges one player at a time, from the lowest score up,
   and each answer is shown to everyone once it has been judged.
7. **Finish.** IU posts the results and pays the hearts (or not, for a practice game), and announces them in
   `#dispatch-news`. Players who are level share the higher prize.

![The results](docs/trivia/results-preview.png)

**Undo** on the panel takes back the last ruling, "nobody got it", or a clue picked by mistake. Everything is saved as
it happens, so if the bot restarts, `/trivia-panel` carries on from the same point.

**For the host:** keep the panel off the screen you share, and give clips neutral names, since a video's title gives
away the answer. Don't commit a real game file to this repository: it's public.

| Command | Who | Description |
| --- | --- | --- |
| `/trivia-upload file` | Admin | Checks and loads a game, and privately shows both boards. If anything is wrong it lists the lines to fix and saves nothing |
| `/trivia-start game` | Admin | Opens a loaded game in the current thread (suggested as you type). One game is played at a time |
| `/trivia-panel` | Admin | DMs you a new host panel and redraws the game. Whoever runs it becomes the host |
| `/trivia-adjust-score player points` | Admin | Adds points to a player, or takes them away with a negative number |
| `/trivia-skip-ahead clues_left` | Admin | Closes unplayed clues on the current board, lowest values first, until this many are left (0 goes straight to the next round). For practice games, or when time is short. Can't be undone |
| `/trivia-end award_hearts` | Admin | Ends the game now with the scores as they are, with or without hearts |

## Bot status

| Command | Who | Where | Description |
| --- | --- | --- | --- |
| `/set-status [status_text] [days]` | Admin | `#sandbox` | Sets IU's "Listening to" status (up to 128 characters) for 1 to 365 days (7 by default); it is taken down within an hour of expiring. Leave the text out to clear it |
