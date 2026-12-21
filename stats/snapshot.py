"""
Copies the databases the stats use from the bot's server into stats/data/db/ (git-ignored).

    make stats-snapshot                                   (settings in stats/data/nas.mk, see stats/README.md)
    uv run python -m stats.snapshot root@192.168.0.10 IUBot

It runs one short Python program inside the bot's container over SSH. That program opens each database
read-only, so it can't change anything, and sends back a consistent copy even if the bot is busy. The
earlier snapshot is only replaced once every new copy has arrived and passed SQLite's integrity check.
"""

import argparse
import contextlib
import io
import shlex
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from stats.common.database import SNAPSHOT_DIR

DATABASES = ("hmas.db", "top_songs.db", "hall_of_fame.db")

# Runs in the container. mode=ro refuses every write; serialize() reads the whole file as one snapshot.
REMOTE_PROGRAM = f"""
import contextlib, io, sqlite3, sys, tarfile
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
    for name in {DATABASES!r}:
        with contextlib.closing(sqlite3.connect(f"file:/app/data/{{name}}?mode=ro", uri=True)) as db:
            content = db.serialize()
        entry = tarfile.TarInfo(name)
        entry.size = len(content)
        archive.addfile(entry, io.BytesIO(content))
"""


class SnapshotError(RuntimeError):
    """The snapshot couldn't be taken. The earlier one is still in place."""


def fetch(server: str, container: str) -> bytes:
    """The databases as a tar archive, from the container on the server."""
    # BatchMode: fail instead of waiting for a password when the SSH key isn't accepted
    command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "--", server,
               f"docker exec -i {shlex.quote(container)} python -"]
    result = subprocess.run(command, input=REMOTE_PROGRAM.encode(), capture_output=True, check=False)
    if result.returncode:
        raise SnapshotError(result.stderr.decode(errors="replace").strip() or f"ssh stopped with {result.returncode}")
    return result.stdout


def save(archive: bytes, folder: Path = SNAPSHOT_DIR):
    """Checks every database in the archive, then puts them all in the folder."""
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as holding, tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for name in DATABASES:
            try:
                content = tar.extractfile(name).read()
            except KeyError as missing:
                raise SnapshotError(f"{name} is missing from the copy") from missing
            path = Path(holding) / name
            path.write_bytes(content)
            try:
                with contextlib.closing(sqlite3.connect(path)) as db:
                    result = db.execute("PRAGMA integrity_check").fetchone()[0]
            except sqlite3.DatabaseError as ex:
                raise SnapshotError(f"{name} arrived damaged: {ex}") from ex
            if result != "ok":
                raise SnapshotError(f"{name} arrived damaged: {result}")
        for name in DATABASES:
            (Path(holding) / name).replace(folder / name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy the bot's databases for the stats (read-only).")
    parser.add_argument("server", help="SSH address of the server, e.g. root@192.168.0.10")
    parser.add_argument("container", help="The bot's container name, e.g. IUBot")
    args = parser.parse_args(argv)
    try:
        save(fetch(args.server, args.container))
    except (SnapshotError, OSError, tarfile.TarError) as ex:
        print(f"No snapshot taken, the earlier one is unchanged: {ex}", file=sys.stderr)
        return 1
    print(f"Copied {', '.join(DATABASES)} to {SNAPSHOT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
