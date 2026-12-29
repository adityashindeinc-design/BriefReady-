# Running BriefReady

## Services needed
- Python 3.12 (or the Dockerfile) and Tesseract for scanned files.
- One disk that survives restarts, for the SQLite file.
- Optional: a Google Gemini API key, for "Make my version".
- Not needed: Redis, a queue, or a separate database server.

## Environment variables
| Name | Default | Purpose |
|---|---|---|
| `DB_PATH` | `briefs.db` | SQLite file. In production this **must** be on a persistent disk. |
| `SITE_URL` | detected | Public `https://` address. Set it in production. |
| `CONTACT_EMAIL` | empty | Shown on the site. |
| `GEMINI_API_KEY` | empty | Secret. Set only in the host's dashboard or a local `.env`. |
| `GEMINI_MODEL`, `GEMINI_FALLBACK` | see `.env.example` | Model names. |
| `DAILY_LIMIT` | `200` | Site-wide cap on Gemini requests per 24 hours. |
| `TRUSTED_PROXIES` | `0` | Proxies in front of the app. See below. |
| `TRUSTED_HOSTS` | empty | Accepted host names, comma separated. |
| `PUBLIC_AI_ENDPOINTS` | `on` | `off` disables `/api/generate` and `/api/research`. |
| `MAX_UPLOAD_JOBS`, `MAX_AI_JOBS` | `1`, `4` | Slow jobs at once, per worker. |
| `WEB_CONCURRENCY` | `1` | Gunicorn workers (Docker). |
| `RATE_LIMITS` | `on` | `off` for local load tests only. |
| `PORT` | `10000` in Docker, `5000` locally | Listening port. |

`TRUSTED_PROXIES`, `TRUSTED_HOSTS`, `MAX_UPLOAD_JOBS` and `MAX_AI_JOBS` are read at start-up
from real environment variables. `python -m backend.app` does not take them from `.env`.

## Hosting
A single container with a small persistent disk fits this app. Scale the server up before adding servers.

One option is Render (checked December 2026; confirm on their pricing page): a 512 MB web service
at $7/month plus disk at $0.25 per GB per month. Its **free** service cannot attach a disk, so saved
briefs are lost on every restart, redeploy or spin-down. Any host that runs a Dockerfile with a
persistent disk also works.

## Deploy safely
1. **Back up the current live database first**, if there is one (commands below). Copy the file off the server.
2. Run the tests: `python -m tests.test_app`, `test_research`, `test_features`, `test_security`.
3. Deploy to a **staging** copy first, with a copy of the database, not the live one.
4. Set `DB_PATH` (on the disk, e.g. `/var/data/briefready.db`), `SITE_URL` and `TRUSTED_PROXIES`.
5. Set the health check path to `/readyz`.
6. Start with one instance and `WEB_CONCURRENCY=1`.
7. Check: analyse an example, save it, reload, upload a picture, export a PDF. Restart and confirm the brief is still there.
8. Check the proxy setting (below). Then deploy to production and repeat step 7.
9. Watch the logs for `rate_limited`, `ERROR` and restarts for the first day.

### TRUSTED_PROXIES
Behind a host's load balancer every request appears to come from the proxy. Left at `0`, all visitors
share one rate limit (the log warns once). Start with `1`. Then save a brief from two different networks
(Wi-Fi and mobile data) and compare `client=` in the `brief_saved` log lines. Different values are
correct. If they match, try `2`. Never set it higher than the real number: visitors could then fake
their address. HTTPS-only headers (HSTS) also depend on this setting.

## Migrations
They run automatically at start-up, once each, inside one transaction. An existing database is first
copied to `<DB_PATH>.pre-migration-v<N>.bak`.

    python -m backend.migrate --status     # read-only
    python -m backend.migrate              # apply without starting the site

This release: (1) records the existing schema, (2) replaces six unused indexes on `briefs` with one on
`(owner, created, id)`, (3) adds tables for rate limits. No saved row is removed. The database also
switches to WAL mode, which adds `-wal` and `-shm` files beside it.

Operational impact: index building takes a lock, about a moment for thousands of rows. Leave free disk
space of at least twice the database size. Deleting indexes does not shrink the file until a `VACUUM`,
which is optional.

To add a migration, append a function to `MIGRATIONS` in `backend/migrations.py`. Never edit a released one.

