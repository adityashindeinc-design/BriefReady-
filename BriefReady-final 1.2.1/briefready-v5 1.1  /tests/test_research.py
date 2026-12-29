"""Run: python -m tests.test_research  (Gemini is replaced by a stub here; no key needed)"""
import io
import json
import os
import tempfile
import threading
from contextlib import contextmanager
from unittest.mock import patch

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ.pop("GEMINI_API_KEY", None)

from google.genai import errors
from PIL import Image
import pypdfium2 as pdfium
from pypdf import PdfReader, PdfWriter
from pytesseract import TesseractNotFoundError
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from backend import guard
from backend.app import app
from backend.research.ai import AIError, RULES, build_prompt, generate
from backend.research.documents import read_documents

LINE = "Wheat yield fell 23 percent above 8 dS per metre salinity."


def pdf(pages):
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for text in pages:
        c.drawString(40, 760, text)
        c.showPage()
    c.save()
    return out.getvalue()


def layout_pdf():
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for number in range(1, 5):
        c.drawString(40, 760, "Journal of Research 2026")
        c.drawString(40, 738, f"Page {number} of 4")
        c.drawString(40, 650, f"Section {number}: crop response")
        c.drawString(50, 625, f"- Finding {number}: measured yield changed.")
        c.drawString(40, 580, "Treatment | Mean yield | Change")
        c.drawString(40, 560, f"Group {number} | 4.2 t/ha | 12 percent")
        c.drawString(40, 25, "Confidential research copy")
        c.showPage()
    c.save()
    return out.getvalue()


def scanned_pdf():
    out = io.BytesIO()
    c = canvas.Canvas(out)
    image = Image.new("RGB", (240, 100), "white")
    c.drawImage(ImageReader(image), 40, 600, width=240, height=100)
    c.showPage()
    c.save()
    return out.getvalue()


def post(topic="salinity", files=(), content_format=None, detail=None, focus=None):
    data = {"topic": topic, "files": [(io.BytesIO(d), n) for n, d in files]}
    if content_format is not None:
        data["format"] = content_format
    if detail is not None:
        data["detail"] = detail
    if focus is not None:
        data["focus"] = focus
    return c.post("/api/research", data=data, content_type="multipart/form-data")


c = app.test_client()
doc = pdf([f"Page {i} of the study. {LINE}" for i in range(1, 31)])
pages, _ = read_documents([("a.pdf", doc), ("b.pdf", doc)])
assert len(pages) == 60 and pages[29]["page"] == 30
many_pages, warnings = read_documents([("long.pdf", pdf([f"Page {i}. {LINE}" for i in range(151)]))])
assert len(many_pages) == 150 and any("Size limit reached" in warning for warning in warnings)
layout_pages, layout_warnings = read_documents([("layout.pdf", layout_pdf())])
assert len(layout_pages) == 4 and [page["page"] for page in layout_pages] == [1, 2, 3, 4]
assert all(value in layout_pages[0]["text"] for value in ("Section 1", "Treatment", "4.2 t/ha", "Finding 1"))
assert "Journal of Research" not in layout_pages[0]["text"]
assert "Confidential research copy" not in layout_pages[-1]["text"]
assert any("headers or footers were removed" in warning for warning in layout_warnings)

with patch("backend.research.documents.scan_text", return_value="OCR found the scanned study result.") as ocr:
    scanned_pages, scanned_warnings = read_documents([("scan.pdf", scanned_pdf())])
assert scanned_pages[0]["text"] == "OCR found the scanned study result." and ocr.call_count == 1
with patch("backend.research.documents.scan_text", side_effect=TesseractNotFoundError()):
    unreadable_pages, unreadable_warnings = read_documents([("scan.pdf", scanned_pdf())])
assert not unreadable_pages and any("Tesseract is not installed" in w for w in unreadable_warnings)
with patch("backend.research.documents.scan_text", side_effect=TesseractNotFoundError()):
    scan_response = post(topic="", files=[("scan.pdf", scanned_pdf())])
assert scan_response.status_code == 422 and "Tesseract is not installed" in scan_response.get_json()["error"]

empty = io.BytesIO()
PdfWriter().write(empty)
empty_pages, empty_warnings = read_documents([("empty.pdf", empty.getvalue())])
assert not empty_pages and any("No readable text" in w for w in empty_warnings)
assert post(topic="", files=[("empty.pdf", empty.getvalue())]).status_code == 422
large_text = "Large study details. " + "measurement " * 25_000
large_pages, large_warnings = read_documents([("large.pdf", pdf([large_text]))])
assert sum(len(page["text"]) for page in large_pages) <= 200_000
assert any("text was truncated" in warning for warning in large_warnings)

locked = PdfWriter(clone_from=io.BytesIO(doc))
locked.encrypt("secret")
buf = io.BytesIO()
locked.write(buf)
for bad in (b"", b"hello", b"%PDF-1.4 broken", buf.getvalue()):
    assert post(files=[("x.pdf", bad)]).status_code == 422
