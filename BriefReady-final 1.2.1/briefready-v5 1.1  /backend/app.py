import json
import logging
import os
import re
import sqlite3
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, send_file, send_from_directory
from pytesseract import TesseractError, TesseractNotFoundError
from werkzeug.middleware.proxy_fix import ProxyFix

from . import analyser, db, guard
from .ai_engine import generate_content
from .analyser import client_mail, readiness
from .brief import DETAILS, FOCUS, FORMATS, compose
from .digest import digest
from .i18n import translate
from .reader import read_pages
from .research.ai import AIError, Report
from .research.export import make_brief_pdf, make_pdf, pdf_filename, valid_notes
from .research.routes import bp as research_bp

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # uploads
MAX_JSON_BYTES = 1024 * 1024  # everything else
UPLOAD_PATHS = ("/api/read", "/api/research")
app.register_blueprint(research_bp)

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("briefready.audit").setLevel(logging.INFO)
guard.validate_rate_limit_config()

# Behind a hosting proxy, set TRUSTED_PROXIES so rate limits see each visitor's address.
TRUSTED_PROXIES = int(os.environ.get("TRUSTED_PROXIES") or 0)
if TRUSTED_PROXIES:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=TRUSTED_PROXIES, x_proto=TRUSTED_PROXIES)
if os.environ.get("TRUSTED_HOSTS"):
    app.config["TRUSTED_HOSTS"] = [h.strip() for h in os.environ["TRUSTED_HOSTS"].split(",") if h.strip()]
    app.config["TRUSTED_HOSTS"] += ["127.0.0.1", "localhost"]  # the container's own health check
_warned_proxy = False


@app.before_request
def guard_request():
    global _warned_proxy
    if not TRUSTED_PROXIES and not _warned_proxy and request.headers.get("X-Forwarded-For"):
        _warned_proxy = True
        app.logger.warning("Requests come through a proxy but TRUSTED_PROXIES is not set: "
                           "all visitors share address-based limits on non-AI endpoints.")
    if request.method not in ("POST", "PATCH", "DELETE"):
        return None
    if request.path not in UPLOAD_PATHS:
        request.max_content_length = MAX_JSON_BYTES
    if not same_origin():
        return {"error": "Cross-site requests are not allowed."}, 403
    guard.visitor_id()
    return None


def same_origin():
    """Stop other websites from submitting forms here. Non-browser clients send neither header."""
    site = request.headers.get("Sec-Fetch-Site")
    if site:
        return site in ("same-origin", "none")
    origin = request.headers.get("Origin")
    if not origin:
        return True
    allowed = {request.host, urlsplit(os.environ.get("SITE_URL", "")).netloc}
    return urlsplit(origin).netloc in allowed - {""}


@app.errorhandler(guard.Busy)
def busy(error):
    return {"error": "The server is busy. Try again in a moment."}, 503, {"Retry-After": "10"}


@app.errorhandler(db.QuotaExceeded)
def full(error):
    return {"error": f"You have {db.MAX_BRIEFS} saved briefs. Delete some to save more."}, 409


@app.errorhandler(sqlite3.Error)
def handle_database_error(error):
    app.logger.exception("Saved briefs database operation failed")
    return jsonify(error="Could not access saved briefs. Try again later."), 500


@app.errorhandler(UnicodeError)
def bad_text(error):
    return jsonify(error="The text contains characters that cannot be saved."), 400


@app.errorhandler(413)
def too_large(error):
    limit = "10 MB" if request.path in UPLOAD_PATHS else "1 MB"
    return jsonify(error=f"That is over the {limit} limit."), 413


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return jsonify(error="Not found."), 404
    return page("404.html", "/404", count=False), 404


@app.errorhandler(500)
def server_error(error):
    return jsonify(error="Something went wrong on the server. Try again."), 500


@app.after_request
def security_headers(response):
    guard.set_visitor_cookie(response)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'")
    response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if request.is_secure:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.path.startswith("/api/") and request.path != "/api/settings":
        response.headers["Cache-Control"] = "no-store"  # private data: never cache
    elif request.path.startswith(("/static/vendor/", "/static/img/")) and response.status_code in (200, 304):
        response.headers["Cache-Control"] = "public, max-age=86400"  # rarely changes
    return response


@app.get("/healthz")
def healthz():
    """Is the process answering?"""
    return {"ok": True}


@app.get("/readyz")
def readyz():
    """Can it reach its database?"""
    try:
        with db.connect() as con:
            con.execute("SELECT 1 FROM schema_migrations LIMIT 1").fetchone()
    except sqlite3.Error:
        app.logger.exception("Readiness check failed")
        return {"ok": False}, 503
    return {"ok": True}


