"""Rate limits, concurrency limits and audit logging."""
import hashlib
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from functools import wraps

from flask import g, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import db

audit_log = logging.getLogger("briefready.audit")
VISITOR_COOKIE = "briefready_ai_visitor"
VISITOR_MAX_AGE = 365 * 24 * 60 * 60
AI_WINDOW = 600
AI_LIMIT = 10
DAILY_WINDOW = 86400
_signing_keys = {}
_signing_keys_lock = threading.Lock()
_redis = None
_redis_url = None

_REDIS_AI_LIMIT_SCRIPT = """
local now = tonumber(ARGV[1])
local member = ARGV[2]
local visitor_window = tonumber(ARGV[3])
local visitor_limit = tonumber(ARGV[4])
local daily_window = tonumber(ARGV[5])
local daily_limit = tonumber(ARGV[6])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - visitor_window)
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', now - daily_window)
if redis.call('ZCARD', KEYS[1]) >= visitor_limit then return 1 end
if redis.call('ZCARD', KEYS[2]) >= daily_limit then return 2 end
redis.call('ZADD', KEYS[1], now, member)
redis.call('ZADD', KEYS[2], now, member)
redis.call('PEXPIRE', KEYS[1], visitor_window)
redis.call('PEXPIRE', KEYS[2], daily_window)
return 0
"""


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


def validate_rate_limit_config():
    """Require one shared signing key when visitor cookies must work across machines."""
    secret = os.environ.get("RATE_LIMIT_SECRET", "")
    if secret and len(secret) < 32:
        raise RuntimeError("RATE_LIMIT_SECRET must contain at least 32 characters.")
    if os.environ.get("REDIS_URL") and not secret:
        raise RuntimeError("RATE_LIMIT_SECRET is required when REDIS_URL is configured.")


def _signer():
    secret = os.environ.get("RATE_LIMIT_SECRET")
    if not secret:
        if os.environ.get("REDIS_URL"):
            raise RuntimeError("RATE_LIMIT_SECRET is required when REDIS_URL is configured.")
        path = db.PATH
        with _signing_keys_lock:
            secret = _signing_keys.get(path)
            if secret is None:
                with db.connect() as con:
                    secret = con.execute(
                        "SELECT value FROM meta WHERE name='salt'").fetchone()[0]
                _signing_keys[path] = secret
    return URLSafeTimedSerializer(secret, salt="briefready-ai-visitor-v1")


def visitor_id():
    """Read or create a server-signed, anonymous browser identity for paid-AI quotas."""
    existing = getattr(g, "briefready_ai_visitor", None)
    if existing:
        return existing
    signer = _signer()
    token = request.cookies.get(VISITOR_COOKIE, "")
    try:
        identity = signer.loads(token, max_age=VISITOR_MAX_AGE)
        if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,}", identity):
            raise BadSignature("invalid visitor token")
        g.briefready_ai_visitor = identity
    except (BadSignature, TypeError, ValueError):
        identity = secrets.token_urlsafe(32)
        g.briefready_ai_visitor = identity
        g.briefready_ai_cookie = signer.dumps(identity)
    return identity


def set_visitor_cookie(response):
    token = getattr(g, "briefready_ai_cookie", None)
    if token:
        site_url = os.environ.get("SITE_URL", "").lower()
        secure = request.is_secure or bool(os.environ.get("FLY_APP_NAME")) or site_url.startswith("https://")
        response.set_cookie(VISITOR_COOKIE, token, max_age=VISITOR_MAX_AGE, httponly=True,
                            secure=secure, samesite="Lax", path="/")
    return response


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
    """Paid Gemini calls: 10 per signed browser session per 10 minutes plus a site-wide daily cap."""
    try:
        identity = hashlib.sha256(visitor_id().encode()).hexdigest()
        daily_limit = _number("DAILY_LIMIT", 200)
        redis_url = os.environ.get("REDIS_URL")
        if redis_url:
            reason = _allow_ai_redis(identity, daily_limit)
        else:
            reason = _allow_ai_sqlite(identity, daily_limit)
    except (sqlite3.Error, RateLimitUnavailable):
        g.briefready_ai_limit_reason = "unavailable"
        audit_log.exception("AI limit check failed")
        return False
    if reason:
        g.briefready_ai_limit_reason = reason
        audit_log.warning("rate_limited bucket=ai reason=%s visitor=%s", reason, identity[:16])
        return False
    return True


def ai_limit_message():
    reason = getattr(g, "briefready_ai_limit_reason", None)
    if reason == "unavailable":
        return "AI generation is temporarily unavailable because request limits could not be checked."
    if reason == "site":
        return "The service has reached its daily AI request limit. Please try again tomorrow."
    return "You have reached 10 AI requests in 10 minutes. Please wait a few minutes and try again."


def ai_limit_status():
    return 503 if getattr(g, "briefready_ai_limit_reason", None) == "unavailable" else 429


def _allow_ai_sqlite(identity, daily_limit):
    now = time.time()
    visitor_key = f"ai:visitor:{identity}"
    with db.connect() as con, db.immediate(con):
        con.execute("DELETE FROM rate_hits WHERE at <= ?", (now - DAILY_WINDOW,))
        visitor_count = con.execute(
            "SELECT COUNT(*) FROM rate_hits WHERE key=? AND at>?",
            (visitor_key, now - AI_WINDOW)).fetchone()[0]
        if visitor_count >= AI_LIMIT:
            return "visitor"
        daily_count = con.execute(
            "SELECT COUNT(*) FROM rate_hits WHERE key='ai:all' AND at>?",
            (now - DAILY_WINDOW,)).fetchone()[0]
        if daily_count >= daily_limit:
            return "site"
        con.executemany("INSERT INTO rate_hits(key, at) VALUES(?, ?)",
                        ((visitor_key, now), ("ai:all", now)))
    return None


class RateLimitUnavailable(Exception):
    pass


def _redis_client():
    global _redis, _redis_url
    url = os.environ.get("REDIS_URL")
    if not url:
        return None
    if _redis is None or _redis_url != url:
        try:
            import redis
        except ImportError as error:
            raise RateLimitUnavailable("Redis support is not installed.") from error
        _redis = redis.Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
        _redis_url = url
    return _redis


def _allow_ai_redis(identity, daily_limit):
    client = _redis_client()
    now = int(time.time() * 1000)
    try:
        import redis
        blocked = client.eval(
            _REDIS_AI_LIMIT_SCRIPT,
            2,
            f"briefready:rate:v1:visitor:{identity}",
            "briefready:rate:v1:ai:all",
            now,
            secrets.token_hex(16),
            AI_WINDOW * 1000,
            AI_LIMIT,
            DAILY_WINDOW * 1000,
            daily_limit,
        )
    except redis.exceptions.RedisError as error:
        raise RateLimitUnavailable("Redis rate-limit storage is unavailable.") from error
    return "visitor" if blocked == 1 else "site" if blocked == 2 else None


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
