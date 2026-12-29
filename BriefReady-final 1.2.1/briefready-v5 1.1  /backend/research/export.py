"""Report -> PDF with ReportLab."""
import io
import os
import re
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table
from werkzeug.utils import secure_filename

FONT_DIR = Path(__file__).resolve().parents[1] / "fonts"
DEVANAGARI = re.compile(r"[\u0900-\u097f]")


def styles():
    sheet = getSampleStyleSheet()
    devanagari_font = FONT_DIR / "NotoSansDevanagari.ttf"
    unicode_font = False
    has_devanagari = False
    if devanagari_font.is_file():
        pdfmetrics.registerFont(TTFont("Body", str(devanagari_font), shapable=True))
        pdfmetrics.registerFont(TTFont("Head", str(devanagari_font), shapable=True))
        pdfmetrics.registerFontFamily("Body", normal="Body", bold="Head", italic="Body", boldItalic="Head")
        for name in ("Title", "Heading2", "BodyText", "Bullet"):
            sheet[name].fontName = "Head" if name in ("Title", "Heading2") else "Body"
            sheet[name].shaping = True
        unicode_font = True
        has_devanagari = pdfmetrics.getFont("Body").shapable
    elif os.path.exists("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        pdfmetrics.registerFont(TTFont("Body", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
        pdfmetrics.registerFont(TTFont("Head", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))
        for name in ("Title", "Heading2", "BodyText", "Bullet"):
            sheet[name].fontName = "Head" if name in ("Title", "Heading2") else "Body"
        unicode_font = True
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
    return sheet, unicode_font, has_devanagari


def _pdf_text(value, unicode_font, has_devanagari):
    text = str(value)
    if DEVANAGARI.search(text) and not has_devanagari:
        raise ValueError("Hindi PDF export requires an embedded Noto Sans Devanagari font with shaping support.")
    return text if unicode_font else text.replace("₹", "Rs ")


def _split_long_paragraph(text, limit=1200):
    if len(text) <= limit:
        return [text]
    chunks, current = [], []
    length = 0
    for word in text.split():
        extra = len(word) + bool(current)
        if current and length + extra > limit:
            chunks.append(" ".join(current))
            current, length = [], 0
            extra = len(word)
        current.append(word)
        length += extra
    if current:
        chunks.append(" ".join(current))
    return chunks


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
    s, unicode_font, has_devanagari = styles()
    s["Title"].alignment, s["Title"].fontSize, s["Title"].leading = 0, 20, 25
    out = io.BytesIO()

    def p(text, style="BodyText", **kw):
        text = _pdf_text(text, unicode_font, has_devanagari)
        return Paragraph(escape(text).replace("\n", "<br/>"), s[style], **kw)

    story = []
    _metadata(story, title, topic, created, p)
    story.insert(3, p("Draft. Confirm the details with the client.", "BriefMeta"))
    for heading, text in parts:
        if heading:
            story.append(p(heading, "Heading2"))
        for line in str(text).split("\n"):
            story.extend(p(chunk) for chunk in _split_long_paragraph(line) if chunk.strip())
            if not line.strip():
                story.append(Spacer(1, 6))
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
    return _build_pdf(story, title, topic, created, out, s)


def make_pdf(report, topic="", created=None, title=None, notes=None):
    s, unicode_font, has_devanagari = styles()
    out = io.BytesIO()

    def p(text, style="BodyText", **kw):
        return Paragraph(escape(_pdf_text(text, unicode_font, has_devanagari)), s[style], **kw)

    title = title or report["title"]
    story = []
    _metadata(story, title, topic, created, p)
    story.insert(3, p("AI-generated. Check important facts against the original documents.", "BriefMeta"))
    story.extend(p(chunk) for chunk in _split_long_paragraph(report["summary"]))
    if notes:
        story.append(p("Document notes", "Heading2"))
        story.extend(p(chunk, bulletText="•" if index == 0 else None)
                     for note in notes for index, chunk in enumerate(_split_long_paragraph(note)))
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
            story.extend(p(chunk, bulletText="•" if index == 0 else None)
                         for index, chunk in enumerate(_split_long_paragraph(f"{point['text']} {note}")))
    if report["concepts"]:
        story.append(p("Key concepts", "Heading2"))
        story += [p(chunk) for c in report["concepts"]
                  for chunk in _split_long_paragraph(f"{c['term']}: {c['meaning']}")]
    if report["gaps"]:
        story.append(p("Gaps and cautions", "Heading2"))
        story += [p(chunk, bulletText="•" if index == 0 else None)
                  for gap in report["gaps"] for index, chunk in enumerate(_split_long_paragraph(gap))]
    if refs:
        story.append(p("Sources", "Heading2"))
        story += [p(chunk) for n, (f, page, q) in enumerate(refs, 1)
                  for chunk in _split_long_paragraph(f"[{n}] {f}, page {page}: “{q}”")]
    return _build_pdf(story, title, topic, created, out, s)
