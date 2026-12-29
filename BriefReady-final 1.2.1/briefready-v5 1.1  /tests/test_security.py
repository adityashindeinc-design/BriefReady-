"""Run from the project folder: python -m tests.test_security"""
import io
import os
import sqlite3
import tempfile
import threading
import itertools
from unittest.mock import patch

TMP = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(TMP, "test.db")
for name in ("GEMINI_API_KEY", "RATE_LIMITS", "DAILY_LIMIT", "PUBLIC_AI_ENDPOINTS"):
    os.environ.pop(name, None)

from reportlab.pdfgen import canvas

from backend import backup, db, guard, migrations, reader
from backend.app import app

c = app.test_client()
ALICE, BOB = {"X-Owner": "a" * 32}, {"X-Owner": "b" * 32}
brief = {"request": "Website for bakery", "mail": "hi", "fields": [], "checks": [["Home", True, True]]}

# --- another visitor cannot read, change or delete a brief by changing the id
one = f"/api/briefs/{c.post('/api/briefs', json=brief, headers=ALICE).get_json()['id']}"
assert c.get(one, headers=BOB).status_code == 404
assert c.patch(one, json={"starred": True}, headers=BOB).status_code == 404
assert c.patch(one, json={"title": "mine now"}, headers=BOB).status_code == 404
assert c.delete(one, headers=BOB).status_code == 404
assert c.get(one, headers=ALICE).get_json()["checks"] == [["Home", True, True]]
assert c.get("/api/briefs", headers={}).status_code == 400

# --- 16 identical saves at the same moment make one brief
for save, args in ((db.save_brief, ("same", [["a", "b" * 100_000]], "", [["x", False, False]])),
                   (db.save_generated_brief, ("topic", "c" * 100_000, "generated"))):
    ids, start = [], threading.Barrier(16)

    def run():
        start.wait()
        with db.connect() as con:
            ids.append(save(con, "c" * 32, *args))

    threads = [threading.Thread(target=run) for _ in range(16)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(ids) == 16 and len(set(ids)) == 1, ids

# --- private answers are never cached; security headers are present
r = c.get("/api/briefs", headers=ALICE)
assert r.headers["Cache-Control"] == "no-store"
assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
assert "script-src 'self'" in r.headers["Content-Security-Policy"]
assert "Strict-Transport-Security" not in r.headers
assert "Strict-Transport-Security" in c.get("/", base_url="https://localhost").headers
assert "max-age=86400" in c.get("/static/vendor/lenis.min.js").headers["Cache-Control"]

# --- other websites cannot submit forms here
for bad in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}, {"Origin": "https://evil.example"},
            {"Origin": "null"}):
    assert c.post("/api/analyse", json={"text": "A website"}, headers=bad).status_code == 403, bad
    assert c.post("/api/read", data={"file": (io.BytesIO(b"hello"), "a.txt")}, headers=bad).status_code == 403
for good in ({"Sec-Fetch-Site": "same-origin"}, {"Origin": "http://localhost"}, {}):
    assert c.post("/api/analyse", json={"text": "A website"}, headers=good).status_code == 200, good

# --- size limits
huge = brief | {"fields": [["a", "z" * 300_000]]}
assert c.post("/api/briefs", json=huge, headers=ALICE).status_code == 400
assert c.post("/api/briefs", json=brief | {"mail": "z" * 1_100_000}, headers=ALICE).status_code == 413
assert c.post("/api/export/pdf", json={"title": "t", "sections": [["a", "b"]],
                                       "checks": [["y" * 300_000, True, True]]}).status_code == 400
assert c.post("/api/mail", json={"items": [{}] * 501, "vague": [], "answers": []}).status_code == 400
with patch.object(db, "MAX_BRIEFS", 1):
    full = c.post("/api/briefs", json=brief | {"request": "Another one"}, headers=ALICE)
    assert full.status_code == 409
    assert c.post("/api/briefs", json=brief, headers=ALICE).status_code == 201  # a repeat is not a new brief

# --- hostile uploads stay within memory limits
sizes = []


def fake_ocr(img):
    sizes.append(img.width * img.height)
    return "words"


out = io.BytesIO()
page = canvas.Canvas(out, pagesize=(14400, 14400))  # about 1 KB, but 3 GB if rendered at full size
page.showPage()
page.save()
with patch("backend.reader.ocr", fake_ocr):
    assert reader.read_pages(out.getvalue()) == (["words"], 1)
assert sizes and sizes[0] <= reader.MAX_OCR_PIXELS * 1.01, sizes
with patch.object(reader, "MAX_IMAGE_PIXELS", 100):
    from PIL import Image
    picture = io.BytesIO()
    Image.new("RGB", (20, 20)).save(picture, "PNG")
    big = c.post("/api/read", data={"file": (io.BytesIO(picture.getvalue()), "a.png")})
    assert big.status_code == 422 and "too large" in big.get_json()["error"]