assert post(topic="").status_code == 400
assert post().status_code == 503  # no key -> clear error, never fake content
assert post(content_format="unknown").status_code == 400
assert post(detail="unknown").status_code == 400
assert post(focus=["key_findings", "key_findings"]).status_code == 400
assert post(focus=["unknown"]).status_code == 400

src = lambda page, quote: {"file": "a.pdf", "page": page, "quote": quote}
fake = {"title": "Salt <b>& wheat</b>", "summary": "Yield drops.", "concepts": [], "gaps": ["One study."],
        "sections": [{"heading": "Findings", "points": [
            {"text": "Yield falls.", "sources": [src(2, LINE)]},
            {"text": "Made up.", "sources": [src(2, "Yield doubled in salty soil.")]},
            {"text": "Wrong page.", "sources": [src(99, LINE)]}]}]}
guard.reset()
with patch("backend.research.routes.generate", return_value=json.loads(json.dumps(fake))):
    got = post(files=[("a.pdf", doc)]).get_json()
assert [p["verified"] for p in got["report"]["sections"][0]["points"]] == [True, False, False]

with patch("backend.research.routes.generate", return_value=fake) as generate_report:
    topic_only = post(topic="  wheat salinity  ")
    assert topic_only.status_code == 200
    assert generate_report.call_args.args == (
        "wheat salinity", [], "research_report", "balanced", ["general_overview"])
    pdf_only = post(topic="", files=[("study.pdf", doc)])
    assert pdf_only.status_code == 200
    pdf_pages = generate_report.call_args.args[1]
    assert pdf_pages[0]["file"] == "study.pdf" and LINE in pdf_pages[0]["text"]
    combined = post(topic="wheat yield", files=[("a.pdf", doc), ("b.pdf", doc)])
    assert combined.status_code == 200 and generate_report.call_args.args[0] == "wheat yield"
    assert {p["file"] for p in generate_report.call_args.args[1]} == {"a.pdf", "b.pdf"}
    customized = post(topic="wheat yield", files=[("a.pdf", doc)], content_format="presentation",
                      detail="short", focus=["key_findings", "facts_statistics"])
    assert customized.status_code == 200
    assert generate_report.call_args.args[2:] == (
        "presentation", "short", ["key_findings", "facts_statistics"])

short_prompt = build_prompt("salinity", [], "research_report", "short", ["key_findings"])
comprehensive_prompt = build_prompt("salinity", [], "research_report", "comprehensive", ["key_findings"])
presentation_prompt = build_prompt("salinity", [], "presentation", "balanced", ["key_findings"])
assert "do not force a generic report" in RULES
assert "Every document-based point needs a source" in RULES
assert short_prompt != comprehensive_prompt and "only essential information" in short_prompt
assert "in-depth explanation" in comprehensive_prompt
assert "slide-by-slide content" in presentation_prompt and "Slide 1: Introduction" in presentation_prompt
for brief_format, instruction in (
    ("research_report", "methodology only when the sources describe it"),
    ("executive_summary", "decision-relevant overview"),
    ("project_brief", "objective, context, scope"),
    ("technical_report", "technical context, methods or system design"),
    ("study_notes", "definitions, explanations, relationships"),
):
    assert instruction in build_prompt("salinity", [], content_format=brief_format)
for level, instruction in (
    ("short", "only essential information"),
    ("balanced", "detailed but concise explanation"),
    ("comprehensive", "in-depth explanation"),
):
    assert instruction in build_prompt("salinity", [], detail=level)
for area, label in (
    ("technical_analysis", "Technical Analysis"),
    ("facts_statistics", "Important Facts and Statistics"),
    ("problem_solutions", "Problem and Solutions"),
    ("research_insights", "Research Insights"),
    ("general_overview", "General Overview"),
):
    assert label in build_prompt("salinity", [], focus=[area])
for invalid_focus in ([], [{"unhashable": "value"}]):
    try:
        build_prompt("salinity", [], focus=invalid_focus)
        raise SystemExit("invalid focus selection was accepted")
    except ValueError:
        pass

res = c.post("/api/research/pdf", json={"report": got["report"]})
text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(res.data)).pages)
assert res.status_code == 200 and "page 2" in text and "<b>" in text and "not verified" in text
assert c.post("/api/research/pdf", json={}).status_code == 400

# Saved/project and research exports embed the shaped Noto font for Hindi text.
from backend.research.export import make_brief_pdf, make_pdf

hindi = "यह हिंदी और English का mixed परीक्षण है। कुल बजट ₹40,000 है।"
brief_pdf = make_brief_pdf("Hindi brief", [["Overview", hindi]], [])
brief_reader = PdfReader(brief_pdf)
brief_text = "\n".join(page.extract_text() or "" for page in brief_reader.pages)
assert "English" in brief_text and "₹40,000" in brief_text
brief_fonts = brief_reader.pages[0]["/Resources"]["/Font"].get_object().values()
assert any(font.get_object().get("/BaseFont").endswith("NotoSansDevanagari-Regular")
           and font.get_object()["/FontDescriptor"].get_object().get("/FontFile2")
           for font in brief_fonts)
