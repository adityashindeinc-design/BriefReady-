# Reliability, performance and security review

## Stack
Flask 3.1 and Gunicorn, plain JavaScript (no build step), SQLite, Tesseract OCR, optional Google Gemini,
one Dockerfile. No accounts or login sessions, payments, email, admin role or background worker. Paid-AI
rate limits use a signed anonymous browser cookie, not an authentication mechanism.

## Findings and what was done

| Severity | Finding (reproduced unless noted) | Where | Fix |
|---|---|---|---|
| High | A 1.3 KB PDF with a huge page would render to about 3.3 GB (calculated, not run) | `reader.py`, `research/documents.py` | Render size capped |
| High | One 48-megapixel photo peaked at about 1,036 MB of memory | `reader.py` | Shrunk while opening: about 330 MB (JPEG), 420 MB (PNG) |
| High | No limit on file reading, PDF export or saving | `app.py` | Per-visitor limits, size limits, 500 briefs per browser ID |
| High | AI limits were in memory, so a restart reset the daily spending cap | `research/routes.py` | Atomic sliding windows in SQLite or shared Redis |
| Medium | 16 identical saves at once created 9 copies | `db.py` | Check and insert in one locked transaction |
| Medium | A 5 MB "brief" was accepted and stored | `app.py` | 1 MB JSON limit, 200,000 characters per brief |
| Medium | Gemini Interactions API stores requests by default | `research/ai.py` | `store=False` |
| Medium | `/api/generate` path had no time limit of its own and the SDK retries 4 times | `research/ai.py` | Time limit, one retry |
| Medium | OCR ran while holding the PDF lock, so one scan blocked all PDFs (from reading the code) | `reader.py` | OCR runs outside the lock, with a time budget |
| Medium | Other websites could submit upload forms from a visitor's browser (from reading the code) | `app.py` | Cross-site requests refused |
| Medium | Old database layouts could leave a deleted brief's checklist behind for a reused id (from reading the code) | `db.py` | Checklist deleted explicitly |
| Low | Private API answers had no `no-store`; some security headers missing | `app.py` | Added |
| Low | Indexes did not match queries | `db.py` | One matching index. With 20,000 briefs: file 382 MB to 194 MB, saves about 1.0 ms to 0.65 ms, listing unchanged |
| Low | Saved list stopped at 100 with no way to see more | `db.py`, `script.js` | "Load more" |
| Low | No health checks; stop signal might not reach Gunicorn | `Dockerfile` | `/healthz`, `/readyz`, `exec` |

## Checked and found sound
- Every read, change and delete of a brief is limited to its owner ID; changing the number in the URL does not work.
- SQL values are passed as parameters. The only inserted text is a sort order chosen from a fixed list.
- Text shown in the page is escaped, and the content security policy blocks inline scripts.
- File type is decided by content. Uploads are not stored. PDF text is escaped.
- No API key in browser code.

## Not applicable
Payments, redemptions, passwords, login and recovery, and admin roles do not exist in this app. A signed
cookie identifies anonymous visitors only for the paid-AI quota.

## Deployment and verification status
- The source tree has no GitHub Actions or other CI workflow; tests run through the documented Python modules.
- The Fly.io manifest targets `briefreadyfinal`; the public `/healthz` and `/readyz` checks returned `{"ok":true}` on 2026-12-29. This confirms the public process and database readiness endpoints, not the contents of Fly Secrets or a restart/persistent-volume test.
- No Render deployment is configured. Render is described only as an alternative hosting option in `docs/OPERATIONS.md`.
- Hindi PDF rendering was checked with a generated multi-page Hindi-English PDF; the bundled Noto Sans Devanagari font rendered Hindi and ₹ visibly. Automated tests also verify font embedding and PDF generation.
- No real Gemini request, live Fly-secret check, or deployment was made during this verification. The local Fly manifest's `SITE_URL` update is not active in production until deployed. Live Gemini output remains unverified until run with a securely configured key.

## AI use
User text is treated as data in the prompts, the model has no tools, limits are enforced in code, and research
quotes are checked against the pages. Prompt instructions cannot fully stop a document from steering the
model's wording, so results stay labelled as drafts.

## Remaining risks
1. **The owner ID is not a login.** Anyone who obtains it can read those briefs, and clearing browser data
   loses access. Real accounts are a separate project; do not store sensitive client data until then.
2. **Anonymous limits are not account limits.** Paid AI calls use a signed browser cookie, but clearing
   browser data can create a new visitor. The site-wide daily AI cap remains shared; non-AI limits still
   use the network address. The cookie is not authentication.
3. **The container runs as root.** Changing that needs the disk's file ownership changed at the same time,
   or saving breaks; do it on staging.
4. **Memory on 512 MB is still tight** for the largest uploads, since Tesseract needs memory on top of the
   figures above (not measured).
5. **Backups are manual.** Schedule them and copy them off the server.
6. **One server for the full app** (see OPERATIONS.md); Redis shares AI limits only.
7. **Not verified:** the Docker image was not built (no Docker service available), nothing was tested on a
   real host, and no real Gemini call was made. Test these on staging.
8. A PDF report download (`/api/research/pdf`) accepts report data from the browser, so someone can make a
   PDF with their own text under the report layout. It is only returned to them.
9. The content security policy still allows inline styles (`style-src 'unsafe-inline'`), which the current page uses.
