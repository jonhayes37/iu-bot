"""Copying the bot's databases. Nothing here contacts a server."""

import contextlib
import io
import sqlite3
import subprocess
import sys
import tarfile

import pytest

from stats import snapshot
from stats.snapshot import REMOTE_PROGRAM, SnapshotError, fetch, main, save

DATABASES = ("hall_of_fame.db", "hmas.db", "top_songs.db")


@pytest.fixture(name="live")
def _live(tmp_path):
    """Stands in for the container's /app/data."""
    folder = tmp_path / "live"
    folder.mkdir()
    for name in DATABASES:
        _create(folder / name, name)
    return folder


def _create(path, value):
    with contextlib.closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE t (value TEXT)")
        db.execute("INSERT INTO t VALUES (?)", (value,))
        db.commit()


def _archive(live) -> bytes:
    """What the program sends back when it runs against the stand-in folder."""
    program = REMOTE_PROGRAM.replace("/app/data", str(live))
    return subprocess.run([sys.executable, "-"], input=program.encode(), capture_output=True, check=True).stdout


def _value(path):
    with contextlib.closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT value FROM t").fetchone()[0]


def test_every_database_is_copied_and_the_originals_are_untouched(live, tmp_path):
    before = {name: (live / name).read_bytes() for name in DATABASES}

    save(_archive(live), tmp_path / "copy")

    assert [_value(tmp_path / "copy" / name) for name in DATABASES] == list(DATABASES)
    assert {name: (live / name).read_bytes() for name in DATABASES} == before
    assert sorted(path.name for path in (tmp_path / "copy").iterdir()) == sorted(DATABASES)


def test_other_files_in_the_folder_are_left_out(live, tmp_path):
    (live / "token.json").write_text("secret")
    (live / "hmas.db.before-nominee-artists").write_bytes(b"old copy")

    assert save(_archive(live), tmp_path / "copy") == list(DATABASES)


def test_a_database_kept_somewhere_else_is_found_from_the_settings(live, tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _create(elsewhere / "hmas.db", "the one in use")
    _create(elsewhere / "extra copy.2.db", "extra")
    monkeypatch.setenv("DB_PATH_HMAS", str(elsewhere / "hmas.db"))
    monkeypatch.setenv("DB_PATH_EXTRA", str(elsewhere / "extra copy.2.db"))

    save(_archive(live), tmp_path / "copy")

    assert _value(tmp_path / "copy" / "hmas.db") == "the one in use"
    assert _value(tmp_path / "copy" / "extra copy.2.db") == "extra"


def test_a_container_without_databases_is_reported(tmp_path):
    with pytest.raises(SnapshotError, match="no databases"):
        save(_archive(tmp_path / "nothing"), tmp_path / "copy")


@pytest.mark.parametrize("name", ["../outside.db", "/tmp/outside.db", "notes.txt"])
def test_only_plainly_named_databases_are_written(tmp_path, name):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        archive.addfile(tarfile.TarInfo(name))

    with pytest.raises(SnapshotError, match="isn't a database"):
        save(buffer.getvalue(), tmp_path / "copy")

    assert not list((tmp_path / "copy").iterdir())


def test_the_program_only_opens_databases_read_only():
    assert "mode=ro" in REMOTE_PROGRAM
    assert "execute" not in REMOTE_PROGRAM


def test_a_damaged_copy_leaves_the_earlier_snapshot(live, tmp_path):
    folder = tmp_path / "copy"
    save(_archive(live), folder)
    (live / "top_songs.db").write_bytes(b"SQLite format 3\x00" + b"garbage" * 1000)

    with pytest.raises((SnapshotError, subprocess.CalledProcessError)):
        save(_archive(live), folder)

    assert _value(folder / "top_songs.db") == "top_songs.db"


class TestFetch:
    """The SSH command."""

    @pytest.fixture(name="ssh")
    def _ssh(self, monkeypatch):
        calls = []

        def answer(returncode=0, stdout=b"archive", stderr=b""):
            def run(command, **options):
                calls.append((command, options))
                return subprocess.CompletedProcess(command, returncode, stdout, stderr)
            monkeypatch.setattr(snapshot.subprocess, "run", run)
            return calls
        return answer

    def test_the_program_runs_in_the_container(self, ssh):
        calls = ssh()

        assert fetch("root@nas", "IU Bot") == b"archive"

        [(command, options)] = calls
        assert command[-2:] == ["root@nas", "docker exec -i 'IU Bot' python -"]
        assert options["input"] == REMOTE_PROGRAM.encode()

    @pytest.mark.parametrize("stderr, message", [(b"Permission denied\n", "Permission denied"),
                                                 (b"", "ssh stopped with 255")])
    def test_a_failed_connection_is_explained(self, ssh, capsys, stderr, message):
        ssh(returncode=255, stdout=b"", stderr=stderr)

        assert main(["root@nas", "IUBot"]) == 1

        assert f"No snapshot taken, the earlier one is unchanged: {message}" in capsys.readouterr().err

    def test_an_answer_that_is_not_an_archive(self, ssh, capsys, monkeypatch, tmp_path):
        ssh(stdout=b"hello")
        monkeypatch.setattr(save, "__defaults__", (tmp_path,))

        assert main(["root@nas", "IUBot"]) == 1

        assert "No snapshot taken" in capsys.readouterr().err

    def test_success(self, ssh, live, capsys, monkeypatch, tmp_path):
        ssh(stdout=_archive(live))
        monkeypatch.setattr(save, "__defaults__", (tmp_path / "copy",))

        assert main(["root@nas", "IUBot"]) == 0

        assert "Copied hall_of_fame.db, hmas.db, top_songs.db" in capsys.readouterr().out
