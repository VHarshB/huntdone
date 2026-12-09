# Consolidated staging integration candidate

**[Open the live HuntDone frontend](https://huntdone.outgoingmallard7.chatgpt.site)**

Explore the landing page and interactive workspace preview with fictional matches. Account, resume upload, and payment features are available only through a separate backend deployment.

See [release status](docs/RELEASE_STATUS.md) and [production runbook](docs/PRODUCTION_RUNBOOK.md) for the new PostgreSQL, Stripe, scheduler, auth and AI paths. The original local prototype instructions below remain valid in default demo mode. Historical statements about unimplemented integrations below refer to the prior baseline, not the added staging paths. Live payments remain blocked by default; this is not a certified production launch.

# huntdone.

Your job search deserves an ending.

**Local, runnable catalog-foundation engineering prototype — not a paid production release.** The proposed product is $15 once, 15 days, up to 100 qualified opportunities, with individually prepared resumes. The application uses manual employer submission and explicit Mark applied / Dismiss / Undo actions. It is independent of the private CareerOS repository and contains no private career files or credentials.

## Start (Windows)

Requires Python 3.11–3.13 and internet access for the first dependency/browser installation. Extract the archive, open PowerShell in the extracted `huntdone` folder, run:

```powershell
.\Start-HuntDone.ps1
```

Open http://127.0.0.1:8000 and select **Try demo**. No accounts with external vendors, payment, or API key needed. The demo uses fictional job postings and a fictional candidate; no Apply link is present for fictional jobs. It creates a local account, queues three PDFs, and lets you browse, prepare more, preview/download, mark applied, dismiss, undo and export your application history. Local state lives in `var/` (excluded from source distribution). Closing/restarting does not delete it. Stop with Ctrl+C. If setup is interrupted, run the dependency and browser installation commands manually before retrying.

Manual setup:

```powershell
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m playwright install chromium
& .\.venv\Scripts\python.exe -m uvicorn huntdone.server:app --host 127.0.0.1 --port 8000
```

Linux/macOS: `./start.sh` or use the equivalent Python virtual environment commands. `HD_BROWSER_PATH` can point to an existing compatible Chromium binary. Linux may need Playwright's OS dependencies. The exact dependency versions are listed in requirements.txt; transitive packages are not fully locked.

## Test the workflow

1. Click Try demo. Wait for individual cards to show PDF ready; the rest of the site remains usable.
2. Click View PDF and Download PDF. The backend serves the actual one-page document with its human-readable filename.
3. Find more matches. New records accumulate and earlier decisions persist.
4. Mark applied, switch to Applications, export CSV and undo if needed.
5. Restart the server, refresh the browser and verify the same saved state.
6. Create a separate local account to upload a PDF/DOCX/TXT or paste a master resume, confirm extracted facts and set preferences. Free preview allows three matches and one generated PDF. In development mode only, a free demo sprint can be activated.

## Optional AI mode

By default the app selects and orders supported original facts without external AI calls. It does not claim to have AI-authored wording in that mode. The optional OpenAI Responses adapter selects the complete role-specific content and proposes conservative single-source bullet rewrites; it rejects unsupported IDs and optional rewrites with new metrics or vocabulary. The guard is mechanical, not a guarantee of semantic truth. Real model quality has not been evaluated. Do not enable AI with personal files without understanding provider data processing. Set environment variables before launching, not in source or Git:

```powershell
$env:HD_ENABLE_AI = '1'
$env:OPENAI_API_KEY = 'YOUR_KEY'
$env:HD_AI_MODEL = 'YOUR_AVAILABLE_STRUCTURED_OUTPUT_MODEL'
$env:HD_AI_DAILY_CALLS = '30'
.\Start-HuntDone.ps1
```

The API may incur charges. The local request cap is not a dollar-denominated budget. No actual provider call was made during development. Use `.env.example` as a reference; the launcher does not automatically source `.env`.

## Optional job catalog

Demo mode intentionally isolates fictional jobs. For local experiments with explicitly permitted real employer sources, set `HD_DEMO=0` and use a separate `HD_DATA` directory. Configure `HD_APPROVED_BOARDS` as a JSON array of operator-approved boards. Example shape (replace placeholders, do not use as actual board):

```json
[{"provider":"greenhouse","slug":"APPROVED_BOARD_SLUG","company":"Approved employer","country":"US"}]
```

Supported adapters: Greenhouse, Lever, Ashby. Run `python -m huntdone.ingest` using the virtualenv; then start the web app with the same environment. Live calls, actual source permission, broad coverage and job-level verification are untested. Board presence is not proof that an employer still accepts applications; listings are gated by a 24-hour catalog freshness window. The catalog-foundation release reads Lever requirements lists and paginated results, validates provider-specific direct posting URLs, derives job country from job-level evidence, and uses supported structured USD salary intervals. Unknown start dates and authorization remain unresolved; explicitly opt in to uncertain matches. Successful complete snapshots retire missing postings without deleting application history. Failed snapshots retain prior records. Stale or changed postings cannot silently reuse a ready PDF. Cross-provider identity, independent live application-page verification, broader compensation/timing extraction, and quota replacement remain open. Do not publicly deploy or sell matches until these are addressed.

## Architecture and decisions

- `web/`: original responsive HTML/CSS/JS, local SVG wordmark, cinematic neutral horizon, lime reflected glow and fluted animated layer. No borrowed logos or image assets. System/Georgia fallback fonts instead of bundled Geist/Instrument Serif. Motion respects `prefers-reduced-motion`.
- `huntdone/server.py`: FastAPI routes, local cookie sessions, origin checks, uploads, state, downloads, CSV, deletion.
- `huntdone/catalog.py`: normalized shared catalog, deterministic eligibility checks, ranking and source adapters.
- `huntdone/resume.py`: source text extraction, canonical fact IDs, optional AI, Chromium print HTML, PDF validation, local score and filenames.
- `huntdone/store.py`: SQLite WAL transactions, user-scoped state, task queue, reservation-like caps, version checks, retry recovery, application records.
- `huntdone/ingest.py`: operator-triggered board refresh.
- `tests/`: executable API/logic/PDF tests and restricted-environment browser fixture.
- `docs/MASTER_SPECIFICATION.md`: original agreed product requirements, including commercial architecture and acceptance gates.
- `docs/IMPLEMENTATION_STATUS.md`: actual scope and gaps.

The planned Next.js/Supabase architecture was not used in this build because npm/network access was blocked. FastAPI and SQLite enable a runnable, locally testable vertical slice using available tools. This is an intentional architectural deviation, not a claim the commercial spec has been fully implemented. It is not a hosted, internet-hardened multi-tenant service. Keep bound to localhost. A later production build needs deployed Postgres/Auth/Storage, isolated worker processes, rate limiting, production auth/security audit, scheduling, payments, approved data and human resume quality evaluations.

## Tests

```powershell
& .\.venv\Scripts\python.exe -m pytest -q
```

Browser fixture: `python -m tests.browser_check` (or `python tests/browser_check.py` with PYTHONPATH set to repo root). It injects the actual UI into Chromium and forwards API calls through the ASGI test client because direct browser navigation is restricted in the build environment. It verifies controls, not real cookie transport, network downloads or embedded PDF viewer behavior. A real browser smoke test on the local server is still required on Windows.

**No payment collection is implemented or enabled.** The $15 is a proposed offer only. No job placement promises, real employer submissions, email sending or external tracker integration. See implementation status for more detail.

See `docs/CATALOG_FOUNDATION.md` for the release scope, regression evidence and upgrade instructions.

## Horizon UI redesign

The marketing site and workspace now use a shared midnight/ivory/electric-lime visual language. The landing page uses a full-width diffused light field, fluted light texture, realistic shadows, a pointer-responsive highlight, and an interactive fictional product preview. Profile, matches, applications, auth and PDF dialogs share the same styling. No remote fonts or logos are required. See `docs/UI_REDESIGN.md` for the visual review, installation and verification boundary.

Run `python -m tests.visual_review visual-review` to capture the browser fixture. The output contains fictional data only. Do not commit screenshot or runtime artifacts.
