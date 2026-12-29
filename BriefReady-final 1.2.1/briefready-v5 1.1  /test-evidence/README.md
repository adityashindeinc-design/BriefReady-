# BriefReady verification evidence

Evidence collected on 2026-12-29. No API keys, cookies, or authorization headers are stored here.

## Completed locally

- `client-message-cases.json` and `client-message-results.json` describe and record 29 client-message regressions. All 29 passed against the deterministic analyzer and rule-based brief output.
- `input-pdfs/` contains three synthetic, three-page QA PDFs. They are fixtures, not published research or real-world evidence.
- `hindi-pdf-verification.pdf` and `screenshots/hindi-pdf-page1.png` show a locally generated Hindi-English PDF with ₹ rendered visibly.
- The six local test modules passed: `test_client_requirements`, `test_app`, `test_research`, `test_features`, `test_security`, and `test_languages`.
- `screenshots/fly-homepage.png` is a screenshot of the currently deployed public UI, not a generated AI result.
- Public `/healthz` and `/readyz` returned `{"ok":true}`. This does not prove that the configured Fly volume survives a machine restart.

## Not completed

- No Gemini API request was made, so no research response, PDF-generated response, or Make My Version output is represented as successful evidence.
- Live Gemini tests require a valid key configured through Fly Secrets. The key pasted into chat is exposed; revoke it and configure a newly rotated key before running the live test script.
- Fly CLI access was unavailable. The checked-in manifest maps `DB_PATH=/data/briefready.db` to `/data`, but the live volume attachment, runtime secrets, and restart persistence could not be queried.
- No screenshot of a successful Gemini output is included because no such output was generated.

After setting a rotated key as a Fly secret, run the opt-in nine-request test with:

```bash
RUN_LIVE_GEMINI_TESTS=YES BRIEFREADY_LIVE_URL=https://briefreadyfinal.fly.dev \
  .venv/bin/python -m tests.live_gemini_e2e
```

The script saves live responses and per-page source checks under `live-gemini/`; topic-only factual review remains a human verification task.
