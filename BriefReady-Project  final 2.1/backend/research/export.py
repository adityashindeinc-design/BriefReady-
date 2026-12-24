"""Report -> PDF with ReportLab."""
import io
import os
from xml.sax.saxutils import escape

from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate

FONT_DIR = "/usr/share/fonts/truetype/dejavu/"


def styles():
    sheet = getSampleStyleSheet()
    if os.path.exists(FONT_DIR + "DejaVuSans.ttf"):  # covers ₹, Greek, maths signs
        pdfmetrics.registerFont(TTFont("Body", FONT_DIR + "DejaVuSans.ttf"))
        pdfmetrics.registerFont(TTFont("Head", FONT_DIR + "DejaVuSans-Bold.ttf"))
        for name in ("Title", "Heading2", "BodyText", "Bullet"):
            sheet[name].fontName = "Head" if name in ("Title", "Heading2") else "Body"
    return sheet


def make_pdf(report):
    s = styles()
    out = io.BytesIO()

    def p(text, style="BodyText", **kw):
        return Paragraph(escape(str(text)), s[style], **kw)

    story = [p(report["title"], "Title"), p(report["summary"])]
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

    def number(canvas, doc):
        canvas.drawRightString(doc.pagesize[0] - 72, 36, str(doc.page))

    SimpleDocTemplate(out, title=report["title"]).build(story, onFirstPage=number, onLaterPages=number)
    out.seek(0)
    return out