def site_url():
    return (os.environ.get("SITE_URL") or request.url_root).rstrip("/")


def page(name, path, count=True):
    """Serve an HTML page, filling in the site address and (if set) the contact email."""
    html = (FRONTEND_DIR / name).read_text(encoding="utf-8")
    email = os.environ.get("CONTACT_EMAIL", "").strip()
    contact = f'<a href="mailto:{escape(email)}">{escape(email)}</a>' if email else ""
    html = html.replace("{{SITE}}", escape(site_url())).replace(
        "{{CONTACT}}", f" Contact: {contact}" if contact else "")
    if count:
        try:
            with db.connect() as con:
                db.count_view(con, path)
        except sqlite3.Error:
            app.logger.warning("Could not count a page view")
    return Response(html, mimetype="text/html")


def owner_id():
    owner = request.headers.get("X-Owner", "")
    return owner if re.fullmatch(r"[a-fA-F0-9]{32}", owner) else None


@app.get("/")
def home():
    return page("index.html", "/")


@app.get("/privacy")
def privacy():
    return page("privacy.html", "/privacy")


@app.get("/terms")
def terms():
    return page("terms.html", "/terms")


@app.get("/favicon.ico")
def favicon():
    return send_from_directory(str(FRONTEND_DIR), "img/favicon-32.png")


@app.get("/robots.txt")
def robots():
    return Response(f"User-agent: *\nDisallow: /api/\nSitemap: {site_url()}/sitemap.xml\n", mimetype="text/plain")


@app.get("/sitemap.xml")
def sitemap():
    urls = "".join(f"<url><loc>{escape(site_url() + p)}</loc></url>" for p in ("/", "/privacy", "/terms"))
    return Response('<?xml version="1.0" encoding="UTF-8"?><urlset '
                    f'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>', mimetype="application/xml")


@app.post("/api/brief")
@guard.rate_limit("brief", 60)
def custom_brief():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not valid_pairs(data.get("fields")):
        return {"error": "Analyse a request first."}, 400
    fmt, detail, focus = data.get("format"), data.get("detail"), data.get("focus")
    if not (fmt in list(FORMATS) and detail in list(DETAILS) and focus in list(FOCUS)):
        return {"error": "Choose a format, detail level and focus."}, 400
    text = data.get("request", "")
    if not isinstance(text, str) or len(text) > 5000 or sum(len(v) for _, v in data["fields"]) > 20_000:
        return {"error": "The brief is too long."}, 400
    try:
        with guard.heavy("ai", wait=2):
            content, engine, note = compose(data["fields"], fmt, detail, focus, text.strip(), guard.ai_allowed())
    except guard.Busy:  # the rules version needs no slot
        content, engine, note = compose(data["fields"], fmt, detail, focus, text.strip(), False)
    return {"content": content, "engine": engine, "note": note}


@app.post("/api/export/pdf")
@guard.rate_limit("export", 60)
def export_pdf():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "Nothing to export."}, 400
    title, parts, checks = data.get("title"), data.get("sections"), data.get("checks", [])
    topic = data.get("topic", "")
    mail = data.get("mail", "")
    if (not isinstance(title, str) or not title.strip() or not valid_pairs(parts) or not parts
            or not valid_checks(checks)
            or not isinstance(topic, str) or len(topic) > 500
            or not isinstance(mail, str) or len(mail) > 20_000
            or sum(len(h) + len(t) for h, t in parts) + sum(len(c[0]) for c in checks) + len(mail) > 200_000):
        return {"error": "Nothing to export."}, 400
    try:
        out = make_brief_pdf(title.strip()[:200], parts, checks, topic=topic, mail=mail)
    except Exception:
        app.logger.exception("Brief PDF failed")
        return {"error": "Could not make the PDF."}, 500
    return send_file(out, mimetype="application/pdf", as_attachment=True, download_name=pdf_filename(title))


def valid_pairs(value):
    return (isinstance(value, list) and len(value) <= 100 and all(
        isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p) for p in value))


def valid_checks(value):
    return (isinstance(value, list) and len(value) <= 200 and all(
        isinstance(c, list) and len(c) == 3 and isinstance(c[0], str) for c in value))


@app.post("/api/analyse")
@guard.rate_limit("analyse", 600)  # also runs while the visitor types
def analyse_request():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        return {"error": "Enter a project request."}, 400
    text = data["text"].strip()
    if not text or len(text) > 5000:
        return {"error": "Enter a request of up to 5,000 characters."}, 400
    result = analyser.analyse(text)
    result["mail"] = translate(result["mail"], data.get("lang"))
    return result


