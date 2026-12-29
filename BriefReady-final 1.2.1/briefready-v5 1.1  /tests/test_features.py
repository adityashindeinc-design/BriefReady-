"""Run: python -m tests.test_features  (no AI key or network needed)"""
import io
import json
import os
import tempfile
from unittest.mock import patch

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ.pop("GEMINI_API_KEY", None)

from pypdf import PdfReader

from backend.app import app
from backend.digest import digest

c = app.test_client()
H = {"X-Owner": "a" * 32}

# 1. long documents: headers and page numbers go, key facts stay, under the limit
pages = ["Acme Journal\n" + f"Filler sentence about general matters, part {n}, nothing special here.\n" * 60
         + f"The results show yield increased by {n + 10}% in trial.\n{n}" for n in range(1, 7)]
text, points, trimmed = digest(pages)
assert trimmed and len(text) <= 5000 and "Acme Journal" not in text
assert "increased by 11%" in text and points and points[0]["page"] == 1
assert digest(["We need a website."])[0] == "We need a website."

# 2. custom brief (rules when there is no key; AI when there is one)
body = {"fields": [["Budget", "• Budget: Rs 20,000"], ["Required features", "• Contact form"]],
        "format": "slides", "detail": "short", "focus": "schedule", "request": "x"}
with patch("backend.brief.generate_content", return_value=None):
    got = c.post("/api/brief", json=body).get_json()
assert got["engine"] == "rules" and "Slide 1: Budget" in got["content"] and "Contact form" not in got["content"]
with patch("backend.brief.generate_content", return_value="AI text"):
    assert c.post("/api/brief", json=body).get_json()["engine"] == "gemini"
assert c.post("/api/brief", json={**body, "format": []}).status_code == 400

# 3. rename and PDF export
new = c.post("/api/briefs", json={"topic": "Old", "content": "Body"}, headers=H).get_json()["id"]
assert c.patch(f"/api/briefs/{new}", json={"title": "New name"}, headers=H).status_code == 204
assert c.get("/api/briefs?q=New name", headers=H).get_json()[0]["id"] == new
assert c.patch(f"/api/briefs/{new}", json={"title": " "}, headers=H).status_code == 400
assert c.patch(f"/api/briefs/{new}", json={"title": "x"}, headers={"X-Owner": "b" * 32}).status_code == 404
res = c.post("/api/export/pdf", json={"title": "T", "sections": [["Budget", "₹500 <b>"]],
                                      "checks": [["Home page", True, False]], "topic": "Test topic",
                                      "mail": "Please confirm the launch date."})
out = "".join(p.extract_text() for p in PdfReader(io.BytesIO(res.data)).pages)
assert res.status_code == 200 and "<b>" in out and "Home page" in out
assert "Topic: Test topic" in out and "Please confirm the launch date" in out
assert c.post("/api/export/pdf", json={}).status_code == 400
assert "T.pdf" in res.headers["Content-Disposition"]

# Saved exports use the owner's stored content and retain the saved title, topic, and date.
project_id = c.post("/api/briefs", json={
    "request": "Bakery website", "fields": [["Objective", "Sell online orders"]],
    "mail": "Please confirm the delivery areas.", "checks": [["Online store", False, True]],
}, headers=H).get_json()["id"]
project_pdf = c.post(f"/api/briefs/{project_id}/export", json={}, headers=H)
project_text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(project_pdf.data)).pages)
assert project_pdf.status_code == 200 and "Topic: Bakery website" in project_text
assert "Sell online orders" in project_text and "Please confirm the delivery areas" in project_text
assert "Online store" in project_text

generated_id = c.post("/api/briefs", json={
    "topic": "Solar storage", "content": "Complete generated findings with the final conclusion.",
}, headers=H).get_json()["id"]
assert c.patch(f"/api/briefs/{generated_id}", json={"title": "Solar Storage Brief"}, headers=H).status_code == 204
saved = c.get(f"/api/briefs/{generated_id}", headers=H).get_json()
assert saved["title"] == "Solar Storage Brief" and saved["topic"] == "Solar storage" and saved["created"]
saved_pdf = c.post(f"/api/briefs/{generated_id}/export", json={}, headers=H)
saved_text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(saved_pdf.data)).pages)
assert saved_pdf.status_code == 200 and "Solar Storage Brief" in saved_text
assert "Topic: Solar storage" in saved_text and "Complete generated findings" in saved_text
assert "Generated " in saved_text and "Solar_Storage_Brief.pdf" in saved_pdf.headers["Content-Disposition"]
assert c.post(f"/api/briefs/{generated_id}/export", json={}, headers={"X-Owner": "b" * 32}).status_code == 404

