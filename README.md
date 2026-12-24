# BriefReady

BriefReady turns a pasted client request into a rule-based, editable project brief. It marks stated details as confirmed, unclear or missing; results are drafts to confirm with the client.

## Architecture

```text
Browser: HTML + CSS + JavaScript
  |  POST /api/analyse
  |  (uploaded files: POST /api/read, then include extracted text)
  v
Flask: backend/app.py
  |
  +--> backend/analyser.py -- rules and regular expressions --> analysis JSON
  |                                                        |
  |<-------------------------------------------------------+
  |
  +--> backend/db.py --> SQLite (saved briefs and checklist state)

Optional backend API, not shown in the main UI:
  /api/generate and /api/research --> Google Gemini --> generated content/report
```

Run locally with Python 3.12: install `backend/requirements.txt`, set `GEMINI_API_KEY` only if using the optional Gemini endpoints, then run `python -m backend.app`. Open <http://127.0.0.1:5000>.

## Vercel deployment

This project is a Flask application, not a standalone static site. Set the Vercel project root to the repository root and use the Flask/Python framework preset; leave the output directory unset. The root `requirements.txt` and `pyproject.toml` declare the runtime dependencies for Vercel. `pyproject.toml` points Vercel to `backend.app:app`, which serves `frontend/index.html`, `/static/style.css`, `/static/script.js`, and the API routes together.

Set `GEMINI_API_KEY` in Vercel's environment settings if using the optional Gemini endpoints. On Vercel, SQLite defaults to `/tmp/briefs.db` so the function can start; this is temporary function storage, not durable persistence. Configure a persistent database before relying on saved briefs in production. Scanned-file OCR also requires the Tesseract executable, which is not installed by the Python package alone.

## Main technical decisions

- The main `/api/analyse` workflow is deterministic and rule-based; it does not call a generative AI model.
- The analyzer keeps evidence quotes from the request and separates confirmed, unclear and missing items. The editable brief, checklist and client questions are drafts, not verified facts.
- Uploaded files are read by the backend and their extracted text is sent through the same analysis path.
- The frontend uses plain JavaScript with no build step. Saved briefs are stored in SQLite; the browser's owner token scopes records but is not an account or authentication system.
- SQLite uses `DB_PATH` when set; otherwise it defaults to `briefs.db` locally and `/tmp/briefs.db` on Vercel. Vercel's temporary storage is not durable and may not be shared between function instances. Configure a persistent database before relying on saved briefs in production.

## Libraries and services

- Flask serves the application and JSON APIs; Gunicorn is available as a production WSGI server.
- Python standard library: `re` for rules, `sqlite3` for persistence, and standard file/XML utilities.
- File processing: `pypdfium2`, `pypdf`, Pillow, `pillow-heif`, and `pytesseract`. Scanned-file OCR also requires the Tesseract executable installed on the host.
- Optional research/PDF endpoints use `google-genai`, Pydantic, and ReportLab. The Google Gemini API is not part of the main request-analysis flow.
- `python-dotenv` loads local environment settings. The page loads Inter from Google Fonts.
- Browser speech, clipboard and share APIs are used when supported by the browser.

## AI assistance

Copilot assisted with implementation for this update. The primary request analyzer remains rule-based. Team contributions and user feedback: **TO FILL**.

## Progress against plan

The original project plan and milestone evidence were not in the repository. Add the planned milestones and verified status here: **TO FILL**.

## Known limitations

- English only. The rule-based analyzer can miss details or classify wording incorrectly; review the output with the client.
- Numeric date detection recognizes supported formats but does not validate whether a date is a real calendar date.
- Saved briefs use a browser-generated owner token, not user accounts or authentication.
- A persistent volume must be configured for SQLite when deploying to a host with ephemeral storage.
- The Gemini research endpoints remain available in the backend but their topic/essay generator UI is hidden.

## Saved Briefs API

- `POST /api/briefs` saves a project brief or generated content.
- `GET /api/briefs?q=...&sort=newest|oldest|title|starred` lists and searches saved briefs.
- `GET /api/briefs/<id>` retrieves a complete saved brief.
- `PATCH /api/briefs/<id>` updates its starred state; `DELETE /api/briefs/<id>` deletes it.

## Tests

Run `python -m tests.test_app` and `python -m tests.test_research`.
