"""Tracked, forward-only schema migrations. Applied automatically at start-up.

Status: python -m backend.migrate --status
Never edit a migration that has been released; add a new one at the end.
"""
import secrets

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS briefs(
      id INTEGER PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
      request TEXT NOT NULL, topic TEXT NOT NULL DEFAULT '',
      content TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'project',
      fields TEXT NOT NULL, mail TEXT NOT NULL, starred INTEGER NOT NULL DEFAULT 0,
      created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS checks(
      id INTEGER PRIMARY KEY, brief_id INTEGER NOT NULL REFERENCES briefs(id) ON DELETE CASCADE,
      label TEXT NOT NULL, done INTEGER NOT NULL, confirmed INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS page_views(
      day TEXT NOT NULL, path TEXT NOT NULL, views INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(day, path))""",
)


def baseline(con):
    """The schema as it was before migrations were tracked. Safe on new and old databases."""
    for statement in SCHEMA:
        con.execute(statement)
    columns = {row[1] for row in con.execute("PRAGMA table_info(briefs)")}
    for column in ("topic", "content", "kind", "updated"):
        if column not in columns:
            default = "'project'" if column == "kind" else "''"
            con.execute(f"ALTER TABLE briefs ADD COLUMN {column} TEXT NOT NULL DEFAULT {default}")
    con.execute("UPDATE briefs SET topic=request WHERE topic=''")
    con.execute("UPDATE briefs SET updated=created WHERE updated='' OR updated IS NULL")
    con.execute("CREATE INDEX IF NOT EXISTS ix_checks_brief_id ON checks(brief_id)")


def indexes(con):
    """Every query on briefs filters by owner. The other indexes were never used and slowed writes."""
    con.execute("CREATE INDEX IF NOT EXISTS ix_briefs_owner_created ON briefs(owner, created, id)")
    for name in ("owner", "title", "topic", "request", "starred", "created"):
        con.execute(f"DROP INDEX IF EXISTS ix_briefs_{name}")


def rate_limits(con):
    """Shared, restart-proof request counters, and the secret used to hash network addresses."""
    con.execute("CREATE TABLE IF NOT EXISTS rate_hits(key TEXT NOT NULL, at REAL NOT NULL)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_rate_hits_key_at ON rate_hits(key, at)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_rate_hits_at ON rate_hits(at)")
    con.execute("CREATE TABLE IF NOT EXISTS meta(name TEXT PRIMARY KEY, value TEXT NOT NULL)")
    con.execute("INSERT OR IGNORE INTO meta VALUES('salt', ?)", (secrets.token_hex(32),))


MIGRATIONS = ((1, "baseline", baseline), (2, "owner index", indexes), (3, "rate limits", rate_limits))


def applied(con):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='schema_migrations'").fetchone():
        return set()
    return {row[0] for row in con.execute("SELECT version FROM schema_migrations")}


def migrate(con):
    """Apply pending migrations in one transaction, so two workers starting together are safe."""
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS schema_migrations(
            version INTEGER PRIMARY KEY, name TEXT NOT NULL,
            applied TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        done = applied(con)
        for version, name, run in MIGRATIONS:
            if version not in done:
                run(con)
                con.execute("INSERT INTO schema_migrations(version, name) VALUES(?, ?)", (version, name))
        con.commit()
    except BaseException:
        con.rollback()
        raise
