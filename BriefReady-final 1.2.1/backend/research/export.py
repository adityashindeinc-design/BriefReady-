"""Report -> PDF with ReportLab."""
import io
import os
from datetime import date, datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table
from werkzeug.utils import secure_filename

FONT_DIR = "/usr/share/fonts/truetype/dejavu/"


def styles():
    sheet = getSampleStyleSheet()
    if os.path.exists(FONT_DIR + "DejaVuSans.ttf"):  # covers ₹, Greek, maths signs
        pdfmetrics.registerFont(TTFont("Body", FONT_DIR + "DejaVuSans.ttf"))
        pdfmetrics.registerFont(TTFont("Head", FONT_DIR + "DejaVuSans-Bold.ttf"))
        for name in ("Title", "Heading2", "BodyText", "Bullet"):
            sheet[name].fontName = "Head" if name in ("Title", "Heading2") else "Body"
    navy = colors.HexColor("#14324a")
    sheet["Title"].textColor = navy
    sheet["Title"].spaceAfter = 8
    sheet["Heading2"].textColor = navy
    sheet["Heading2"].keepWithNext = True
    sheet["Heading2"].spaceBefore = 12
    sheet["Heading2"].spaceAfter = 5
    sheet["BodyText"].leading = 14
    sheet["BodyText"].spaceAfter = 5
    sheet.add(ParagraphStyle(
        name="BriefMeta", parent=sheet["BodyText"], fontSize=9,
        leading=12, textColor=colors.HexColor("#59636e"), spaceAfter=3,
    ))
    return sheet


def pdf_filename(title):
    """Return a safe, human-readable PDF filename."""
    return (secure_filename(str(title or ""))[:80] or "briefready-brief") + ".pdf"


def valid_notes(value):
    return (isinstance(value, list) and len(value) <= 50
            and all(isinstance(note, str) and len(note) <= 2000 for note in value)
            and sum(len(note) for note in value) <= 20_000)


def _date_label(value=None):
    if not value:
        value = date.today()
    try:
        if isinstance(value, datetime):
            stamp = value.date()
        elif isinstance(value, date):
            stamp = value
        else:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
        return f"{stamp.strftime('%B')} {stamp.day}, {stamp.year}"
    except (TypeError, ValueError):
        return str(value)


def _build_pdf(story, title, topic, created, out, sheet):
    generated = _date_label(created)
    page_width, page_height = letter
    left = right = 56

    def frame(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#d8d2c5"))
        canvas.setFillColor(colors.HexColor("#14324a"))
        canvas.setFont(sheet["BodyText"].fontName, 8)
        header_y = page_height - 34
        canvas.drawString(doc.leftMargin, header_y, "BRIEFREADY  |  BRIEF")
        canvas.setStrokeColor(colors.HexColor("#d8d2c5"))
        canvas.line(doc.leftMargin, header_y - 7, page_width - doc.rightMargin, header_y - 7)
        canvas.line(doc.leftMargin, 44, page_width - doc.rightMargin, 44)
        canvas.setFillColor(colors.HexColor("#59636e"))
        canvas.drawString(doc.leftMargin, 30, f"Generated {generated}")
        canvas.drawRightString(page_width - doc.rightMargin, 30, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        out, pagesize=letter, title=title, author="BriefReady", subject=topic or "Brief",
        leftMargin=left, rightMargin=right, topMargin=64, bottomMargin=58,
    )
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    out.seek(0)
    return out


def _metadata(story, title, topic, created, paragraph):
    story.extend([
        paragraph(title, "Title"),
        paragraph("Topic: " + (topic or title), "BriefMeta"),
        paragraph("Generated: " + _date_label(created), "BriefMeta"),
        HRFlowable(width="100%", color=colors.HexColor("#14324a"),
                   spaceBefore=5, spaceAfter=10),
    ])


def make_brief_pdf(title, parts, checks, topic="", created=None, mail=""):
    """Project brief or saved text -> a multi-page PDF."""
    s = styles()
    s["Title"].alignment, s["Title"].fontSize, s["Title"].leading = 0, 20, 25
    out = io.BytesIO()
    unicode_font = s["BodyText"].fontName == "Body"

    def p(text, style="BodyText", **kw):
        text = str(text) if unicode_font else str(text).replace("₹", "Rs ")  # Helvetica has no ₹
        return Paragraph(escape(text).replace("\n", "<br/>"), s[style], **kw)

    story = []
    _metadata(story, title, topic, created, p)
    for heading, text in parts:
        if heading:
            story.append(p(heading, "Heading2"))
        story += [p(line) if line.strip() else Spacer(1, 6) for line in str(text).split("\n")]
    if checks:
        story.append(p("Deliverables checklist", "Heading2"))
        rows = [[p("Done"), p("Item"), p("Status")]] + [
            [p("Yes" if done else "No"), p(label), p("Confirmed" if ok else "To be confirmed")]
            for label, done, ok in checks]
        story.append(Table(rows, colWidths=[45, 300, 105], repeatRows=1, style=[
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#c9c2ae")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f2ebdd")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    if mail.strip():
        story.append(p("Message to client", "Heading2"))
        story.extend(p(line) if line.strip() else Spacer(1, 6) for line in mail.split("\n"))
    story += [Spacer(1, 12), p("Draft. Confirm the details with the client.")]
    return _build_pdf(story, title, topic, created, out, s)


def make_pdf(report, topic="", created=None, title=None, notes=None):
    s = styles()
    out = io.BytesIO()

    def p(text, style="BodyText", **kw):
        return Paragraph(escape(str(text)), s[style], **kw)

    title = title or report["title"]
    story = []
    _metadata(story, title, topic, created, p)
    story.append(p(report["summary"]))
    if notes:
        story.append(p("Document notes", "Heading2"))
        story.extend(p(note, bulletText="•") for note in notes)
    refs = []
    for section in report["sections"]:
        story.append(p(section["heading"], "Heading2"))
        for point in section["points"]:
            marks = []
            for src in point["sources"]:
                ref = (src["file"], src["page"], src["quote"])
                if ref not in refs:
                    refs.append(ref)
                marks.append(f"[{refs.index(ref) + 1}]")
            note = " ".join(marks) or "(not verified against a source)"
            story.append(p(f"{point['text']} {note}", bulletText="•"))
    if report["concepts"]:
        story.append(p("Key concepts", "Heading2"))
        story += [p(f"{c['term']}: {c['meaning']}") for c in report["concepts"]]
    if report["gaps"]:
        story.append(p("Gaps and cautions", "Heading2"))
        story += [p(g, bulletText="•") for g in report["gaps"]]
    if refs:
        story.append(p("Sources", "Heading2"))
        story += [p(f"[{n}] {f}, page {page}: “{q}”") for n, (f, page, q) in enumerate(refs, 1)]
    story.append(p("AI-generated. Check important facts against the original documents."))
    return _build_pdf(story, title, topic, created, out, s)