# the type comes from the content, never the name or the browser's MIME type
fake = c.post("/api/read", data={"file": (io.BytesIO(b"\x7fELF\0\0\0"), "notes.txt", "text/plain")})
assert fake.status_code == 422

# --- all slots busy: a clear "try again", and the rules version still works
with guard.heavy("upload"), patch.object(guard.heavy.__wrapped__, "__defaults__", (0,)):
    r = c.post("/api/read", data={"file": (io.BytesIO(b"hello there"), "a.txt")})
    assert r.status_code == 503 and r.headers["Retry-After"]

# --- rate limits: shared through the database, per caller, and a global AI cap
guard.reset()
codes = [c.post("/api/read", data={"file": (io.BytesIO(b"hello"), "a.txt")}).status_code for _ in range(31)]
assert codes == [200] * 30 + [429], codes
other = c.post("/api/read", data={"file": (io.BytesIO(b"hello"), "a.txt")},
               environ_base={"REMOTE_ADDR": "10.0.0.9"})
assert other.status_code == 200
# a forged header does not give a fresh allowance when no proxy is trusted
assert c.post("/api/read", data={"file": (io.BytesIO(b"hello"), "a.txt")},
              headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 429
with db.connect() as con:
    assert not con.execute("SELECT 1 FROM rate_hits WHERE key LIKE '%127.0.0.1%'").fetchone()
guard.reset()
os.environ["DAILY_LIMIT"] = "2"
with app.test_request_context(environ_base={"REMOTE_ADDR": "10.0.0.1"}):
    assert guard.ai_allowed() and guard.ai_allowed()
with app.test_request_context(environ_base={"REMOTE_ADDR": "10.0.0.2"}):
    assert not guard.ai_allowed()  # new caller, but the site's daily cap is used up
os.environ.pop("DAILY_LIMIT")

# --- paid-AI quotas are per server-signed browser session, not per address or X-Owner
guard.reset()
clock = [1000.0]
visitor_a, visitor_b = app.test_client(), app.test_client()
with patch("backend.guard.time.time", side_effect=lambda: clock[0]), \
        patch("backend.app.generate_content", return_value="generated test content"):
    first = visitor_a.post("/api/generate", json={"topic": "A"})
    assert first.status_code == 200
    cookie = first.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    for _ in range(9):
        assert visitor_a.post("/api/generate", json={"topic": "A"}).status_code == 200
    blocked = visitor_a.post("/api/generate", json={"topic": "A"}, headers={"X-Owner": "f" * 32})
    assert blocked.status_code == 429 and "10 AI requests in 10 minutes" in blocked.get_json()["error"]
    assert visitor_b.post("/api/generate", json={"topic": "B"}).status_code == 200
    clock[0] += 601
    assert visitor_a.post("/api/generate", json={"topic": "A"}).status_code == 200

# Distinct networks/browser sessions have independent visitor allowances.
guard.reset()
network_a, network_b = app.test_client(), app.test_client()
with patch("backend.guard.time.time", side_effect=lambda: clock[0]), \
        patch("backend.app.generate_content", return_value="generated test content"):
    for _ in range(10):
        assert network_a.post(
            "/api/generate", json={"topic": "A"},
            environ_base={"REMOTE_ADDR": "198.51.100.17"},
        ).status_code == 200
    assert network_a.post(
        "/api/generate", json={"topic": "A"},
        environ_base={"REMOTE_ADDR": "198.51.100.17"},
    ).status_code == 429
    assert network_b.post(
        "/api/generate", json={"topic": "B"},
        environ_base={"REMOTE_ADDR": "203.0.113.29"},
    ).status_code == 200

# Separate Redis clients share the same sliding-window state across app instances.
class SharedRedisState:
    def __init__(self):
        self.buckets = {}


class SharedRedisClient:
    def __init__(self, state):
        self.state = state

    def eval(self, script, key_count, visitor_key, global_key, now, member,
             visitor_window, visitor_limit, daily_window, daily_limit):
        assert key_count == 2 and "ZREMRANGEBYSCORE" in script
        now = int(now)
        for key, window in ((visitor_key, visitor_window), (global_key, daily_window)):
            self.state.buckets[key] = [
                (score, token) for score, token in self.state.buckets.get(key, [])
                if score > now - int(window)
            ]
        if len(self.state.buckets[visitor_key]) >= int(visitor_limit):
            return 1
        if len(self.state.buckets[global_key]) >= int(daily_limit):
            return 2
        self.state.buckets[visitor_key].append((now, member))
        self.state.buckets[global_key].append((now, member))
        return 0


guard.reset()
state = SharedRedisState()
redis_clients = itertools.cycle((SharedRedisClient(state), SharedRedisClient(state)))
with patch.dict(os.environ, {"REDIS_URL": "redis://shared.invalid", "RATE_LIMIT_SECRET": "r" * 32}), \
        patch("backend.guard._redis_client", side_effect=lambda: next(redis_clients)), \
        patch("backend.app.generate_content", return_value="generated test content"):
    shared = app.test_client()
    for _ in range(10):
        assert shared.post("/api/generate", json={"topic": "shared"}).status_code == 200
    assert shared.post("/api/generate", json={"topic": "shared"}).status_code == 429

class OfflineRedis:
    def eval(self, *args):
        import redis
        raise redis.exceptions.ConnectionError("Redis is offline")


with patch.dict(os.environ, {"REDIS_URL": "redis://offline.invalid", "RATE_LIMIT_SECRET": "r" * 32}), \
        patch("backend.guard._redis_client", return_value=OfflineRedis()), \
        patch("backend.app.generate_content", return_value="must not be used"):
    unavailable = app.test_client().post("/api/generate", json={"topic": "offline"})
    assert unavailable.status_code == 503 and "limits could not be checked" in unavailable.get_json()["error"]

# --- AI switch, and Gemini is told not to keep requests
os.environ["PUBLIC_AI_ENDPOINTS"] = "off"
assert c.post("/api/generate", json={"topic": "x"}).status_code == 404
assert c.post("/api/research", data={"topic": "x"}).status_code == 404
os.environ.pop("PUBLIC_AI_ENDPOINTS")
from backend.research.ai import generate_content

os.environ["GEMINI_API_KEY"] = "test"
with patch("backend.research.ai.genai.Client") as client:
    client.return_value.interactions.create.return_value.output_text = "ok"
    assert generate_content("x") == "ok"
assert client.return_value.interactions.create.call_args.kwargs["store"] is False
options = client.call_args.kwargs["http_options"]
assert options.timeout == 45_000 and options.retry_options.attempts == 2
os.environ.pop("GEMINI_API_KEY")

# --- a database fault must not break analysis, and must not allow paid calls
with patch("backend.guard._allow_ai_sqlite", side_effect=sqlite3.OperationalError("disk full")):
    assert c.post("/api/analyse", json={"text": "A website"}).status_code == 200
    with app.test_request_context():
        assert guard.ai_allowed() is False

# --- health checks
assert c.get("/healthz").status_code == 200 and c.get("/readyz").status_code == 200
with patch("backend.db.connect", side_effect=sqlite3.OperationalError("down")):
    assert c.get("/healthz").status_code == 200 and c.get("/readyz").status_code == 503

# --- migrations are recorded, repeatable, and keep a copy of an old database first
old = os.path.join(TMP, "old.db")
with sqlite3.connect(old) as con:
    con.executescript("""
        CREATE TABLE briefs(id INTEGER PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
          request TEXT NOT NULL, fields TEXT NOT NULL, mail TEXT NOT NULL,
          starred INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE checks(id INTEGER PRIMARY KEY, brief_id INTEGER NOT NULL, label TEXT NOT NULL,
          done INTEGER NOT NULL, confirmed INTEGER NOT NULL);
        INSERT INTO briefs(owner,title,request,fields,mail) VALUES('o','t','r','[]','m');
        INSERT INTO checks(brief_id,label,done,confirmed) VALUES(1,'private item',0,0);
    """)
before = db.PATH
try:
    db.configure(old)
    db.configure(old)  # a second start changes nothing
    with db.connect() as con:
        assert [r[0] for r in con.execute("SELECT version FROM schema_migrations ORDER BY 1")] == [
            v for v, _, _ in migrations.MIGRATIONS]
        plan = " ".join(r[3] for r in con.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM briefs WHERE owner=? ORDER BY created DESC, id DESC", ("o",)))
        assert "ix_briefs_owner_created" in plan and "TEMP B-TREE" not in plan, plan
        # old databases lack ON DELETE CASCADE: a reused id must not inherit someone's checklist
        assert db.delete(con, "o", 1) == 1
        assert not con.execute("SELECT 1 FROM checks WHERE brief_id=1").fetchone()
    assert backup.verify(old + ".pre-migration-v1.bak")["briefs"] == 1

    # --- backup, verify, restore; nothing is overwritten
    copy = os.path.join(TMP, "copy.bak")
    backup.copy(before, copy)
    restored = os.path.join(TMP, "restored.db")
    backup.copy(copy, restored)
    assert backup.verify(restored) == backup.verify(before)
    try:
        backup.copy(copy, restored)
        raise AssertionError("overwrote an existing database")
    except SystemExit:
        pass
finally:
    db.PATH = before
print("Security tests good")
