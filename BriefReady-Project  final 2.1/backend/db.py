"""SQLite storage. Every function runs ONE query per request (no N+1)."""
import json
import os
import sqlite3
import tempfile
from contextlib import closing

DEFAULT_PATH = os.path.join(tempfile.gettempdir(), "briefs.db") if os.environ.get("VERCEL") else "briefs.db"
PATH = os.path.expanduser(os.environ.get("DB_PATH", DEFAULT_PATH))
if PATH != ":memory:" and not PATH.startswith("file:"):
    os.makedirs(os.path.dirname(os.path.abspath(os.path.expanduser(PATH))), exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS briefs(
  id INTEGER PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
  request TEXT NOT NULL, topic TEXT NOT NULL DEFAULT '',
  content TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'project',
  fields TEXT NOT NULL, mail TEXT NOT NULL, starred INTEGER NOT NULL DEFAULT 0,
  created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS checks(
  id INTEGER PRIMARY KEY, brief_id INTEGER NOT NULL REFERENCES briefs(id) ON DELETE CASCADE,
  label TEXT NOT NULL, done INTEGER NOT NULL, confirmed INTEGER NOT NULL);
"""
INDEXES = """
CREATE INDEX IF NOT EXISTS ix_briefs_owner ON briefs(owner);
CREATE INDEX IF NOT EXISTS ix_briefs_title ON briefs(title);
CREATE INDEX IF NOT EXISTS ix_briefs_topic ON briefs(topic);
CREATE INDEX IF NOT EXISTS ix_briefs_request ON briefs(request);
CREATE INDEX IF NOT EXISTS ix_briefs_starred ON briefs(starred);
CREATE INDEX IF NOT EXISTS ix_briefs_created ON briefs(created);
CREATE INDEX IF NOT EXISTS ix_checks_brief_id ON checks(brief_id);
"""

SORTS = {"newest": "b.created DESC, b.id DESC", "oldest": "b.created, b.id",
         "title": "b.title COLLATE NOCASE, b.id", "starred": "b.starred DESC, b.id DESC"}


def connect():
    con = sqlite3.connect(PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return closing(con)


def initialize():
    with connect() as con:
        con.executescript(SCHEMA)
        columns = {row["name"] for row in con.execute("PRAGMA table_info(briefs)")}
        migrations = {
            "topic": "TEXT NOT NULL DEFAULT ''",
            "content": "TEXT NOT NULL DEFAULT ''",
            "kind": "TEXT NOT NULL DEFAULT 'project'",
            "updated": "TEXT NOT NULL DEFAULT ''",
        }
        for column, definition in migrations.items():
            if column not in columns:
                con.execute(f"ALTER TABLE briefs ADD COLUMN {column} {definition}")
        con.execute("UPDATE briefs SET topic=request WHERE topic=''")
        con.execute("UPDATE briefs SET updated=created WHERE updated='' OR updated IS NULL")
        con.executescript(INDEXES)


initialize()


def configure(path):
    global PATH
    PATH = os.path.expanduser(path)
    if PATH != ":memory:" and not PATH.startswith("file:"):
        os.makedirs(os.path.dirname(os.path.abspath(PATH)), exist_ok=True)
    initialize()


def list_briefs(con, owner, search, sort):
    rows = con.execute(f"""
        SELECT b.id, b.title, b.topic, b.kind, b.created, b.updated, b.starred,
               COUNT(c.id) total, COALESCE(SUM(c.done),0) done
        FROM briefs b LEFT JOIN checks c ON c.brief_id = b.id
        WHERE b.owner = ?
          AND instr(lower(b.title || ' ' || b.topic || ' ' || b.request || ' ' || b.content), lower(?)) > 0
        GROUP BY b.id ORDER BY {SORTS.get(sort, SORTS["newest"])} LIMIT 100""", (owner, search))
    return [dict(r) for r in rows]


def get_brief(con, owner, brief_id):
    rows = con.execute("""
        SELECT b.request, b.topic, b.content, b.kind, b.created, b.updated,
               b.fields, b.mail, c.label, c.done, c.confirmed
        FROM briefs b LEFT JOIN checks c ON c.brief_id = b.id
        WHERE b.id = ? AND b.owner = ? ORDER BY c.id""", (brief_id, owner)).fetchall()
    if not rows:
        return None
    row = rows[0]
    return {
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


def save_brief(con, owner, text, fields, mail, checks):
    title = " ".join(text.split())[:60] or "Untitled brief"
    content = json.dumps({"fields": fields, "mail": mail, "checks": checks}, ensure_ascii=False)
    with con:
        new_id = con.execute(
            """INSERT INTO briefs(owner,title,request,topic,content,kind,fields,mail,updated)
               VALUES(?,?,?,?,?,'project',?,?,CURRENT_TIMESTAMP)""",
            (owner, title, text, text, content, json.dumps(fields), mail),
        ).lastrowid
        con.executemany("INSERT INTO checks(brief_id,label,done,confirmed) VALUES(?,?,?,?)",
                        [(new_id, str(label), bool(done), bool(ok)) for label, done, ok in checks])
    return new_id


def save_generated_brief(con, owner, topic, content, kind):
    title = " ".join(topic.split())[:60] or "Untitled brief"
    with con:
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
        return con.execute("DELETE FROM briefs WHERE id=? AND owner=?", (brief_id, owner)).rowcount
