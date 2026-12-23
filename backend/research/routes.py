import logging
import os
import time
from collections import defaultdict, deque

from flask import Blueprint, request, send_file

from .ai import AIError, Report, generate, verify
from .documents import read_documents
from .export import make_pdf

bp = Blueprint("research", __name__, url_prefix="/api/research")
hits = defaultdict(deque)  # in memory: correct for ONE gunicorn worker


def limited(who, most, seconds):
    q, now = hits[who], time.time()
    while q and q[0] <= now - seconds:
        q.popleft()
    if len(q) >= most:
        return True
    q.append(now)
    return False


@bp.post("")
def create():
    topic = request.form.get("topic", "").strip()[:500]
    files = [(os.path.basename(f.filename)[:100], f.stream.read()) for f in request.files.getlist("files") if f.filename]
    if not topic and not files:
        return {"error": "Enter a topic or choose a PDF."}, 400
    if len({name for name, _ in files}) != len(files):
        return {"error": "Two files have the same name. Rename one."}, 400
    if limited(request.remote_addr, 10, 600) or limited("all", int(os.environ.get("DAILY_LIMIT", 200)), 86400):
        return {"error": "Too many requests. Try again later."}, 429
    try:
        pages, warnings = read_documents(files)
        if files and not pages:
            return {"error": "No readable text found. " + " ".join(warnings)}, 422
        report = verify(generate(topic, pages), pages)
    except ValueError as e:
        return {"error": str(e)}, 422
    except AIError as e:
        return {"error": str(e)}, e.status
    return {"report": report, "warnings": warnings, "grounded": bool(pages)}


@bp.post("/pdf")
def pdf():
    try:
        data = request.get_json()["report"]
        Report.model_validate(data)  # shape check; extra keys are ignored
        for section in data["sections"]:
            for point in section["points"]:
                point["sources"] = [dict(file=str(s["file"]), page=int(s["page"]), quote=str(s["quote"]))
                                    for s in point["sources"]]
        out = make_pdf(data)
    except Exception:
        logging.exception("PDF failed")
        return {"error": "Could not make the PDF."}, 400
    return send_file(out, mimetype="application/pdf", as_attachment=True, download_name="briefready-report.pdf")