research_report = {
    "title": "Wheat research", "summary": "Study outcome summary.",
    "sections": [{"heading": "Key findings", "points": [{
        "text": "Yield decreased under saline conditions.",
        "sources": [{"file": "study.pdf", "page": 3, "quote": "Measured yield decreased under saline conditions."}],
    }]}],
    "concepts": [{"term": "Salinity", "meaning": "Salt concentration in soil."}],
    "gaps": ["Long-term effects were not reported."],
}
research_id = c.post("/api/briefs", json={
    "topic": "Wheat and soil salinity",
    "content": json.dumps({"report": research_report, "warnings": ["Source text was truncated."]}),
    "kind": "research_report",
}, headers=H).get_json()["id"]
assert c.patch(f"/api/briefs/{research_id}", json={"title": "Research Results"}, headers=H).status_code == 204
research_pdf = c.post(f"/api/briefs/{research_id}/export", json={}, headers=H)
research_text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(research_pdf.data)).pages)
assert research_pdf.status_code == 200 and "Research Results" in research_text
assert "Topic: Wheat and soil salinity" in research_text and "Measured yield decreased" in research_text
assert "Source text was truncated" in research_text

long_id = c.post("/api/briefs", json={
    "topic": "Long brief", "content": ("Long multi-page research content. " * 1600) + "FINAL_PAGE_MARKER",
}, headers=H).get_json()["id"]
long_pdf = c.post(f"/api/briefs/{long_id}/export", json={}, headers=H)
long_reader = PdfReader(io.BytesIO(long_pdf.data))
long_text = "\n".join(page.extract_text() or "" for page in long_reader.pages)
assert long_pdf.status_code == 200 and len(long_reader.pages) > 1 and "FINAL_PAGE_MARKER" in long_text
with patch("backend.app.make_brief_pdf", side_effect=RuntimeError("PDF generation failed")):
    failed_pdf = c.post(f"/api/briefs/{generated_id}/export", json={}, headers=H)
assert failed_pdf.status_code == 500 and "Could not make the PDF" in failed_pdf.get_json()["error"]

# site pages and bad input
for url in ("/", "/privacy", "/terms", "/robots.txt", "/sitemap.xml", "/favicon.ico"):
    assert c.get(url).status_code == 200, url
assert b"{{" not in c.get("/").data
assert c.get("/nope").status_code == 404 and c.get("/api/nope").is_json
assert c.post("/api/briefs", json={"topic": "\ud800", "content": "x"}, headers=H).status_code == 400
assert c.post("/api/briefs", json={"request": "a", "fields": [], "checks": [1]}, headers=H).status_code == 400
assert "script-src 'self'" in c.get("/").headers["Content-Security-Policy"]
print("Feature tests good")

from backend.analyser import analyse
from backend import db as _db
status = lambda t: [i["status"] for i in analyse(t)["items"] if i["topic"] == "timeline"]
assert status("We need a website by 31/02/2027.") == ["unclear"]
assert status("We need a website by 28/02/2027.") == ["confirmed"]
assert status("Launch the website by March.") == ["unclear"]
_db.configure(__import__("tempfile").mktemp())
with _db.connect() as con:
    assert _db.save_brief(con, "o", "x", [], "", []) == _db.save_brief(con, "o", "x", [], "", [])
print("Fix tests good")

from backend.analyser import analyse
got = {i["label"] for i in analyse("need logo for my gym, 5k, next friday")["items"] if i["status"] != "missing"}
assert {"Budget: 5k", "Timeline: next friday (relative; confirm calendar date)"} <= got, got
assert not any(i["topic"] == "budget" and i["status"] != "missing" for i in analyse("We need a website for 5k users.")["items"])
for text, label in (
    ("50k-80k", "Budget: 50k-80k"),
    ("We have 40000 rupees", "Budget: ₹40,000"),
    ("₹40,000", "Budget: ₹40,000"),
    ("Rs. 40,000", "Budget: Rs. 40,000"),
    ("INR 40,000", "Budget: INR 40,000"),
    ("1 lakh", "Budget: 1 lakh"),
    ("1.5 lakh", "Budget: 1.5 lakh"),
    ("₹50,000 to ₹80,000", "Budget: ₹50,000 to ₹80,000"),
):
    extracted = [i["label"] for i in analyse(text)["items"] if i["topic"] == "budget"]
    assert extracted == [label], (text, extracted)
fields = dict(analyse("We have 40000 rupees")["fields"])
assert "₹40,000" in fields["Budget"] and "We have 40000 rupees" in fields["Budget"]
print("Budget and date tests good")

store = [i["label"] for i in analyse("Build an online store for our clothing brand. Budget is Rs 80,000. Launch by 15 March 2027.")["items"]]
assert {"Budget: Rs 80,000", "Timeline: 15 March 2027"} <= set(store) and "Design needs detail" not in store, store
print("Example tests good")
