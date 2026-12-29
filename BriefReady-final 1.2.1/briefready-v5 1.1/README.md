# BriefReady

BriefReady turns a pasted client request into a rule-based, editable project brief. It marks stated details as confirmed, unclear or missing; results are drafts to confirm with the client.

## Architecture

```text
Browser: HTML + CSS + JavaScript
  |  POST /api/analyse
  |  (uploaded files: POST /api/read, then include extracted text)
  |  custom versions: POST /api/brief    PDF: POST /api/export/pdf
  v
Flask: backend/app.py
  |
  +--> backend/analyser.py -- rules and regular expressions --> analysis JSON
  |                                                        |
  |<-------------------------------------------------------+
  |
  +--> backend/db.py --> SQLite (saved briefs and checklist state)

Research brief UI and API:
  POST /api/research --> PDF reader/OCR --> Google Gemini --> verified structured report
```

## Run it

Needs Python 3.12. Scanned files also need Tesseract installed.

```bash
# from the project folder (the one with this README)
pip install -r backend/requirements.txt
python -m backend.app
```

Open <http://127.0.0.1:5000>. `GEMINI_API_KEY` is optional for the rule-based project analyzer;
AI topic generation and the research brief feature require it.

## Deploy on Fly.io

The repository includes a Dockerfile and `fly.toml`. From the repository root, authenticate with `fly auth login`, create the configured app with `fly launch --no-deploy` if needed, create the `briefready_data` volume in `iad`, then run `fly deploy --app briefreadyfinal`. Set `GEMINI_API_KEY` with Fly Secrets; the database path is `/data/briefready.db` on the mounted volume. Never commit `.env` or database files.

## Main technical decisions

- The main `/api/analyse` workflow is deterministic and rule-based; it does not call a generative AI model.
- The analyzer keeps evidence quotes from the request and separates confirmed, unclear and missing items. The editable brief, checklist and client questions are drafts, not verified facts.
- Dates preserve the client's wording; invalid, yearless, relative, festival-based, or ambiguous dates are marked for clarification. SMS reminders and order tracking are identified as requested requirements only; this app does not send SMS or connect to fulfillment services.
- Uploaded files are read by the backend and their extracted text is sent through the same analysis path.
- The research brief form sends an optional topic, up to five PDFs, a content format, detail level, and one or more focus areas to `/api/research`. Gemini uses these preferences to change the brief's organization, depth, and information priorities; supported formats include research reports, slide content, executive summaries, project briefs, technical reports, and study notes. The backend extracts layout-preserving page text in order, removes repeated page furniture where layout coordinates allow, and verifies quotes against cited pages. Extraction is capped at 150 pages and 200,000 characters, with truncation warnings.
- Scanned research pages use OCR for up to 15 pages or 120 seconds per request. Tesseract must be installed on the server; otherwise unreadable scans produce a clear OCR warning instead of fabricated content.
- Gemini is instructed to cover the document overview, topic and purpose, findings, facts/statistics, arguments, relevant information, conclusions, interpretations, and source-page references. Interpretations remain separate from document-stated facts.
- `GEMINI_API_KEY`, `GEMINI_MODEL` and optional `GEMINI_FALLBACK` are read server-side. The API key is never sent to the browser. `/api/generate` remains available for topic-only plain-text generation.
- Research, saved-brief and project-brief PDF exports embed Noto Sans Devanagari and use HarfBuzz shaping for Hindi and mixed Hindi-English text.
- Paid AI requests are limited to 10 per signed browser session per 10 minutes, plus the site-wide `DAILY_LIMIT`. A shared Redis store and `RATE_LIMIT_SECRET` are required for consistent AI limits across multiple app instances.
- The frontend uses plain JavaScript with no build step. Saved briefs are stored in SQLite; the browser's owner token scopes records but is not an account or authentication system.
- SQLite uses `DB_PATH` (default `briefs.db`). For deployment, point it to a writable persistent mounted volume, such as `/var/data/briefready.db`; ephemeral container storage may be lost on redeploy.

## Libraries and services

