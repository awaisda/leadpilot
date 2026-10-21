# Progress log

## 2026-10-21 — Phase 0 + core Phase 2/3

### Phase 0 — recon and baseline
- [x] Copied repo, created `saas-overhaul`, committed landing-page WIP.
- [x] Python 3.12 venv; `ruff` and `pytest` run.
- [x] `scripts/probe_quality.py` reproduces all 16 acceptance inputs.
- [x] `docs/overhaul/BASELINE_QUALITY.md` saved with before table.
- [x] `docs/overhaul/ARCHITECTURE.md` written.
- [ ] Before screenshots (Playwright not installed; no browser baseline).
- [ ] 5,000-lead performance fixture.

### Phase 1 — data model / roles / routing
- [x] `ProviderError` kinds fixed.
- [x] Call-stack test hack removed; test updated.
- [x] Cross-owner duplicate response no longer leaks a `public_id` or writes an activity.
- [x] Full-phone and message search fixed.
- [ ] Alembic baseline and new columns.
- [ ] Unassigned pool, assignment engine, slug/API-key intake, reassign UI.
- [ ] Lost reason / deal value, bulk actions, CSV export.
- [ ] Public signup approval.

### Phase 2 — ML / AI
- [x] Normalisation layer (NFKC, digits, zero-width, letter-only repeat collapse).
- [x] Multilingual cue layer with negation, support, property, budget and gibberish.
- [x] Ensemble extractor (`ensemble`) as default.
- [x] Transparent points engine as default scorer.
- [x] 16/16 acceptance cases pass.
- [x] Property tests for monotonicity and missing ≠ low.
- [ ] Honest eval harness (`eval-pipeline`) with bootstrap CIs and per-language report.
- [ ] Retraining, calibration, model card, `realistic.jsonl`.
- [ ] Soft-flag binary heads; injection threshold tuning.
- [ ] LLM second opinion (config-gated).

### Phase 3 — list / search
- [x] Message text search, Urdu text, full phone in any format.
- [x] Added filters: source, owner, score range, intent/urgency/property (JSON), sort, page size.
- [ ] FTS5 virtual table and triggers.
- [ ] Saved views, filter chips UI, HTMX partials, CSV export.
- [ ] 5k-lead performance check.

### Phase 4 – UI / design system
- [x] App shell: sidebar, icon rail, off-canvas mobile drawer, topbar, global search.
- [x] Design tokens, light/dark theme, self-hosted pre-paint theme bootstrap.
- [x] Removed all 26 inline `style=` attributes; CSP regression test for every page.
- [x] Responsive checks at 1440 / 1024 / 768 / 500 px; local screenshots.
- [x] 403 page and chat/auth pages migrated to tokens.
- [ ] Full page rewrite (Pipeline, Model, Chat audit) and native `<dialog>` drawers.
- [ ] Charts (server SVG), skeletons, toasts, empty states, saved views.
- [ ] Self-hosted Inter/Nastaliq WOFF2.

### Phase 5–6
- [ ] Notifications, n8n workflows, doctor.
- [ ] Playwright/a11y/Lighthouse, real-data evaluation and final QA.

## Test status
`pytest -q` with `LEADPILOT_EMBEDDER=none`: **231 passed, 0 failed**.
`ruff check` on changed files: clean. Repo-wide ruff still reports pre-existing
import-order issues from the newer ruff version (173 at baseline).
