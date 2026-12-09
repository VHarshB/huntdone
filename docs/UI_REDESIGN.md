# HuntDone / Horizon UI release

## Scope

This release builds on `HuntDone_Consolidated_Source.zip`. It replaces the previous frontend, not the Python server. All API contracts, database behavior, job catalog, scheduling, Stripe gating and resume generation remain unchanged. It is not a new production-readiness certification.

## Design decisions

- Midnight #0B0B0C, warm ivory #F4F2EA, electric lime #C6F432. Derived translucent surfaces and neutral light diffusion only.
- One continuous dark visual environment rather than abrupt dark/light section breaks. Ivory is reserved for typography and paper. This supersedes the earlier light-workspace design decision in the master specification.
- Signature Horizon lighting: layered radial diffusion, fluted texture, slow breathing movement and a pointer-reactive highlight. The visual frame is original, CSS-generated, and uses the existing original HuntDone mark; no assets copied from the reference site. System font fallback is used instead of bundled or remote fonts.
- Large editorial hero, one large product preview, responsive navigation, clear one-time offer, compact process and price sections. The preview uses explicitly fictional data and actually lets the user select a role to see its example resume change.
- Workspace: top navigation, sprint progress, search and filters, employer initials, skill chips, readable score labels, prioritized resume and application actions. No new analytics or artificial status claims.
- Profile: responsive two-column form, native accessible single-control upload, source review and preferences; account controls remain accessible. Returning login selects Matches when a profile exists.
- Auth, reset/verification and PDF/revision dialogs use the same surfaces, focus styles and in-dialog feedback. Native PDF embedding still depends on the user's browser.
- Reduced motion disables continuous animations and pointer response. Hover feedback and keyboard focus have independent styling.

## Iterations and observed corrections

1. Inspected prior screenshots and frontend code: abrupt gradient boundary, flat preview, inconsistent beige workspace, oversized empty gaps and native form appearance.
2. Rebuilt and rendered the hero, frame, pricing, steps, dashboard and forms. Inspected desktop and mobile screenshots.
3. Broadened the light field toward both sides of the preview; brought more of the product into the first viewport; tightened dashboard spacing. Re-rendered and reviewed.
4. Fixed a tall-page background seam, missing mobile spacing in the preview heading, redundant upload controls, discovery button loading recovery and modal feedback. Retested the full app fixture.

## Local installation

For an existing working tree based on the consolidated release, apply the small `HuntDone_Horizon_UI_Update.zip` over the repository root after inspecting the diff. It contains only web/app.js, web/style.css, the new browser review script and this release note. It does not touch `.git`, `.env`, `.venv`, `var`, Python backend code or payment settings. The complete source ZIP is provided separately for a clean installation.

Run `./Start-HuntDone.ps1` on Windows (or the existing launcher) and open `http://127.0.0.1:8000`. Hard-refresh if needed. Use the fictional demo to review layout and behavior before testing with personal information.

## Verification

- Node JavaScript syntax check passed.
- Python suite: 34 passed, 1 skipped (real PostgreSQL integration not configured).
- Chromium expanded offline fixture: landing, preview selection, sign-in/sign-up, dashboard, application empty/history, profile, actual multipart upload, match search, actual API PDF bytes, revision dialog controls, discover and logout.
- Horizontal document overflow checks at 320, 390, 768, 1024 and 1440 px on landing, profile and matches. Reduced-motion and pointer light behavior checked. No page JavaScript errors in fixture.
- Actual Chromium screenshots captured using fictional data, not image-generated mockups. Direct localhost navigation was blocked by the environment, so the fixture injects exact frontend code and forwards API requests to the actual FastAPI TestClient. Native iframe PDF appearance, real browser cookie transport, live checkout and email, Safari/Firefox, a full accessibility audit and visual behavior on the user's own monitor remain unverified. These are not represented as passed.
