"""Run: python -m tests.test_research  (Gemini is replaced by a stub here; no key needed)"""
import io
import json
import os
import tempfile
from unittest.mock import patch

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ.pop("GEMINI_API_KEY", None)

from google.genai import errors
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from backend.app import app
from backend.research import routes
from backend.research.ai import AIError, generate
from backend.research.documents import read_documents

LINE = "Wheat yield fell 23 percent above 8 dS per metre salinity."


def pdf(pages):
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for text in pages:
        c.drawString(40, 800, text)
        c.showPage()
    c.save()
    return out.getvalue()


def post(topic="salinity", files=()):
    data = {"topic": topic, "files": [(io.BytesIO(d), n) for n, d in files]}
    return c.post("/api/research", data=data, content_type="multipart/form-data")


c = app.test_client()
doc = pdf([f"Page {i} of the study. {LINE}" for i in range(1, 31)])
pages, _ = read_documents([("a.pdf", doc), ("b.pdf", doc)])
assert len(pages) == 60 and pages[29]["page"] == 30

locked = PdfWriter(clone_from=io.BytesIO(doc))
locked.encrypt("secret")
buf = io.BytesIO()
locked.write(buf)
for bad in (b"hello", b"%PDF-1.4 broken", buf.getvalue()):
    assert post(files=[("x.pdf", bad)]).status_code == 422
assert post(topic="").status_code == 400
assert post().status_code == 503  # no key -> clear error, never fake content

src = lambda page, quote: {"file": "a.pdf", "page": page, "quote": quote}
fake = {"title": "Salt <b>& wheat</b>", "summary": "Yield drops.", "concepts": [], "gaps": ["One study."],
        "sections": [{"heading": "Findings", "points": [
            {"text": "Yield falls.", "sources": [src(2, LINE)]},
            {"text": "Made up.", "sources": [src(2, "Yield doubled in salty soil.")]},
            {"text": "Wrong page.", "sources": [src(99, LINE)]}]}]}
with patch("backend.research.routes.generate", return_value=json.loads(json.dumps(fake))):
    got = post(files=[("a.pdf", doc)]).get_json()
assert [p["verified"] for p in got["report"]["sections"][0]["points"]] == [True, False, False]

res = c.post("/api/research/pdf", json={"report": got["report"]})
text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(res.data)).pages)
assert res.status_code == 200 and "page 2" in text and "<b>" in text and "not verified" in text
assert c.post("/api/research/pdf", json={}).status_code == 400

os.environ["GEMINI_API_KEY"] = "test"
with patch("backend.research.ai.genai.Client") as client:
    client.return_value.models.generate_content.side_effect = errors.APIError(429, {})
    try:
        generate("x", [])
        raise SystemExit("quota error was swallowed")
    except AIError as e:
        assert e.status == 429

routes.hits.clear()
with patch("backend.research.routes.generate", side_effect=AIError("down")):
    codes = [post().status_code for _ in range(11)]
assert codes == [502] * 10 + [429]
print("Research tests good")
