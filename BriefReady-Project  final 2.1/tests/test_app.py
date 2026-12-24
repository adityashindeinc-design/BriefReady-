"""Run from the project folder: python -m tests.test_app"""
import io
import os
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

from PIL import Image
import pytesseract

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from backend import db
from backend.app import app

c = app.test_client()
r = c.post("/api/analyse", json={"text": "We need a website with a contact form. No login. ASAP."}).get_json()
labels = [i["label"] for i in r["items"]]
assert {"Website", "Contact form", "Not required: User login / accounts"} <= set(labels)
page_conflict = c.post(
    "/api/analyse", json={"text": "The project should have 5 pages or 8 pages."}
).get_json()
page_counts = {i["label"]: i["status"] for i in page_conflict["items"]
               if i["topic"] == "pages" and i["label"] in ("5 pages", "8 pages")}
assert page_counts == {"5 pages": "unclear", "8 pages": "unclear"}
assert any("Which page count is correct?" in q["q"] for q in page_conflict["questions"])
assert "Which page count is correct?" in page_conflict["mail"]

equivalent_page_counts = c.post(
    "/api/analyse", json={"text": "The project needs five pages and 5 pages."}
).get_json()
equivalent = [i for i in equivalent_page_counts["items"]
              if i["topic"] == "pages" and i["label"] == "5 pages"]
assert len(equivalent) == 1 and equivalent[0]["status"] == "confirmed"
assert not any("Which page count is correct?" in q["q"] for q in equivalent_page_counts["questions"])

for numeric_date in ("15/01/2027", "15-01-2027", "2027-01-15"):
    dated = c.post("/api/analyse", json={"text": f"The deadline is {numeric_date}."}).get_json()
    assert any(i["topic"] == "timeline" and i["label"] == f"Timeline: {numeric_date}"
               and i["status"] == "confirmed" for i in dated["items"])
m = c.post("/api/mail", json={"items": r["items"], "vague": r["vague"],
                              "answers": [{"key": "budget", "label": "Budget", "answer": "500"}]}).get_json()
assert "Budget: 500" in m["mail"] and m["score"] > r["score"]
assert c.post("/api/analyse", json={"text": " "}).status_code == 400
for filename, content in (
    ("broken.pdf", b"%PDF-1.4 broken"),
    ("broken.docx", b"PK\x03\x04bad"),
):
    unreadable = c.post(
        "/api/read",
        data={"file": (io.BytesIO(content), filename)},
        content_type="multipart/form-data",
    )
    assert unreadable.status_code == 422
    assert unreadable.is_json and unreadable.get_json()["error"]
truncated_image = io.BytesIO()
Image.new("RGB", (40, 40), "white").save(truncated_image, format="PNG")
unreadable_image = c.post(
    "/api/read",
    data={"file": (io.BytesIO(truncated_image.getvalue()[:60]), "truncated.png")},
    content_type="multipart/form-data",
)
assert unreadable_image.status_code == 422
assert unreadable_image.is_json and unreadable_image.get_json()["error"]
with patch("backend.reader.pytesseract.image_to_string",
           side_effect=pytesseract.TesseractNotFoundError()):
    ocr_unavailable = c.post(
        "/api/read",
        data={"file": (io.BytesIO(truncated_image.getvalue()), "scan.png")},
        content_type="multipart/form-data",
    )
assert ocr_unavailable.status_code == 503
assert ocr_unavailable.get_json()["error"] == "Scanned-file OCR is unavailable on this server."
assert c.post("/api/generate", json={"topic": "  "}).status_code == 400
assert c.post("/api/generate", json={}).status_code == 400
with patch("backend.app.generate_content", return_value="Generated answer") as generate_content:
    generated = c.post("/api/generate", json={"topic": "  Hybrid solar  "})
assert generated.status_code == 200
assert generated.get_json() == {
    "success": True, "topic": "Hybrid solar", "content": "Generated answer"
}
assert "Hybrid solar" in generate_content.call_args.args[0]
with patch("backend.app.generate_content", return_value=None):
    assert c.post("/api/generate", json={"topic": "Solar energy"}).status_code == 502
assert c.post("/api/mail", json={}).status_code == 400
assert b"BriefReady" in c.get("/").data
h = {"X-Owner": "a" * 32}
body = {"request": "Website for bakery", "mail": "hi", "fields": [], "checks": [["Home", True, True]]}
for _ in range(50):
    assert c.post("/api/briefs", json=body, headers=h).status_code == 201

queries = []  # prove: 50 briefs are listed with ONE query
with db.connect() as con:
    con.set_trace_callback(queries.append)
    found = db.list_briefs(con, "a" * 32, "bakery", "title")
assert len(found) == 50 and found[0]["done"] == 1 and len(queries) == 1

one = f"/api/briefs/{found[0]['id']}"
assert c.get(one, headers={"X-Owner": "b" * 32}).status_code == 404  # others can't read it
assert c.patch(one, json={"starred": True}, headers=h).status_code == 204
assert c.get(one, headers=h).get_json()["checks"] == [["Home", True, True]]
assert c.delete(one, headers=h).status_code == 204