- Flask serves the application and JSON APIs; Gunicorn is available as a production WSGI server.
- Python standard library: `re` for rules, `sqlite3` for persistence, and standard file/XML utilities.
- File processing: `pypdfium2`, `pypdf`, Pillow, `pillow-heif`, and `pytesseract`. Scanned-file OCR also requires the Tesseract executable installed on the host.
- Research generation and PDF export use `google-genai`, Pydantic, ReportLab, Noto Sans Devanagari, and HarfBuzz. Redis is optional for a single instance and used for shared AI limits when scaling.
- `python-dotenv` loads local environment settings. The page loads Inter from Google Fonts.
- Browser speech, clipboard and share APIs are used when supported by the browser.

## AI assistance

Copilot assisted with implementation for this update. The primary request analyzer remains rule-based.

## Languages

English, Hindi and Hinglish, chosen at the top of the home page. On-screen words are in `frontend/i18n.json` (also used for the client message); add a line there for new text. `backend/hindi.py` lets the analyzer read common Hindi and Hinglish words. PDF exports support Hindi, English, and mixed text. Run `python -m tests.test_languages`.

## Deployment and operations

See [docs/OPERATIONS.md](docs/OPERATIONS.md) for environment variables, hosting, migrations, backups, rollback and load testing, and [docs/REVIEW.md](docs/REVIEW.md) for the security review and remaining risks.

## Known limitations

- Reads English, plus common Hindi and Hinglish words. The rule-based analyzer can miss details or classify wording incorrectly; review the output with the client.
- Invalid, incomplete, relative, festival-based, and ambiguous dates are preserved and marked for clarification rather than converted to invented dates.
- Saved briefs use a browser-generated owner token, not user accounts or authentication.
- A persistent volume must be configured for SQLite when deploying to a host with ephemeral storage.
- Gemini output can be inaccurate; document quotes are checked against extracted text, but general-knowledge output has no sources and should be verified.

## Saved Briefs API

- `POST /api/briefs` saves a project brief or generated content; generated saves accept separate `title` and `topic` fields, with the creation date recorded in SQLite.
- `GET /api/briefs?q=...&sort=newest|oldest|title|starred&offset=0` lists and searches saved briefs, 100 at a time.
- `GET /api/briefs/<id>` retrieves a complete saved brief.
- `PATCH /api/briefs/<id>` renames or stars a saved brief; `DELETE /api/briefs/<id>` deletes it.
- `POST /api/briefs/<id>/export` exports the stored brief as a multi-page PDF with its saved title, topic and creation date. `POST /api/export/pdf` remains available for exporting the current unsaved brief.

## Tests

Run all repository test modules:

```bash
python -m tests.test_app
python -m tests.test_research
python -m tests.test_features
python -m tests.test_client_requirements
python -m tests.test_security
python -m tests.test_languages
```

Gemini calls in the unit tests are stubbed; no production API key is needed. The separately opt-in
`tests.live_gemini_e2e.py` sends nine requests to a deployed HTTPS app and saves secret-free evidence.

## Added features

- File reading: up to 50 PDF pages (10 scanned), headers and page numbers removed, long documents condensed to the most relevant sentences with key points and page numbers. Rule-based.
- Custom brief: format, detail and focus (`POST /api/brief`). Uses Gemini if `GEMINI_API_KEY` is set, otherwise rules; the screen says which.
- Saved briefs: rename (`PATCH /api/briefs/<id>` with `title`), filter by type, PDF export.
- Site: privacy, terms, 404, robots.txt, sitemap.xml, link preview image, favicons, security headers.
- Page counts: stored in your own database, no third party. Show with `python -m backend.stats`.
- Set `CONTACT_EMAIL` and `SITE_URL` in `.env` (see `.env.example`).
- Home page: a desk scene (3D render made with Blender, `frontend/img/desk/`). `frontend/desk.js` makes the objects on it buttons that run the example through the real tool.
- Libraries in `frontend/vendor/`: Lenis 1.3.11. `frontend/figure.js` contains the Hairline kernel.

## Roadmap (planned, not built)

1. User accounts, so saved briefs follow a person instead of one browser.
2. Scheduled off-server backups.
3. Run the container as a non-root user (needs a disk ownership change, see docs/REVIEW.md).
4. Wider Hindi and Hinglish word coverage, tested against real client messages.
