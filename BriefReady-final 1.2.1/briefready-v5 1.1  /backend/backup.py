"""Safe SQLite backup, check and restore. Works while the app is running.

  python -m backend.backup create [file]        copy the live database
  python -m backend.backup verify <file>        integrity check and row counts
  python -m backend.backup restore <file> <new> copy a backup to a NEW database file

Nothing here overwrites or deletes a file. Reads DB_PATH (default briefs.db).
"""
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv


def copy(source, target):
    source, target = Path(source).resolve(), Path(target).resolve()
    if not source.is_file():
        raise SystemExit(f"No database at {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.close(os.open(target, os.O_CREAT | os.O_EXCL, 0o600))  # private, never overwrite
    except FileExistsError:
        raise SystemExit(f"{target} already exists. Choose a new name.") from None
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        # Backups and restored copies must be standalone, not dependent on a source WAL file.
        dst.execute("PRAGMA journal_mode=DELETE")
    return target


def verify(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise SystemExit(f"No database at {path}")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as con:
        result = con.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise SystemExit(f"Integrity check FAILED: {result}")
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}


def main(args):
    load_dotenv()
    live = os.path.expanduser(os.environ.get("DB_PATH") or "briefs.db")
    if args[:1] == ["create"] and len(args) <= 2:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out = copy(live, args[1] if len(args) == 2 else f"{live}.{stamp}.bak")
        print("Backup written:", out, verify(out))
    elif args[:1] == ["verify"] and len(args) == 2:
        print("OK", verify(args[1]))
    elif args[:1] == ["restore"] and len(args) == 3:
        verify(args[1])
        out = copy(args[1], args[2])
        print(f"Restored to {out}. Stop the app, set DB_PATH to this file, then start it.")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
