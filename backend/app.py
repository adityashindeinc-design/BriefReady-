import json
import os
import re
import sqlite3
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from pytesseract import TesseractError, TesseractNotFoundError

from . import analyser, db
from .ai_engine import generate_content
from .analyser import client_mail, readiness
from .reader import read_file
from .research.ai import AIError
from .research.routes import bp as research_bp, limited

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
app.register_blueprint(research_bp)


@app.errorhandler(sqlite3.Error)
def handle_database_error(error):
    app.logger.exception("Saved briefs database operation failed")
    return jsonify(error="Could not access saved briefs. Try again later."), 500


def owner_id():
    owner = request.headers.get("X-Owner", "")
    return owner if re.fullmatch(r"[a-fA-F0-9]{32}", owner) else None


@app.get("/")
def home():
    return send_from_directory(str(FRONTEND_DIR), "index.html")


@app.post("/api/analyse")
def analyse_request():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        return {"error": "Enter a project request."}, 400
    text = data["text"].strip()
    if not text or len(text) > 5000:
        return {"error": "Enter a request of up to 5,000 characters."}, 400
    return analyser.analyse(text)


@app.post("/api/generate")
def generate_topic():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("topic"), str):
        return jsonify(error="Please enter a topic."), 400

    topic = data["topic"].strip()
    if not topic:
        return jsonify(error="Please enter a topic."), 400
    if len(topic) > 500:
        return jsonify(error="Topic must be 500 characters or fewer."), 400
    if limited(request.remote_addr, 10, 600) or limited(
        "all", int(os.environ.get("DAILY_LIMIT", 200)), 86400
    ):
        return jsonify(error="Too many requests. Try again later."), 429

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
        content = generate_content(prompt)
    except AIError as error:
        return jsonify(error=str(error)), error.status
    if not content:
        return jsonify(error="AI generation failed."), 502
    return jsonify(success=True, topic=topic, content=content)


@app.post("/api/mail")
def build_mail():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "Invalid request."}, 400
    items, vague, answers = data.get("items"), data.get("vague"), data.get("answers")
    if not all(isinstance(value, list) for value in (items, vague, answers)):
        return {"error": "Items, vague terms and answers are required."}, 400
    try:
        return {"mail": client_mail(items, vague, answers), "score": readiness(items, answers)}
    except (KeyError, TypeError):
        return {"error": "Invalid analysis data."}, 400


@app.post("/api/read")
def read_uploaded_file():
    upload = request.files.get("file")
    if upload is None:
        return {"error": "Choose a file to read."}, 400
    try:
        return {"text": read_file(upload.read())}
    except TesseractNotFoundError:
        app.logger.exception("Tesseract OCR is unavailable")
        return {"error": "Scanned-file OCR is unavailable on this server."}, 503
    except TesseractError:
        app.logger.exception("Tesseract could not read the uploaded file")
        return {"error": "Could not extract text from the scanned file."}, 422
    except ValueError as error:
        return {"error": str(error)}, 422


@app.route("/api/briefs", methods=["GET", "POST"], strict_slashes=False)
def briefs():
    owner = owner_id()
    if owner is None:
        return {"error": "A valid owner identifier is required."}, 400
    if request.method == "GET":
        rows = request.args
        with db.connect() as con:
            return jsonify(db.list_briefs(con, owner, rows.get("q", "")[:200], rows.get("sort", "newest")))

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "A JSON request body is required."}, 400

    if "topic" in data or "content" in data:
        topic, content = data.get("topic"), data.get("content")
        kind = data.get("kind", "generated")
        if not isinstance(topic, str) or not topic.strip() or len(topic.strip()) > 500:
            return {"error": "Enter a topic of up to 500 characters."}, 400
        if kind not in ("generated", "research_report"):
            return {"error": "Unsupported saved brief type."}, 400
        if isinstance(content, (dict, list)):
            content = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
        if not isinstance(content, str) or not content.strip() or len(content) > 200_000:
            return {"error": "Generated content must be non-empty and at most 200,000 characters."}, 400
        with db.connect() as con:
            brief_id = db.save_generated_brief(con, owner, topic.strip(), content, kind)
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
    with db.connect() as con:
        brief_id = db.save_brief(con, owner, text, fields, mail, checks)
    return {"id": brief_id}, 201


@app.route("/api/briefs/<int:brief_id>", methods=["GET", "PATCH", "DELETE"])
def brief(brief_id):
    owner = owner_id()
    if owner is None:
        return {"error": "A valid owner identifier is required."}, 400
    if request.method == "GET":
        with db.connect() as con:
            saved = db.get_brief(con, owner, brief_id)
        return (saved, 200) if saved is not None else ({"error": "Brief not found."}, 404)
    if request.method == "PATCH":
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("starred"), bool):
            return {"error": "A starred value is required."}, 400
        with db.connect() as con:
            updated = db.star(con, owner, brief_id, data["starred"])
        return ("", 204) if updated else ({"error": "Brief not found."}, 404)
    with db.connect() as con:
        deleted = db.delete(con, owner, brief_id)
    return ("", 204) if deleted else ({"error": "Brief not found."}, 404)


@app.get("/api/settings")
def settings():
    response = jsonify({"sorts": [
        ["newest", "Newest"], ["oldest", "Oldest"], ["title", "Title"], ["starred", "Starred"]
    ]})
    response.cache_control.max_age = 3600
    return response


if __name__ == "__main__":
    load_dotenv(PROJECT_ROOT / ".env")
    if os.environ.get("DB_PATH"):
        db.configure(os.environ["DB_PATH"])
    app.run()