rendered = pdfium.PdfDocument(brief_pdf.getvalue())[0].render(scale=1)
assert rendered.width > 0 and rendered.height > 0

long_hindi = (hindi + " शोध का यह विवरण स्रोत से लिया गया है। ") * 180 + "FINAL_PAGE_HINDI_MARKER"
long_pdf = make_brief_pdf("Long Hindi brief", [["Findings", long_hindi]], [])
long_reader = PdfReader(long_pdf)
long_text = "\n".join(page.extract_text() or "" for page in long_reader.pages)
assert len(long_reader.pages) > 1 and "FINAL_PAGE_HINDI_MARKER" in long_text
research_pdf = make_pdf(
    {"title": "Hindi research", "summary": hindi, "sections": [], "concepts": [], "gaps": []})
research_text = "\n".join(page.extract_text() or "" for page in PdfReader(research_pdf).pages)
assert "English" in research_text and "₹40,000" in research_text

os.environ["GEMINI_API_KEY"] = "test"
with patch("backend.research.ai.genai.Client") as client:
    client.return_value.models.generate_content.return_value.text = json.dumps({
        "title": "Slides", "summary": "Overview.", "sections": [], "concepts": [], "gaps": []})
    generated = generate("wheat", [], "presentation", "short", ["key_findings", "facts_statistics"])
    request_prompt = client.return_value.models.generate_content.call_args.kwargs["contents"]
    assert generated["title"] == "Slides"
    assert "Presentation Content" in request_prompt and "only essential information" in request_prompt
    assert "Key Findings" in request_prompt and "Important Facts and Statistics" in request_prompt

with patch("backend.research.ai.genai.Client") as client:
    client.return_value.models.generate_content.side_effect = errors.APIError(429, {})
    try:
        generate("x", [])
        raise SystemExit("quota error was swallowed")
    except AIError as e:
        assert e.status == 429

guard.reset()
with patch("backend.research.routes.generate", side_effect=AIError("down")):
    codes = [post().status_code for _ in range(11)]
assert codes == [502] * 10 + [429]

later_doc = pdf([
    f"Page {i}: study evidence." + (" FINAL_PAGE_UNIQUE_RESULT" if i == 150 else "")
    for i in range(1, 151)
])
later_pages, later_warnings = read_documents([("later.pdf", later_doc)])
assert later_pages[-1]["page"] == 150 and "FINAL_PAGE_UNIQUE_RESULT" in later_pages[-1]["text"]
with patch("backend.research.ai.genai.Client") as client:
    client.return_value.models.generate_content.side_effect = errors.APIError(429, {})
    try:
        generate("later page results", later_pages)
        raise SystemExit("quota error was swallowed")
    except AIError as error:
        assert error.status == 429
prompt = client.return_value.models.generate_content.call_args_list[0].kwargs["contents"]
assert "FINAL_PAGE_UNIQUE_RESULT" in prompt
instructions = client.return_value.models.generate_content.call_args_list[0].kwargs["config"].system_instruction
assert "main topic, important findings, facts" in instructions
assert "Label every inference as an interpretation" in instructions
assert "Never invent facts" in instructions and "Read every supplied page in order" in instructions

# A slow Gemini request must not keep the independent file-reading slot occupied.
guard.reset()
research_started, finish_research = threading.Event(), threading.Event()
research_client, upload_client = app.test_client(), app.test_client()
research_status = []
original_heavy = guard.heavy


@contextmanager
def quick_upload_slot(kind, wait=20):
    with original_heavy(kind, wait=0.25 if kind == "upload" else wait):
        yield


def slow_generate(*args):
    research_started.set()
    if not finish_research.wait(30):
        raise AssertionError("slow research was not released")
    return fake


def run_slow_research():
    response = research_client.post(
        "/api/research",
        data={"topic": "slow research", "files": [(io.BytesIO(doc), "slow.pdf")]},
        content_type="multipart/form-data",
    )
    research_status.append(response.status_code)


with patch.object(guard, "heavy", side_effect=quick_upload_slot), \
        patch("backend.research.routes.generate", side_effect=slow_generate):
    worker = threading.Thread(target=run_slow_research)
    worker.start()
    assert research_started.wait(5), "research did not reach Gemini"
    upload_response = upload_client.post(
        "/api/read", data={"file": (io.BytesIO(b"small independent text"), "notes.txt")})
    assert upload_response.status_code == 200, upload_response.get_json()
    finish_research.set()
    worker.join(5)
    assert not worker.is_alive() and research_status == [200], research_status

print("Research tests good")
