"""Rate limits, concurrency limits and audit logging."""
import hashlib
import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from functools import wraps

from flask import request

from . import db

audit_log = logging.getLogger("briefready.audit")


def _number(name, default):
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        logging.warning("%s is not a whole number; using %s", name, default)
        return default


def client_id():
    """A salted hash of the caller's address. The address itself is never stored or logged."""
    with db.connect() as con:
        salt = con.execute("SELECT value FROM meta WHERE name='salt'").fetchone()[0]
    return hashlib.sha256(f"{salt}{request.remote_addr}".encode()).hexdigest()[:16]


def allow(key, most, seconds):
    """Sliding window kept in SQLite: shared by all workers and not reset by a restart."""
    now = time.time()
    with db.connect() as con, db.immediate(con):
        con.execute("DELETE FROM rate_hits WHERE at <= ?", (now - 86400,))
        used = con.execute("SELECT COUNT(*) FROM rate_hits WHERE key=? AND at>?", (key, now - seconds)).fetchone()[0]
        if used >= most:
            return False
        con.execute("INSERT INTO rate_hits VALUES(?, ?)", (key, now))
        return True


def reset():
    with db.connect() as con, db.immediate(con):
        con.execute("DELETE FROM rate_hits")


def limits_on():
    """RATE_LIMITS=off is for local load tests only. It never lifts the paid AI limits."""
    return os.environ.get("RATE_LIMITS", "on").lower() != "off"


def ai_allowed():
    """Paid Gemini calls: 10 per caller per 10 minutes and DAILY_LIMIT for the whole site."""
    try:
        who = client_id()
        ok = allow(f"ai:{who}", 10, 600) and allow("ai:all", _number("DAILY_LIMIT", 200), 86400)
    except sqlite3.Error:  # cannot count, so do not spend money
        audit_log.exception("AI limit check failed")
        return False
    if not ok:
        audit_log.warning("rate_limited bucket=ai client=%s", who)
    return ok


def rate_limit(bucket, most, seconds=600):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if limits_on():
                try:
                    who = client_id()
                    if not allow(f"{bucket}:{who}", most, seconds):
                        audit_log.warning("rate_limited bucket=%s client=%s", bucket, who)
                        return ({"error": "Too many requests. Wait a few minutes and try again."}, 429,
                                {"Retry-After": "60"})
                except sqlite3.Error:  # free features keep working if the database is in trouble
                    audit_log.exception("Rate limit check failed")
            return view(*args, **kwargs)
        return wrapped
    return decorate


class Busy(Exception):
    """All slots for slow work are taken."""


# Reading files uses a lot of memory, AI calls mostly wait. Each has its own limit per worker.
_slots = {"upload": threading.BoundedSemaphore(_number("MAX_UPLOAD_JOBS", 1) or 1),
          "ai": threading.BoundedSemaphore(_number("MAX_AI_JOBS", 4) or 1)}


@contextmanager
def heavy(kind, wait=20):
    """Cap slow work so the rest of the site keeps answering. A short queue, then "busy"."""
    if not _slots[kind].acquire(timeout=wait):
        raise Busy
    try:
        yield
    finally:
        _slots[kind].release()


def audit(action, **details):
    """Who did what, without any request text, brief content, owner token or IP address."""
    owner = request.headers.get("X-Owner", "")
    who = hashlib.sha256(owner.encode()).hexdigest()[:12] if owner else "-"
    extra = " ".join(f"{k}={v}" for k, v in details.items())
    try:
        caller = client_id()
    except sqlite3.Error:  # the action already happened; logging must not turn it into an error
        caller = "-"
    audit_log.info("%s owner=%s client=%s %s", action, who, caller, extra)
