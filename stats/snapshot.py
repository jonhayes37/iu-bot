"""
Copies every one of the bot's databases from its server into stats/data/db/ (git-ignored).

    make db-snapshot                                      (settings in stats/data/nas.mk, see stats/README.md)
    uv run python -m stats.snapshot root@192.168.0.10 IUBot

It runs one short Python program inside the bot's container over SSH. That program finds the databases (each
.db file in /app/data, and wherever the container's DB_PATH_<NAME> settings point), opens each one
read-only, so it can't change anything, and sends back a consistent copy even if the bot is busy. The
earlier snapshot is only replaced once every new copy has arrived and passed SQLite's integrity check.
"""

import argparse
import contextlib
import io
import re
import shlex
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from stats.common.database import SNAPSHOT_DIR

# What a file in the copy may be called: a plain name, so none can be written outside the folder
DATABASE_NAME = re.compile(r"[^/\\.][^/\\]*\.db")

# Runs in the container. mode=ro refuses every write; serialize() reads the whole file as one snapshot.
# The settings come last, so the file the bot really uses wins over one with the same name in /app/data.
REMOTE_PROGRAM = """
import contextlib, glob, io, os, sqlite3, sys, tarfile
paths = sorted(glob.glob("/app/data/*.db")) + [p for key, p in os.environ.items() if key.startswith("DB_PATH_") and p]
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
    for name, path in {os.path.basename(path): path for path in paths}.items():
        with contextlib.closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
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


def save(archive: bytes, folder: Path = SNAPSHOT_DIR) -> list[str]:
    """Checks every database in the archive, then puts them all in the folder. Returns their names."""
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as holding, tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        names = tar.getnames()
        if not names:
            raise SnapshotError("the container has no databases")
        for name in names:
            if not DATABASE_NAME.fullmatch(name):
                raise SnapshotError(f"the copy has a file that isn't a database: {name}")
            path = Path(holding) / name
            path.write_bytes(tar.extractfile(name).read())
            try:
                with contextlib.closing(sqlite3.connect(path)) as db:
                    result = db.execute("PRAGMA integrity_check").fetchone()[0]
            except sqlite3.DatabaseError as ex:
                raise SnapshotError(f"{name} arrived damaged: {ex}") from ex
            if result != "ok":
                raise SnapshotError(f"{name} arrived damaged: {result}")
        for name in names:
            (Path(holding) / name).replace(folder / name)
    return names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy the bot's databases (read-only).")
    parser.add_argument("server", help="SSH address of the server, e.g. root@192.168.0.10")
    parser.add_argument("container", help="The bot's container name, e.g. IUBot")
    args = parser.parse_args(argv)
    try:
        names = save(fetch(args.server, args.container))
    except (SnapshotError, OSError, tarfile.TarError) as ex:
        print(f"No snapshot taken, the earlier one is unchanged: {ex}", file=sys.stderr)
        return 1
    print(f"Copied {', '.join(names)} to {SNAPSHOT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
