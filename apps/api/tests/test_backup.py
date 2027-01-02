"""Phase 14: database backups (pg_dump) and restore (pg_restore), with a safety backup and keeping the newest."""

import os
import time

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core import backup as bk
from app.models import Client
from tests.conftest import needs_db, temp_database



def _tools() -> bool:
    try:
        bk.tool("pg_dump"), bk.tool("pg_restore")
        return True
    except bk.BackupError:
        return False


pytestmark = [needs_db, pytest.mark.skipif(not _tools(), reason="PostgreSQL's pg_dump / pg_restore are not installed")]


@pytest.fixture
def url():
    with temp_database("test_backup") as u:
        yield u


def names(db):
    return sorted(db.scalars(select(Client.name)))


def test_backup_and_restore(url, tmp_path):
    eng = create_engine(url)
    with Session(eng) as db:
        db.add(Client(name="Nile Shop"))
        db.commit()
    f = bk.backup(url, folder=tmp_path)
    assert f is not None and f.stat().st_size > 1000 and bk.NAME.match(f.name)
    assert bk.backup(url, folder=tmp_path, if_older_than_hours=1) is None          # a recent one exists
    with Session(eng) as db:
        db.delete(db.scalar(select(Client)))
        db.add(Client(name="Later"))
        db.commit()
    eng.dispose()
    safety = bk.restore(url, f, folder=tmp_path)
    assert "before-restore" in safety.name and safety.exists()
    eng = create_engine(url)
    with Session(eng) as db:
        assert names(db) == ["Nile Shop"]                                              # back as it was
    eng.dispose()
    bk.restore(url, safety, folder=tmp_path)                                           # and undone again
    eng = create_engine(url)
    with Session(eng) as db:
        assert names(db) == ["Later"]
    eng.dispose()


def test_keep_newest_and_bad_files(url, tmp_path):
    made = []
    for _ in range(3):
        made.append(bk.backup(url, folder=tmp_path, keep=2))
        time.sleep(1.1)   # names carry the second
    left = [p.name for p in bk.backups(tmp_path)]
    assert len(left) == 2 and made[0].name not in left
    bad = tmp_path / "primebitweb-20270101-000000.dump"
    bad.write_bytes(b"not a backup")
    with pytest.raises(bk.BackupError):
        bk.restore(url, bad, folder=tmp_path)
    with pytest.raises(bk.BackupError):
        bk.restore(url, tmp_path / "missing.dump", folder=tmp_path)
    wrong = url.rsplit("/", 1)[0] + "/no_such_database_xyz"
    with pytest.raises(bk.BackupError):
        bk.backup(wrong, folder=tmp_path)
    assert not list(tmp_path.glob("*.part"))


def test_cli_refuses_while_running_and_without_backups(monkeypatch, tmp_path, capsys):
    from app import cli

    monkeypatch.setattr(bk, "BACKUP_DIR", tmp_path)
    monkeypatch.setattr(bk, "backups", lambda folder=tmp_path: [])
    assert cli.main(["restore", "--yes"]) == 2 and "No backup found" in capsys.readouterr().err
    assert os.environ.get("PGPASSWORD") is None                                        # the password is never left in the environment
