# Catalog foundation release

This is the complete local source tree for the first production-foundation increment, based on the original HuntDone V1 archive corresponding to the reported initial GitHub baseline `dc5e1e81db89bc9da82b7e44c3b4dbbe797c5c37`. It is not a completed commercial release. The GitHub branch from the previous session is not required. No GitHub mutations were performed while preparing this archive.

## Changes

- Lever: bounded pagination with duplicate identity detection, preserve separate requirements and additional description sections.
- Greenhouse: direct job link and snapshot total checks; skip entries identified as non-job posts.
- Ashby: listed-only admission, job-level address, structured compensation, stable identity from direct posting URL when no ID is supplied.
- Validate exact supported ATS host and posting path; remove tracking query strings on those supported URLs. Custom career domains are deliberately not admitted by these adapters.
- Use job-level location evidence, not the employer's home country. Fully remote preference requires explicit Remote evidence for real jobs, not a hybrid listing. Multi-location and ambiguous location coverage remains limited.
- Compare structured USD salary only for the correct hourly/annual period. Missing or mixed pay evidence remains unknown.
- Explicit CPT/OPT restrictions exclude affected temporary-authorization profiles. Sponsorship restrictions are a distinct unresolved condition; permission to work now is not identical to future sponsorship. Citizenship/clearance restrictions need appropriate confirmation.
- Only reconcile a board after successful complete retrieval. Missing listings become unavailable; applied history persists. HTTP errors and malformed snapshots do not retire the board.
- Invalidate stale matches on profile or posting changes, including unprepared matches. Recheck freshness at preparation start and commit. Changed evidence cannot cause an old PDF to be mislabeled as ready after a failed generation. Retain same-evidence PDFs when a revision fails. Older PDF files may remain on local disk until deletion; stale pointers are cleared on new-evidence preparation.
- Blank approved-board config means no sources. Duplicate or malformed configurations fail explicitly.

## Upgrade existing Windows checkout

Stop the local server. From the existing HuntDone repo root, first check `git status --short`. Commit or back up unrelated edits before updating. Extract the full archive into a separate staging directory. Copy only the changed source and documentation listed below into the existing checkout. Keep the existing .gitignore (the owner expanded it after V1), .git, .venv, var, local environment values and any local settings. For a fresh installation, extract the archive normally and follow README.md.

Changed paths to overlay:

- `huntdone/catalog.py`
- `huntdone/source_policy.py` (new)
- `huntdone/ingest.py`
- `huntdone/store.py`
- `tests/test_catalog.py` (new)
- `README.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/CATALOG_FOUNDATION.md` (new)
- `docs/TEST_RESULTS.txt`

The full tree also contains an expanded baseline .gitignore for fresh installs; merge those rules manually if needed, rather than overwriting the owner's existing ignore rules.

## Verification and source references

- 22 pytest cases passed in the local environment (11 original plus 11 catalog/lifecycle regressions).
- Chromium browser fixture passed against the actual ASGI API. This uses request interception, not a real hosted browser connection. No live employer calls, model calls, payments or job applications were made.
- Official source documentation reviewed: https://github.com/lever/postings-api ; https://developers.ashbyhq.com/docs/public-job-posting-api ; https://developers.greenhouse.io/job-board.html . Public documentation is not blanket commercial redistribution authorization.
- The visual frontend files are unchanged from the V1 archive. No private resumes, database, secrets, generated PDFs, browser binaries or dependency installations are included.

## Remaining commercial gates

Production auth/database/storage, isolated worker and scheduler, payment and entitlement ledger, refunds, replacement accounting, cross-provider deduplication, verified live coverage and commercial permissions, human-reviewed resume and matching evaluations, security and privacy audit, actual Windows smoke test, staging and deployment. No $15 payment collection is implemented or enabled. A passing local suite does not establish readiness for a paid public launch.