## Backup and restore

    python -m backend.backup create                      # <DB_PATH>.<time>.bak
    python -m backend.backup create /somewhere/x.bak
    python -m backend.backup verify /somewhere/x.bak

Use this command, not a file copy: with WAL, recent writes may not be in the main file yet.
Back up daily and before every deploy, keep copies somewhere other than the server's disk, and protect
them like the database (they contain client requests). Nothing schedules this for you yet.

Restore **into a new file**, so the current one is kept:

1. Stop the app (or pause the service).
2. `python -m backend.backup restore /somewhere/x.bak /var/data/briefready-restored.db`
3. Set `DB_PATH` to the new file and start.
4. Check `/readyz` and open a saved brief.

If your host cannot run commands while the app is stopped, restore while it runs, then change `DB_PATH`
and restart. Anything saved in between is not in the restored file.

## Rollback
- **Code rollback (try this first).** Redeploy the previous version and keep the database. The old code
  reads and writes a migrated database (tested locally). It recreates its old indexes and ignores the new
  tables. No data is lost. You also lose this release's protections.
- **Migration rollback.** There are no automatic "down" migrations. None is needed for this release.
- **Restoring a backup.** Only for damaged or wrongly changed data. **Everything saved, renamed or deleted
  after the backup is lost**, and briefs deleted after it come back.

## Crashes, restarts and monitoring
- `/healthz`: the process answers. `/readyz`: it can also reach the database.
- On a stop signal Gunicorn gets 30 seconds to finish requests. Longer ones are cut off; the visitor retries.
- The host must restart a crashed container. Gunicorn restarts a crashed worker.
- A Docker health check alone does not restart a container; use your host's health check.
- Saving the same brief twice returns the same id, so retrying a save is safe.
- SQLite transactions mean a crash cannot leave a half-saved brief.
- Set an uptime monitor on `/readyz`, and a budget alert on the Gemini project.

## Background jobs: not added, on purpose
The only slow work is reading scanned files and calling Gemini, and the visitor is waiting for the answer
both times. There is no email or scheduled report. A queue would need a second process, job storage,
polling in the page and temporary storage of uploads, which the privacy page says are not kept. Instead,
slow work is capped, time-limited and answers "busy, try again" when full.

Add a queue if logs show frequent 503 "busy" answers or uploads regularly taking over a minute.
Then: store jobs with an idempotency key, limit attempts, keep a failed state, delete the upload after.

## Running more than one instance
Workers on **one** server are fine: limits and data are in SQLite, and memory limits are per worker
(each extra worker needs its own memory).

Several servers are **not** supported yet, because each would have its own SQLite file (so briefs and rate
limits would differ between them). That needs: PostgreSQL with a connection pool, a data migration, and
the limiter moved with it. There are no server sessions or stored uploads to share. Never put SQLite on a
network file share.

## Caching
- Fonts aside, images and vendor libraries are now cached by the browser for one day. If you replace one,
  rename it so visitors get it at once.
- Other static files are revalidated each time, so updates show immediately.
- Saved briefs are sent with `no-store`.
- No Redis and no server-side result cache: listing a visitor's briefs took under 2 ms with 20,000 rows
  in a local test, so a cache would add stale-data risk for little gain.

## Load testing

    pip install -r loadtest/requirements.txt
    DB_PATH=/tmp/load.db RATE_LIMITS=off gunicorn backend.app:app -b 127.0.0.1:5000 --threads 8
    locust -f loadtest/locustfile.py --headless -u 50 -r 10 -t 2m --stop-timeout 30 --host http://127.0.0.1:5000

`gunicorn` does not run on Windows; use `python -m backend.app` there (results will be lower), or Docker.
For staging, set `ALLOW_REMOTE=<staging host name>` and keep rate limits on unless you turn them off
there for the test. Do not test production without the owner's permission.

A 60-second local run on a development machine (50 users) sent 1,068 requests with no failures, with a
95th percentile of 54 ms. That is a smoke test, not a measure of what your host can take. It uploads
small text files only, not slow scans.

## Secrets
No key or `.env` file was found in the files reviewed. Git history was not included, so check it:

    git log --all --oneline -- .env '**/.env'
    git log --all -p -S"AIza" --oneline

If a key ever appeared in a commit, log, screenshot or chat, **rotate it**: create a new key in Google AI
Studio, set it on the host, redeploy, confirm "Make my version" works, then delete the old key. Deleting
the file or rewriting history does not make an exposed key safe.
