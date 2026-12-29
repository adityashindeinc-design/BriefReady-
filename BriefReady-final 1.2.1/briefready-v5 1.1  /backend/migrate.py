"""python -m backend.migrate [--status]   (uses DB_PATH; the app also migrates at start-up)"""
import os
import sys

from dotenv import load_dotenv

load_dotenv()

if "--status" in sys.argv:
    import sqlite3
    from pathlib import Path

    from .migrations import MIGRATIONS, applied

    path = Path(os.path.expanduser(os.environ.get("DB_PATH") or "briefs.db")).resolve()
    done = set()
    if path.exists():  # read-only: looking at the status must not change anything
        con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        done = applied(con)
        con.close()
    print("database:", path)
    for version, name, _ in MIGRATIONS:
        print(f"{version:>3}  {'applied' if version in done else 'PENDING'}  {name}")
else:
    from . import db  # importing applies pending migrations

    print("Up to date:", db.PATH)
