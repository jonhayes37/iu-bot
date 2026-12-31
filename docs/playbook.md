# IU bot maintainer playbook

Step-by-step procedures for changing, deploying and troubleshooting the bot. For what the bot
does, see the [README](../README.md). For code conventions, see [CLAUDE.md](../CLAUDE.md).

Other guides:

- [Setup guide](setup.md): the Discord application, the server layout, and every setting.
- [YouTube credentials and quota](youtube.md).
- [Databases](databases.md): inspecting, permissions, backups and adding a new one.
- [End of year playbook](end-of-year.md): the whole end of year season in order, from category
  suggestions to the all-time stats, with the videos.

> **A note on the Unraid steps.** The commands and the repo details below were checked against the
> project. The Unraid menu names and paths are written from general Unraid knowledge and may differ
> slightly on your version. The first time you follow a step, confirm it matches what you see, and
> fix this file if it doesn't. Steps marked *(check)* are the ones most worth confirming.

Setup at a glance:

- **Image:** `jonhayes37/iu-bot` on Docker Hub (a private repo), built for `linux/amd64`.
- **Runs on:** the Unraid NAS as a Docker container.
- **Data:** SQLite files in `/app/data` inside the container, which is mapped to a folder on the NAS.
- **Config:** environment variables set on the container (see [Container settings](#container-settings)).

## 1. Author and deploy a change

### 1.1 Make a branch

```bash
git switch main
git pull
git switch -c short-description-of-change
```

### 1.2 Make and check the change

Set up once:

```bash
uv sync        # creates .venv with the locked dependencies (install uv first: https://docs.astral.sh/uv/)
```

Before every commit:

```bash
uv run pylint iu tests stats  # must exit 0, CI fails on any message
uv run pytest -n 4 --cov=iu   # the whole suite, about 30 seconds; CI requires 95% coverage
```

Changing a dependency: `uv add <package>` (or edit `pyproject.toml` and run `uv lock`), then commit
both `pyproject.toml` and `uv.lock`. CI installs with `--frozen`, so it fails if they disagree.
To move dependencies to newer versions, run `make upgrade-deps` (see [Upgrade the dependencies](#19-upgrade-the-dependencies)).

If you added or changed a slash command, update its section in the README too. If you added a
database column, add it to `COLUMN_MIGRATIONS` in `iu/db/initialize.py` as well as the `.sql`
schema (see CLAUDE.md).

To try the change locally, export the settings and run the bot. The bot does **not** read `.env`
by itself, so load it into the shell first:

```bash
set -a; source .env; set +a
uv run python iu/main.py
```

> **Never run a local bot with the production token while the container is running.** Both would
> connect as IU at once, so every message and command would be answered twice. Stop the container
> first, or use a separate test bot token in your `.env`.

### 1.3 Commit, push and open a pull request

```bash
git add <the files you changed>
git commit -m "Describe what changed and why"
git push -u origin short-description-of-change
```

Open a pull request on GitHub (or run `gh pr create` if you have the GitHub CLI). CI runs
automatically and checks four things: `pylint iu tests stats`, the tests, the 95% coverage minimum, and
a `pip-audit` scan of the runtime dependencies.

CI should be green before you merge. If the tests fail, fix the code or the test rather than merging
red: the suite covers nearly every function, so a failure usually means the change broke something.
When you add or change behaviour, add or update its tests in the same pull request (see
[CLAUDE.md](../CLAUDE.md#testing)).

### 1.4 Merge

When CI is green (and lint always must be), merge the pull request on GitHub, then update your
local copy:

```bash
git switch main
git pull
```

CI also runs on `main` after the merge. Check that it passed.

### 1.5 Build and push the Docker image

Prerequisites:

- Docker must be running. The Makefile starts Colima for you if it isn't (`colima start`).
- Log in to Docker Hub once (Docker remembers it afterwards): `docker login -u jonhayes37`.

From the repo root on `main`:

```bash
make build-push
```

This builds the image for `linux/amd64` (slower on an Apple-silicon Mac, since it runs under
emulation) and pushes it twice: as `jonhayes37/iu-bot` (the `latest` tag) and as
`jonhayes37/iu-bot:<commit>`, using the short hash of the commit you built from. The `.dockerignore`
keeps your `.env`, `credentials.json`, `token.json`, `.git` and `.venv` out of the image.

The commit tag is what you roll back to, so note it down (it is printed at the end). See
[Rolling back](#18-roll-back).

The image is built in two stages. The first installs exactly the versions in `uv.lock`, without the
development tools (pylint, pytest); the second copies the result, adds Chromium, and runs the bot as
a non-root user (see [the container's user](#the-containers-user)).

### 1.6 Update the container in Unraid

Choose a quiet moment: avoid a Listen Game reveal in progress (see
[Restarts and the Listen Game](#restarts-and-the-listen-game)). During the end of year season
(November and December), deploy only fixes, and do dependency upgrades in October (see the
[end of year playbook](end-of-year.md#1-before-the-season-october)). Restarting is safe for open end
of year posts, whose buttons keep working.

1. Open the Unraid web UI and go to the **Docker** tab.
2. Find the IU container. Since the Docker Hub repo is private, Unraid may not be able to check
   for updates on its own. Log in to Docker Hub from the Unraid terminal first *(check)*:

   ```bash
   docker login -u jonhayes37
   ```

   Unraid runs from RAM, so this login is forgotten after a reboot. Repeat it after a reboot.
3. Click the container's icon and choose **Force Update** *(check)* (this pulls the newest image and
   recreates the container with the same settings). If that isn't offered, pull it by hand and
   then use **Restart** or **Edit → Apply**:

   ```bash
   docker pull jonhayes37/iu-bot
   ```

4. Wait for the container to show as started.

### 1.7 Verify the deploy

Open the container's logs (see [Read the logs](#3-read-the-logs)) and look for this sequence
near the top of a healthy start:

```text
Initializing databases...
All databases initialized successfully.
Persistent buttons registered.
Command tree synced to guild <your guild id>
<bot name> has connected to Discord!
Event notifier task started.
K-Potpourri reminder task started.
Tournament resolution task started.
Listen game reminder task started.
Secret poll closing task started.
Status refresh task started.
```

Then try something small in Discord, such as `/check-balance` in `#merch-booth`. If you added a
new command, confirm that it appears (press Ctrl/Cmd+R in Discord if it doesn't).

If a line is missing or you see errors, go to [Troubleshooting](#4-troubleshooting).

### 1.8 Roll back

If the new version misbehaves, use the commit tag of the previous build (step 1.5 prints one for
every push):

1. In Unraid, click the container, choose **Edit**, and change the **Repository** from
   `jonhayes37/iu-bot` to `jonhayes37/iu-bot:<old tag>`.
2. Click **Apply**. Unraid recreates the container from that tag.
3. When you're ready to move forward again, change the repository back to `jonhayes37/iu-bot`.

If you didn't note the tag, look at the tags on Docker Hub or the commit history and pick the commit
before the change. A build made before the tags were introduced can only be recovered by reverting
the change in git, rebuilding and pushing again.

Database changes are not undone by a rollback. New columns stay, which is harmless because older
code ignores them.

### 1.9 Upgrade the dependencies

Do this every month or two, and whenever CI's `pip-audit` step reports a vulnerability. Work on a
branch (step 1.1).

1. See what would change, without changing anything:

   ```bash
   make upgrade-deps-dry-run
   ```

2. Upgrade:

   ```bash
   make upgrade-deps
   ```

   This runs [scripts/upgrade_dependencies.py](../scripts/upgrade_dependencies.py), which lists the
   outdated direct dependencies (`uv tree --outdated --depth 1`), re-pins each one to its latest
   version with `uv add` (in the dev group where it belongs), then runs `uv lock --upgrade` to
   refresh the transitive dependencies. If a step fails it stops, leaving the earlier changes in
   place; review them with `git diff` or undo them with `git checkout pyproject.toml uv.lock`.

3. Review what changed: `git diff pyproject.toml uv.lock`. Major version bumps (for example a
   formatter going from 8 to 9) can change behaviour, so read those.

4. Run the checks (step 1.2): `uv run pylint iu tests stats` and `uv run pytest -n 4 --cov=iu`. Then commit
   `pyproject.toml` and `uv.lock` together; CI installs with `--frozen` and fails if they disagree.

**If Playwright was upgraded, test the image.** The Python package and the Chromium the image
downloads are a matched pair, and nothing in CI launches Chromium, so tests can't catch a break.
Build the image (step 1.5) *without pushing*, or run the bot locally, and render a tournament
bracket to confirm the image still comes out. Only then merge and deploy.

**After upgrading Google's packages** (`google-api-python-client`, `google-auth-*`), also try one
real YouTube action, such as adding a release, since the tests mock every YouTube call.

**What the command doesn't cover.** There is no Dependabot, so nothing opens update pull requests
for you. Now and then, also check by hand: the Python base image and the pinned `uv` version in the
[Dockerfile](../Dockerfile) (`PYTHON_IMAGE` and `COPY --from=ghcr.io/astral-sh/uv:...`), and the
action versions in [.github/workflows/ci.yaml](../.github/workflows/ci.yaml). CI's `pip-audit` step
is the safety net for vulnerable Python packages.

**Deploying:** a dependency change reaches production only when you build and push a new image
(steps 1.5 to 1.7). If something misbehaves afterwards, roll back with step 1.8.

**Why a command and not just `uv lock --upgrade`:** the direct dependencies in `pyproject.toml` are
pinned exactly (`discord.py==2.7.1`), so `uv lock --upgrade` alone never moves them; it only
refreshes the transitive ones. To upgrade one dependency by hand, change its pin with
`uv add "discord.py==2.8.0"` (add `--dev` for a development tool).

## 2. Unraid

### Container settings

In the Docker tab, choose the container and then **Edit**. Turn on **Advanced View** (top right)
to see every field. The settings that matter:

- **Repository:** `jonhayes37/iu-bot`.
- **Environment variables you must set:** `DISCORD_TOKEN` (the bot token) and `DISCORD_GUILD`
  (the server's ID). The image provides defaults for everything else; what each variable does is
  in the [setup guide](setup.md#3-settings-on-the-container).
- **Path mapping:** container path `/app/data` to a folder on the NAS (for example
  `/mnt/user/appdata/iu-bot`). Everything the bot remembers lives there. **If this mapping is
  missing or wrong, the bot loses its data every time the container is recreated.**
- **YouTube token:** `token.json` must be inside that data folder (the bot looks for
  `/app/data/token.json`).
- **Extra Parameters:** `--init --stop-timeout 30 --restart unless-stopped`. `--init` makes
  `docker stop` shut the bot down promptly, and the timeout gives it up to 30 seconds to finish.
  `--restart unless-stopped` makes Docker start the bot again whenever it exits on its own, for
  example after a crash. It waits a little longer after each failed start, up to a minute between
  tries. Stopping the container from the Docker tab still keeps it stopped. Unraid sets no restart
  policy unless you add one *(check)*. After you click **Apply**, confirm it in the Unraid terminal:
  `docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' <container>` should print `unless-stopped`.
- **Autostart:** turn on so the bot returns after a reboot. Autostart only starts the container
  once, when the array starts. Docker's restart policy is what brings the bot back if it exits
  later.

#### After a power cut

When the power comes back, the NAS often finishes booting before the router has internet. The bot
handles this itself: before it logs in, it waits until it can look up `discord.com`. Until then it
logs `Can't look up discord.com yet ... trying again in N seconds`, and it waits longer between
tries, up to a minute. Once the network is back it logs `The network is up; connecting to Discord.`
and starts normally. If it fails in some other way while starting, the restart policy above starts
it again.

### The container's user

The bot does not run as `root`. It runs as user `99:100`, which is `nobody:users`, the account
Unraid's shares use, so the data folder and every database the bot creates belong to the same owner
Windows shares use. Two consequences:

- **First deploy of a non-root image:** the existing files in the data folder are owned by `root`,
  which the bot can no longer write to (it fails at start with `unable to open database file`).
  Once, before updating, run in the Unraid terminal (adjust the path):

  ```bash
  chown -R 99:100 /mnt/user/appdata/iu-bot
  ```

- If you ever run the image with `--user` set to something else, that account must be able to write
  to the data folder.

### Restarts and the Listen Game

The bot does not lose Listen Game progress when it restarts. Rankings are saved when the listener
confirms them, and if a restart interrupts the reveal, the bot resumes it from where it stopped:
automatically within a moment of starting, or by the listener (or GM) running
`/listen-game-submit-ranking` again. A listener who is halfway through choosing songs in the
ranking screen (before pressing **Confirm**) does lose that screen and must run the command again.

### Keep appdata on fast storage

SQLite writes are slow on an array disk protected by parity. Keep the data folder on the SSD/cache
pool *(check)*, and make sure the share is not set to be moved off it by Unraid's mover.

The nightly backup of that folder (and how to check it) is described in
[databases.md](databases.md#the-scheduled-backup-unraid).

### Health status

The image has a healthcheck: every 2 minutes Docker checks that the bot has written its heartbeat
file in the last 5 minutes. The bot writes it every minute while it is connected to Discord. In the
Docker tab the container shows **healthy** or **unhealthy** (newer Unraid versions; otherwise run
`docker ps` and read the status column). **Unhealthy** means the bot's event loop has hung or it has
lost its connection to Discord for several minutes, even though the container is still running.
Docker does not restart an unhealthy container by itself; restart it from the Docker tab and read
the logs from before the restart. The status reads **starting** for the first few minutes after a start.
It does not check the individual background tasks, which log their own errors and keep running.

### Times are UTC in the logs

Container logs and stored timestamps are UTC. The bot uses Eastern time for the daily heart reset
and for the December 1 start of the awards year, so those roll over at midnight Eastern, not UTC.

## 3. Read the logs

In the Unraid Docker tab, click the container's icon and choose **Logs**. Or use the Unraid
terminal:

```bash
docker ps                                  # find the container's name
docker logs --tail 200 <container>         # the last 200 lines
docker logs -f --tail 50 <container>       # follow live; Ctrl+C to stop
docker logs --since 1h <container> | grep -i error
```

The bot logs at INFO level. Problems appear as `ERROR` or `WARNING` lines, and a crash ends with a
Python traceback. Docker rotates old log lines, so if something happened days ago the evidence may
be gone. Note the time an issue happened while it's fresh.

If the container keeps restarting, its state in the Docker tab flips between started and stopped.
Read the last lines of the log, which show why it exited.

## 4. Troubleshooting

### The container starts then stops immediately

- `LoginFailure: Improper token has been passed`: `DISCORD_TOKEN` is missing or wrong. Fix it in
  Edit → Apply.
- `PrivilegedIntentsRequired`: in the Discord Developer Portal, open the bot's settings and turn
  on the **Message Content** and **Server Members** intents.
- Errors mentioning `unable to open database file` or `Failed to initialize DB`: the data folder
  is missing, not mapped, or not writable by the bot's user. Check the path mapping, and that the
  folder is owned by `99:100` (`chown -R 99:100 <folder>`, see [The container's user](#the-containers-user)).

### Slash commands are missing or out of date

- Check the log for `Command tree synced to guild`. If you see `Failed to sync commands`, Discord
  rejected or rate-limited the sync. Restart the container to retry.
- If `DISCORD_GUILD` is not set, commands sync globally and can take a long time to appear.
- Refresh the Discord app with Ctrl/Cmd+R.

### A command says an unexpected error occurred

Find `Unexpected error while handling an interaction` (or `Database error while handling an
interaction`) in the log, at the time you ran the command. The full traceback follows it and names
the cause. Note the command, the time and those lines when asking for help.

### A command says it can only be used in a channel

That is expected: several commands are limited to certain channels (`#merch-booth`,
`#dispatch-news`, `#listen-game` and `#sandbox`). It is not an error.

### YouTube playlists are not updating

- `token.json missing at ...`: the token file isn't in the mapped data folder.
- `YouTube API Quota exceeded`: the daily quota is used up. It resets at midnight Pacific time.
  Songs are still saved; a Listen Game GM catches the playlist up the next day with
  `/listen-game-gm-sync-playlist`.
- `invalid_grant` or other authentication errors: the token has expired or been revoked. Renew it
  by following [YouTube credentials and quota](youtube.md#renewing-the-token). If it keeps dying
  after a week, the Google consent screen is probably still in "Testing" (see that guide).

### A tournament bracket image did not appear

Search the log for `Failed to render HTML to image` or `Failed to compile or render bracket image`.
The bracket is drawn by a headless browser inside the container, which needs enough free memory.
Restart the container and use `/force-close-round` or wait for the next check to try again.

### A Listen Game round seems stuck after a restart

Check the log for `Resuming the reveal for round`. If it isn't there, have the listener run
`/listen-game-submit-ranking`, or a GM run it, which resumes the reveal.

To look inside a database from the container's console, see [Databases](databases.md#look-inside-the-databases).

## 5. Databases

Everything about the database files is in [Databases](databases.md):

- [Looking inside them](databases.md#look-inside-the-databases), from Windows or the container.
- [Fixing their file permissions](databases.md#fix-the-file-permissions) so Windows can open them.
- [Backing up and restoring](databases.md#back-up-and-restore): the nightly backup on the NAS,
  [the encrypted copy in Google Drive](databases.md#the-off-site-copy-google-drive) and what to do
  when its alert arrives, and [restoring](databases.md#restore) from either, even with the NAS gone.
- [Adding a new database](databases.md#adding-a-new-database) and
  [changing an existing one](databases.md#changing-an-existing-database).