@app.post("/api/generate")
def generate_topic():
    if os.environ.get("PUBLIC_AI_ENDPOINTS", "on").lower() == "off":
        return {"error": "Not found."}, 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("topic"), str):
        return jsonify(error="Please enter a topic."), 400

    topic = data["topic"].strip()
    if not topic:
        return jsonify(error="Please enter a topic."), 400
    if len(topic) > 500:
        return jsonify(error="Topic must be 500 characters or fewer."), 400
    if not guard.ai_allowed():
        return jsonify(error=guard.ai_limit_message()), guard.ai_limit_status()

    prompt = f"""You are BriefReady, an intelligent AI content assistant.

Analyse the following topic and generate well-structured, relevant and informative content.

Topic: {topic}

Include:
1. Introduction
2. Main concepts
3. Important information
4. Key findings
5. Conclusion

Avoid unnecessary repetition.
Use clear professional language."""

    try:
        with guard.heavy("ai"):
            content = generate_content(prompt)
    except AIError as error:
        return jsonify(error=str(error)), error.status
    if not content:
        return jsonify(error="AI generation failed."), 502
    return jsonify(success=True, topic=topic, content=content)


@app.post("/api/mail")
@guard.rate_limit("analyse", 300)
def build_mail():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "Invalid request."}, 400
    items, vague, answers = data.get("items"), data.get("vague"), data.get("answers")
    if not all(isinstance(value, list) for value in (items, vague, answers)):
        return {"error": "Items, vague terms and answers are required."}, 400
    if any(len(value) > 500 for value in (items, vague, answers)):
        return {"error": "Invalid analysis data."}, 400
    try:
        return {"mail": translate(client_mail(items, vague, answers), data.get("lang")),
                "score": readiness(items, answers)}
    except (KeyError, TypeError, AttributeError, ValueError):
        return {"error": "Invalid analysis data."}, 400


@app.post("/api/read")
@guard.rate_limit("read", 30)
def read_uploaded_file():
    upload = request.files.get("file")
    if upload is None:
        return {"error": "Choose a file to read."}, 400
    try:
        with guard.heavy("upload"):
            pages, total = read_pages(upload.read())
            text, highlights, trimmed = digest(pages)
        return {"text": text, "highlights": highlights, "trimmed": trimmed,
                "pages": total, "pages_read": len(pages)}
    except TesseractNotFoundError:
        app.logger.exception("Tesseract OCR is unavailable")
        return {"error": "Scanned-file OCR is unavailable on this server."}, 503
    except TesseractError:
        app.logger.exception("Tesseract could not read the uploaded file")
        return {"error": "Could not extract text from the scanned file."}, 422
    except ValueError as error:
        return {"error": str(error)}, 422


@app.route("/api/briefs", methods=["GET", "POST"], strict_slashes=False)
@guard.rate_limit("briefs", 600)
def briefs():
    owner = owner_id()
    if owner is None:
        return {"error": "A valid owner identifier is required."}, 400
    if request.method == "GET":
        rows = request.args
        offset = min(max(rows.get("offset", 0, type=int), 0), db.MAX_BRIEFS)
        with db.connect() as con:
            return jsonify(db.list_briefs(con, owner, rows.get("q", "")[:200], rows.get("sort", "newest"), offset))

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "A JSON request body is required."}, 400

    if "topic" in data or "content" in data:
        topic, content = data.get("topic"), data.get("content")
        title = data.get("title", topic)
        kind = data.get("kind", "generated")
        if not isinstance(topic, str) or not topic.strip() or len(topic.strip()) > 500:
            return {"error": "Enter a topic of up to 500 characters."}, 400
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
            return {"error": "Enter a brief title of up to 120 characters."}, 400
        if kind not in ("generated", "research_report"):
            return {"error": "Unsupported saved brief type."}, 400
        if isinstance(content, (dict, list)):
            content = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
        if not isinstance(content, str) or not content.strip() or len(content) > 200_000:
            return {"error": "Generated content must be non-empty and at most 200,000 characters."}, 400
        with db.connect() as con:
            brief_id = db.save_generated_brief(con, owner, topic.strip(), content, kind, title.strip())
        guard.audit("brief_saved", id=brief_id, kind=kind)
        return {"id": brief_id}, 201

    if not isinstance(data.get("request"), str):
        return {"error": "A project request is required."}, 400
    text = data["request"].strip()
    if not text or len(text) > 5000:
        return {"error": "Enter a project request of up to 5,000 characters."}, 400
    fields, checks = data.get("fields"), data.get("checks")
    if not isinstance(fields, list) or not isinstance(checks, list):
        return {"error": "Fields and checklist items are required."}, 400
    mail = data.get("mail", "")
    if not isinstance(mail, str) or len(mail) > 20_000 or len(fields) > 100 or len(checks) > 200:
        return {"error": "Saved brief data exceeds the allowed size."}, 400
    if not valid_pairs(fields) or not valid_checks(checks):
        return {"error": "Fields and checklist items are not in the right shape."}, 400
    if len(json.dumps([fields, checks, mail], ensure_ascii=False)) > 200_000:
        return {"error": "Saved brief data exceeds the allowed size."}, 400
    with db.connect() as con:
        brief_id = db.save_brief(con, owner, text, fields, mail, checks)
    guard.audit("brief_saved", id=brief_id, kind="project")
    return {"id": brief_id}, 201


