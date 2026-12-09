# Implementation status / release gates

## Implemented and local-tested

- Original animated landing page, large product frame, neutral gradient, accessible basic navigation and reduced-motion CSS.
- Local signup/login/logout; profile upload/paste and preference editing; deterministic section extraction.
- Fictional demo with separate local sessions; preview cap; demo 15-day entitlement and cumulative daily capacity.
- Persistent match library and application status; find more without losing prior decisions; explicit dismissal/undo; private PDF endpoint and CSV export; account deletion.
- Shared job catalog, deterministic eligibility checks, source skill ranking, approved-board adapter code. External adapters not live-tested.
- Durable SQLite task rows, concurrent discovery deduplication, per-task lease/recovery, version checks, individual errors and retained previous PDF on failed revision.
- Source selection; optional structured AI selection/rewrites guarded by canonical fact IDs; no live model eval.
- Actual Chromium one-page PDFs, searchable text checks, geometry bounds, manifest hashes, human filenames and separate fit/resume scores. Full semantic, typography and overlap evaluation remain open.

## Deliberately unimplemented / partial (release blockers)

- Original Next.js + Supabase stack, hosted production deployment, isolated worker service, migrations/RLS/cloud storage and managed auth.
- Stripe Checkout, signed webhook fulfillment, tax/refund/shortfall policy, real payment entitlements and immutable reserve/commit/release ledger. Demo cap counts admitted matches, not a production credit ledger.
- Scheduled daily ingestion/delivery/digests, closed-posting replacements, paid renewal/sprint history, job-level live verification and robust multi-provider deduplication, commercial feed licenses.
- Rich semantic matching, broad job source coverage, reliable salary/timing/visa extraction, human-labeled eval dataset and calibrated scores.
- Full unconstrained AI authoring with independently evaluated factual equivalence and multi-step correction; local adapter favors source content and conservative rewrites. No claim of quality parity with a human resume expert.
- Formal privacy/security audit, upload parser isolation, email verification/reset, abuse protection, retention/backup policies, monitoring, dollar budgets, full accessibility audit and browser/Windows end-to-end validation.
- Self-hosted Geist/Instrument Serif fonts, animated live product preview: current landing product preview is a clearly fictional HTML illustration rather than a live dashboard embed.

## Test boundary

Local API tests and actual Chromium-generated sample PDFs were run. UI tests use a fixture forwarding browser requests to the ASGI API, because normal Chromium navigation to localhost and test domains is blocked. No API keys, personal resume, Google data, Stripe accounts or live employer connections were used. Exact Python requirements are recorded, but no fresh network dependency installation or Windows launcher test was possible. Do not market the product as production-ready or accept payment before closing these gates and the master spec's human-reviewed quality/commercial gates.

## Catalog foundation update

Provider parsing, location evidence, structured salary periods, bounded Lever pagination, conservative authorization conditions, board snapshot reconciliation and evidence-bound PDF readiness have been improved. The automated tests use mocked provider responses; no real source permissions or live provider behavior have been established. Full production launch remains blocked. See CATALOG_FOUNDATION.md.

## Horizon frontend update

Rebuilt the entire existing frontend with a shared dark visual system. Original mark and approved three brand colors retained. Landing preview has working local fictional role selection; it is not a live embed. Browser fixture tests responsive layout, dialogs, multipart upload, job/PDF actions, reduced-motion and pointer-reactive lighting. No production integration has been changed. See UI_REDESIGN.md.