generated_body = {
    "topic": "Hybrid solar and wind",
    "content": "Complete generated brief with searchable turbine-storage findings.",
    "kind": "generated",
}
created = c.post("/api/briefs", json=generated_body, headers=h)
assert created.status_code == 201
generated_id = created.get_json()["id"]
saved = c.get(f"/api/briefs/{generated_id}", headers=h).get_json()
assert saved["topic"] == generated_body["topic"] and saved["content"] == generated_body["content"]
assert saved["kind"] == "generated" and saved["created"] and saved["updated"]
assert c.get("/api/briefs/?q=turbine-storage", headers=h).get_json()[0]["id"] == generated_id

env = os.environ.copy()
env.update(BRIEF_ID=str(generated_id), BRIEF_OWNER="a" * 32)
restart_check = subprocess.check_output(
    [sys.executable, "-c",
     "import os\nfrom backend import db\n"
     "with db.connect() as con:\n"
     " print(db.get_brief(con, os.environ['BRIEF_OWNER'], int(os.environ['BRIEF_ID']))['content'])"],
    cwd=os.path.dirname(os.path.dirname(__file__)), env=env, text=True,
)
assert generated_body["content"] in restart_check

with tempfile.TemporaryDirectory() as vercel_tmp:
    vercel_env = os.environ.copy()
    vercel_env.pop("DB_PATH", None)
    vercel_env.update(VERCEL="1", TMPDIR=vercel_tmp)
    vercel_db_path = subprocess.check_output(
        [sys.executable, "-c", "from backend import db; print(db.PATH)"],
        cwd=os.path.dirname(os.path.dirname(__file__)), env=vercel_env, text=True,
    )
    assert vercel_db_path.strip() == os.path.join(vercel_tmp, "briefs.db")

sort_a = c.post("/api/briefs", json={"topic": "Sort alpha", "content": "Alpha"}, headers=h).get_json()["id"]
sort_b = c.post("/api/briefs", json={"topic": "Sort beta", "content": "Beta"}, headers=h).get_json()["id"]
newest = c.get("/api/briefs?q=Sort&sort=newest", headers=h).get_json()
oldest = c.get("/api/briefs?q=Sort&sort=oldest", headers=h).get_json()
assert [item["id"] for item in newest] == [sort_b, sort_a]
assert [item["id"] for item in oldest] == [sort_a, sort_b]
assert c.get("/api/briefs/invalid", headers=h).status_code == 404
assert c.get("/api/briefs/999999", headers=h).status_code == 404
assert c.delete(f"/api/briefs/{generated_id}", headers=h).status_code == 204
assert c.get(f"/api/briefs/{generated_id}", headers=h).status_code == 404

empty_owner = {"X-Owner": "b" * 32}
assert c.get("/api/briefs", headers=empty_owner).get_json() == []
empty_id = c.post("/api/briefs", json={"topic": "Temporary", "content": "Delete me"},
                  headers=empty_owner).get_json()["id"]
assert c.delete(f"/api/briefs/{empty_id}", headers=empty_owner).status_code == 204
assert c.get("/api/briefs", headers=empty_owner).get_json() == []

with patch("backend.db.connect", side_effect=sqlite3.OperationalError("database unavailable")):
    failed = c.get("/api/briefs", headers=h)
assert failed.status_code == 500
assert "Could not access saved briefs" in failed.get_json()["error"]

legacy_path = os.path.join(tempfile.mkdtemp(), "legacy.db")
with sqlite3.connect(legacy_path) as legacy:
    legacy.executescript("""
        CREATE TABLE briefs(
          id INTEGER PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, request TEXT NOT NULL,
          fields TEXT NOT NULL, mail TEXT NOT NULL, starred INTEGER NOT NULL DEFAULT 0,
          created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE checks(
          id INTEGER PRIMARY KEY, brief_id INTEGER NOT NULL, label TEXT NOT NULL,
          done INTEGER NOT NULL, confirmed INTEGER NOT NULL);
        INSERT INTO briefs(owner,title,request,fields,mail)
        VALUES('c','Legacy title','Legacy topic','[]','Legacy mail');
    """)
old_path = db.PATH
try:
    db.PATH = legacy_path
    db.initialize()
    with db.connect() as con:
        migrated = db.get_brief(con, "c", 1)
        next_id = db.save_generated_brief(con, "c", "New topic", "New content", "generated")
        saved_after_migration = db.get_brief(con, "c", next_id)
    assert migrated["topic"] == "Legacy topic" and migrated["kind"] == "project"
    assert migrated["updated"] == migrated["created"]
    assert saved_after_migration["updated"] and saved_after_migration["content"] == "New content"
finally:
    db.PATH = old_path

assert c.get("/api/settings").cache_control.max_age == 3600
for text, bad in [("We need a website for our bakery.", False), ("I want an online store with payments.", False),
                  ("TypeError: cannot read properties of undefined", True), ("Error 404 page not found", True),
                  ("hello how are you", True)]:
    assert bool(c.post("/api/analyse", json={"text": text}).get_json()["warning"]) is bad, text
print("All good")