@app.route("/api/briefs/<int:brief_id>", methods=["GET", "PATCH", "DELETE"])
def brief(brief_id):
    owner = owner_id()
    if owner is None:
        return {"error": "A valid owner identifier is required."}, 400
    if brief_id >= 2**63:  # larger than SQLite can hold
        return {"error": "Brief not found."}, 404
    if request.method == "GET":
        with db.connect() as con:
            saved = db.get_brief(con, owner, brief_id)
        return (saved, 200) if saved is not None else ({"error": "Brief not found."}, 404)
    if request.method == "PATCH":
        data = request.get_json(silent=True)
        if isinstance(data, dict) and "title" in data:
            title = data["title"]
            if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
                return {"error": "Enter a name of up to 120 characters."}, 400
            with db.connect() as con:
                renamed = db.rename(con, owner, brief_id, title.strip())
            return ("", 204) if renamed else ({"error": "Brief not found."}, 404)
        if not isinstance(data, dict) or not isinstance(data.get("starred"), bool):
            return {"error": "A starred value is required."}, 400
        with db.connect() as con:
            updated = db.star(con, owner, brief_id, data["starred"])
        return ("", 204) if updated else ({"error": "Brief not found."}, 404)
    with db.connect() as con:
        deleted = db.delete(con, owner, brief_id)
    guard.audit("brief_deleted" if deleted else "delete_refused", id=brief_id)
    return ("", 204) if deleted else ({"error": "Brief not found."}, 404)


@app.post("/api/briefs/<int:brief_id>/export")
@guard.rate_limit("export", 60)
def export_saved_brief(brief_id):
    owner = owner_id()
    if owner is None:
        return {"error": "A valid owner identifier is required."}, 400
    if brief_id >= 2**63:
        return {"error": "Brief not found."}, 404
    with db.connect() as con:
        saved = db.get_brief(con, owner, brief_id)
    if saved is None:
        return {"error": "Brief not found."}, 404

    if saved["kind"] == "research_report":
        try:
            data = json.loads(saved["content"])
            if not isinstance(data, dict) or not valid_notes(data.get("warnings", [])):
                return {"error": "The saved research report is invalid and cannot be exported."}, 422
            report_data = data.get("report")
            report = Report.model_validate(report_data)
        except (ValueError, TypeError):
            return {"error": "The saved research report is invalid and cannot be exported."}, 422
        try:
            out = make_pdf(report.model_dump(), topic=saved["topic"], created=saved["created"],
                           title=saved["title"], notes=data.get("warnings", []))
        except Exception:
            app.logger.exception("Saved research PDF failed")
            return {"error": "Could not make the PDF."}, 500
    else:
        if saved["kind"] == "project":
            parts, checks = saved["fields"], saved["checks"]
        elif saved["kind"] == "generated":
            parts, checks = [["", saved["content"]]], []
        else:
            return {"error": "This saved brief type cannot be exported."}, 422
        if (not valid_pairs(parts) or not valid_checks(checks)
                or sum(len(heading) + len(text) for heading, text in parts) > 200_000):
            return {"error": "The saved brief is invalid and cannot be exported."}, 422
        try:
            out = make_brief_pdf(saved["title"], parts, checks, topic=saved["topic"],
                                 created=saved["created"], mail=saved["mail"])
        except Exception:
            app.logger.exception("Saved brief PDF failed")
            return {"error": "Could not make the PDF."}, 500

    return send_file(out, mimetype="application/pdf", as_attachment=True,
                     download_name=pdf_filename(saved["title"]))


@app.get("/api/settings")
def settings():
    response = jsonify({"contact": os.environ.get("CONTACT_EMAIL", "").strip(), "sorts": [
        ["newest", "Newest"], ["oldest", "Oldest"], ["title", "Title"], ["starred", "Starred"]
    ]})
    response.cache_control.max_age = 3600
    return response


if __name__ == "__main__":
    load_dotenv(PROJECT_ROOT / ".env")
    guard.validate_rate_limit_config()
    if os.environ.get("DB_PATH"):
        db.configure(os.environ["DB_PATH"])
    app.run(port=int(os.environ.get("PORT", 5000)))
