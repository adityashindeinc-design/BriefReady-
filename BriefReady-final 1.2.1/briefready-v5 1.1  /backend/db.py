"""SQLite storage. Every function runs a fixed number of queries per request (no N+1)."""
import json
import logging
import os
import sqlite3
from contextlib import closing, contextmanager

from . import migrations

PATH = os.path.expanduser(os.environ.get("DB_PATH") or "briefs.db")
MAX_BRIEFS = 500  # per browser ID, so one visitor cannot fill the disk
PAGE_SIZE = 100


class QuotaExceeded(Exception):
    pass


SORTS = {"newest": "b.created DESC, b.id DESC", "oldest": "b.created, b.id",
         "title": "b.title COLLATE NOCASE, b.id", "starred": "b.starred DESC, b.id DESC"}


def connect():
    con = sqlite3.connect(PATH, timeout=10)  # wait for another writer instead of failing
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return closing(con)


@contextmanager
def immediate(con):
    """Take the write lock first, so "check then insert" cannot race another request."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise


def _backup_before_migrating(con):
    """Keep a copy of an existing database before its schema changes."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='briefs'").fetchone():
        return
    pending = [v for v, _, _ in migrations.MIGRATIONS if v not in migrations.applied(con)]
    if not pending:
        return
    target = f"{PATH}.pre-migration-v{pending[0]}.bak"
    if os.path.exists(target):
        return
    partial = f"{target}.{os.getpid()}.tmp"  # a crash must not leave a half copy under the real name
    os.close(os.open(partial, os.O_CREAT, 0o600))
    with closing(sqlite3.connect(partial)) as out:
        con.backup(out)
        # A migration backup must be readable without the source database's WAL sidecar.
        out.execute("PRAGMA journal_mode=DELETE")
    os.replace(partial, target)
    logging.getLogger(__name__).warning("Database backed up to %s before migrating", target)


def initialize():
    special = PATH == ":memory:" or PATH.startswith("file:")
    if not special:
        os.makedirs(os.path.dirname(os.path.abspath(PATH)), exist_ok=True)
    with connect() as con:
        if not special:
            con.execute("PRAGMA journal_mode=WAL")  # readers no longer block the writer
            _backup_before_migrating(con)
        migrations.migrate(con)


initialize()


def configure(path):
    global PATH
    PATH = os.path.expanduser(path)
    initialize()


def list_briefs(con, owner, search, sort, offset=0):
    rows = con.execute(f"""
        SELECT b.id, b.title, b.topic, b.kind, b.created, b.updated, b.starred,
               COUNT(c.id) total, COALESCE(SUM(c.done),0) done
        FROM briefs b LEFT JOIN checks c ON c.brief_id = b.id
        WHERE b.owner = ?
          AND instr(lower(b.title || ' ' || b.topic || ' ' || b.request || ' ' || b.content), lower(?)) > 0
        GROUP BY b.id ORDER BY {SORTS.get(sort, SORTS["newest"])} LIMIT {PAGE_SIZE} OFFSET ?""",
        (owner, search, offset))
    return [dict(r) for r in rows]


def get_brief(con, owner, brief_id):
    rows = con.execute("""
        SELECT b.title, b.request, b.topic, b.content, b.kind, b.created, b.updated,
               b.fields, b.mail, c.label, c.done, c.confirmed
        FROM briefs b LEFT JOIN checks c ON c.brief_id = b.id
        WHERE b.id = ? AND b.owner = ? ORDER BY c.id""", (brief_id, owner)).fetchall()
    if not rows:
        return None
    row = rows[0]
    return {
        "title": row["title"],
        "request": row["request"],
        "topic": row["topic"] or row["request"],
        "content": row["content"],
        "kind": row["kind"],
        "created": row["created"],
        "updated": row["updated"],
        "fields": json.loads(row["fields"]),
        "mail": row["mail"],
        "checks": [[r["label"], bool(r["done"]), bool(r["confirmed"])]
                   for r in rows if r["label"] is not None],
    }


def _check_quota(con, owner):
    if con.execute("SELECT COUNT(*) FROM briefs WHERE owner=?", (owner,)).fetchone()[0] >= MAX_BRIEFS:
        raise QuotaExceeded


def save_brief(con, owner, text, fields, mail, checks):
    title = " ".join(text.split())[:60] or "Untitled brief"
    content = json.dumps({"fields": fields, "mail": mail, "checks": checks}, ensure_ascii=False)
    with immediate(con):
        old = con.execute("SELECT id FROM briefs WHERE owner=? AND kind='project' AND request=? AND content=?",
                          (owner, text, content)).fetchone()
        if old:
            return old["id"]
        _check_quota(con, owner)
        new_id = con.execute(
            """INSERT INTO briefs(owner,title,request,topic,content,kind,fields,mail,updated)
               VALUES(?,?,?,?,?,'project',?,?,CURRENT_TIMESTAMP)""",
            (owner, title, text, text, content, json.dumps(fields), mail),
        ).lastrowid
        con.executemany("INSERT INTO checks(brief_id,label,done,confirmed) VALUES(?,?,?,?)",
                        [(new_id, str(label), bool(done), bool(ok)) for label, done, ok in checks])
    return new_id


def save_generated_brief(con, owner, topic, content, kind, title=None):
    title = " ".join((title or topic).split())[:120] or "Untitled brief"
    with immediate(con):
        old = con.execute("SELECT id FROM briefs WHERE owner=? AND kind=? AND topic=? AND content=?",
                          (owner, kind, topic, content)).fetchone()
        if old:
            return old["id"]
        _check_quota(con, owner)
        return con.execute(
            """INSERT INTO briefs(owner,title,request,topic,content,kind,fields,mail,updated)
               VALUES(?,?,?,?,?,?, '[]', '', CURRENT_TIMESTAMP)""",
            (owner, title, topic, topic, content, kind),
        ).lastrowid


def star(con, owner, brief_id, value):
    with con:
        return con.execute(
            "UPDATE briefs SET starred=?, updated=CURRENT_TIMESTAMP WHERE id=? AND owner=?",
            (value, brief_id, owner),
        ).rowcount


def delete(con, owner, brief_id):
    with con:
        # explicit, because very old databases have no ON DELETE CASCADE and SQLite can reuse an id
        con.execute("DELETE FROM checks WHERE brief_id IN (SELECT id FROM briefs WHERE id=? AND owner=?)",
                    (brief_id, owner))
        return con.execute("DELETE FROM briefs WHERE id=? AND owner=?", (brief_id, owner)).rowcount


def rename(con, owner, brief_id, title):
    with con:
        return con.execute(
            "UPDATE briefs SET title=?, updated=CURRENT_TIMESTAMP WHERE id=? AND owner=?",
            (title, brief_id, owner),
        ).rowcount


def count_view(con, path):
    """First-party page counter: a day, a path and a number. Nothing about the visitor."""
    with con:
        con.execute("""INSERT INTO page_views(day,path,views) VALUES(date('now'),?,1)
                       ON CONFLICT(day,path) DO UPDATE SET views=views+1""", (path,))
