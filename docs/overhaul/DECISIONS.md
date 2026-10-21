# Decisions log

Each entry: context → decision → why. Newest first.

## D-011 — Replace the byte-identical base-template test with a shell test
**Context:** The landing-page WIP asserted that `base.html` renders byte-for-byte
identically to the old top-nav template. That makes any design-system change
impossible and protects the old CSP bug.
**Decision:** Replace it with a structural test: a child template must render
inside the app shell, with `color-scheme` and the self-hosted theme bootstrap.
**Why:** The new shell is intentional; the test should protect content rendering
and CSP-safety, not the old markup.

## D-010 — UI redesign deferred; backend quality first
**Context:** The brief asks for a full design-system rewrite in the same
delivery as migrations, routing, ML and search. The repository is a prototype
with 204 tests and no Playwright baseline.
**Decision:** Land the ML/engine, intake-isolation and search fixes first, with
acceptance tests, and explicitly mark the UI phase as not started.
**Why:** Shipping an unverified visual rewrite would break the existing
templates and the CSP guarantee. The pipeline fixes are independently valuable
and testable.

## D-009 — Search uses `LIKE` + normalised phone before FTS5
**Context:** FTS5 requires a migration, triggers and backfill. The reported
misses are phone formats and message text.
**Decision:** Add `Lead.message` search, E.164 normalisation and digit-suffix
matching now. Keep the FTS5 design in `ARCHITECTURE.md` for the next phase.
**Why:** Fixes every reported miss with no schema change and no data risk.

## D-008 — Cross-owner duplicate is acknowledged, never linked
**Context:** A global partial unique index makes phone dedup global. Returning
the existing `public_id` and appending an activity crossed the ownership boundary.
**Decision:** If the existing open lead belongs to another owner, return
`{"status": "received"}` without an id, and write no activity. Same-owner
duplicates keep the existing behaviour.
**Why:** Stops the leak immediately. Scoping the index per owner needs a
migration and is deferred.

## D-007 — Points engine is the default scorer
**Context:** The synthetic LR learned a synthetic formula, punished missing
urgency and ignored intent/system size.
**Decision:** `PointsEngine` is the default; `SyntheticScorer` remains available
with `SCORING_ENGINE=legacy` for comparison.
**Why:** Transparent, monotonic, testable, explainable, and passes the
acceptance table without pretending to be calibrated on real conversions.

## D-006 — Ensemble adapter is the default extractor
**Context:** The four ML heads ignored the existing rules cues, could not handle
ALL CAPS, missed Urdu property words and never emitted gibberish.
**Decision:** New `ensemble` adapter normalises text, obtains an ML proposal,
then applies strong cues and grounded numbers. `rules` remains the final
fallback. `EXTRACTOR_CHAIN=ensemble,rules`.
**Why:** Deterministic cues are high precision; ML handles unseen phrasing.
Every override is explainable.

## D-005 — Keep `Extraction` schema v1 for now
**Context:** The brief allows optional fields (`signals`, `confidence_scores`).
**Decision:** Do not add fields yet; existing stored analyses stay valid. The
ensemble computes signals internally but does not persist them.
**Why:** Avoids a migration and keeps the public contract stable until the
Alembic phase.

## D-004 — Landing page at `/` for anonymous users
**Context:** `index()` inspected the call stack to satisfy an old test that
expected a redirect.
**Decision:** Remove the hack; anonymous `/` renders the landing page and the
test now asserts 200.
**Why:** Production code must not know test names.

## D-003 — Accept `validation_error` and `model_unavailable` as provider kinds
**Context:** The ML adapter raised `ProviderError("validation_error")` while
`ERROR_KINDS` rejected it, producing an `AssertionError` and a misleading trail.
**Decision:** Add both kinds.
**Why:** The trail must read honestly.

## D-002 — Python 3.12 virtualenv via `uv`
**Context:** The machine only had 3.14 on PATH; the project targets 3.12.
**Decision:** Create `.venv` with `uv venv --python 3.12` and install core
dependencies (no `sentence-transformers`; `LEADPILOT_EMBEDDER=none`).
**Why:** Matches the project target and avoids heavy optional wheels.

## D-001 — Work on a copy in the workspace
**Context:** The working directory was empty; the repository was extracted under
the temp study folder with a `feature/landing-page` branch and uncommitted work.
**Decision:** Copy the full repo (including `.git` and data) to
`Default Project/leadpilot`, create `saas-overhaul`, and commit the landing-page
work as a baseline snapshot.
**Why:** Keeps the user's WIP and gives a durable workspace without touching the
original archive.
