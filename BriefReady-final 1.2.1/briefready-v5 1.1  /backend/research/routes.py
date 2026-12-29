import logging
import os

from flask import Blueprint, request, send_file

from .. import guard
from .ai import (
    DEFAULT_DETAIL,
    DEFAULT_FOCUS,
    DEFAULT_FORMAT,
    DETAIL_LEVELS,
    FOCUS_AREAS,
    FORMATS,
    AIError,
    Report,
    generate,
    verify,
)
from .documents import read_documents
from .export import make_pdf, pdf_filename, valid_notes

bp = Blueprint("research", __name__, url_prefix="/api/research")


@bp.post("")
def create():
    if os.environ.get("PUBLIC_AI_ENDPOINTS", "on").lower() == "off":
        return {"error": "Not found."}, 404
    topic = request.form.get("topic", "").strip()[:500]
    content_format = request.form.get("format", DEFAULT_FORMAT)
    detail = request.form.get("detail", DEFAULT_DETAIL)
    focus = request.form.getlist("focus") or list(DEFAULT_FOCUS)
    files = [(os.path.basename(f.filename)[:100], f.stream.read()) for f in request.files.getlist("files") if f.filename]
    if not topic and not files:
        return {"error": "Enter a topic or choose a PDF."}, 400
    if content_format not in FORMATS:
        return {"error": "Choose a supported content format."}, 400
    if detail not in DETAIL_LEVELS:
        return {"error": "Choose a supported level of detail."}, 400
    if (len(focus) > len(FOCUS_AREAS) or len(set(focus)) != len(focus)
            or any(area not in FOCUS_AREAS for area in focus)):
        return {"error": "Choose one or more supported focus areas."}, 400
    if len({name for name, _ in files}) != len(files):
        return {"error": "Two files have the same name. Rename one."}, 400
    try:
        if files:
            with guard.heavy("upload"):
                pages, warnings = read_documents(files)
        else:
            pages, warnings = [], []
        if files and not pages:
            return {"error": "No readable text found. " + " ".join(warnings)}, 422
        if not guard.ai_allowed():
            return {"error": guard.ai_limit_message()}, guard.ai_limit_status()
        with guard.heavy("ai", wait=2):
            report = verify(generate(topic, pages, content_format, detail, focus), pages)
    except ValueError as e:
        return {"error": str(e)}, 422
    except AIError as e:
        return {"error": str(e)}, e.status
    return {"report": report, "warnings": warnings, "grounded": bool(pages)}


@bp.post("/pdf")
@guard.rate_limit("export", 60)
def pdf():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("report"), dict):
        return {"error": "A report is required."}, 400
    topic = payload.get("topic", "")
    if not isinstance(topic, str) or len(topic) > 500:
        return {"error": "The topic is not valid."}, 400
    warnings = payload.get("warnings", [])
    if not valid_notes(warnings):
        return {"error": "The document notes are invalid."}, 400
    try:
        data = Report.model_validate(payload["report"]).model_dump()
    except (TypeError, ValueError):
        return {"error": "The report is invalid and cannot be exported."}, 400
    try:
        for section in data["sections"]:
            for point in section["points"]:
                point["sources"] = [dict(file=str(s["file"]), page=int(s["page"]), quote=str(s["quote"]))
                                    for s in point["sources"]]
        out = make_pdf(data, topic=topic, notes=warnings)
    except Exception:
        logging.exception("PDF failed")
        return {"error": "Could not make the PDF."}, 500
    return send_file(out, mimetype="application/pdf", as_attachment=True,
                     download_name=pdf_filename(data["title"]))
