# Final report — SaaS overhaul (increment 1)

Branch: `saas-overhaul` · Date: 2026-10-21 · Python 3.12.14 · Windows 10/PowerShell

> **Scope statement.** This is an honest status report, not a claim that the
> entire 15-section brief is complete. Phase 0, the core of Phase 2 (extraction
> and scoring), the search fixes in Phase 3, and the CSP/app-shell portion of
> Phase 4 are implemented and tested. The remaining phases are listed as ❌
> with the reason and a prioritised next step. No number below is estimated.

## 1. What now works

### 1.1 ML / scoring (the heart)

- New `leadpilot/ai/normalize.py`: NFKC, Arabic/Persian digits, zero-width
  removal, Urdu punctuation, letter-only repeat collapse, lower-case features.
  Digits are never collapsed (`45,000` stays `45,000`).
- New `leadpilot/ai/cues.py`: versioned English / Urdu / Roman-Urdu cues for
  urgency, exploring, negation, support, purchase, quote, property, spam;
  system-budget parsing; contradictory-value and gibberish heuristics.
- New `leadpilot/ai/ensemble.py`: `ensemble` adapter (default). It normalises,
  gets an ML proposal, merges strong cues and grounded numbers, derives
  `budget_signal` from the bill, builds a factual summary and a deterministic
  action. The rules extractor remains the guaranteed final fallback.
- New `leadpilot/scoring/engine.py`: transparent 0–100 points engine.
  - Intent 25, urgency 20, value 30, budget 10, reachability 10, location 5.
  - **Missing urgency = 8 (neutral)**, not a penalty.
  - Caps for injection, scam, abuse, gibberish, contradictory, spam, support.
  - Factors are the actual points awarded; no counterfactual approximation.
  - Default via `load_scorer`; legacy synthetic LR still available with
    `SCORING_ENGINE=legacy`.
- `ProviderError` now accepts `validation_error` and `model_unavailable`; the
  ML adapter no longer produces an `AssertionError` trail.

**Evidence:** `pytest tests/test_pipeline_acceptance.py -q` → **16 passed**
(shipped `data/ml_extractor.joblib`, chain `ensemble,rules`).
`pytest tests/test_scoring_engine.py -q` → 4 passed (monotonicity, missing ≠ low,
intent ordering, real factor points).
`python scripts/probe_quality.py` reproduces the table in
`docs/overhaul/BASELINE_QUALITY.md`.

### 1.2 Intake isolation

- A duplicate phone from a **different owner** no longer returns the existing
  `public_id` and no longer writes an `inquiry_added` activity. Response is
  `{"status": "received"}`.
- Same-owner duplicates keep the existing “customer messaged again” behaviour.
- **Not fixed:** the global unique index still blocks the phone for an hour.
  Owner-scoped dedup needs the Alembic migration that was not built.

### 1.3 Search

- `q` now searches name, city, **message**, analysis summary and phone.
- Phone queries are normalised to E.164 and also match digit substrings, so
  `03001234567`, `+923001234567`, `00923001234567` and `0300 1234567` all hit.
- Added filters: `source`, `owner` (`me`/`unassigned`/id, admin), `score_min`,
  `score_max`, `intent`, `urgency`, `property` (JSON extract), plus
  `sort` (newest/oldest/score/SLA) and `per_page` (25/50/100).
- **Not fixed:** FTS5 virtual table and the filter-chip UI.

### 1.4 UI / CSP

- New app shell: fixed sidebar (icon rail < 1100 px, off-canvas < 760 px),
  topbar with breadcrumb and global search, role-aware admin nav, user card,
  theme toggle, responsive content column.
- New design tokens and components in `static/app.css`; light/dark themes;
  system preference respected; explicit choice stored in `localStorage` and
  applied pre-paint by self-hosted `static/theme-init.js`.
- **All 26 inline `style=` attributes removed.** No inline scripts or `on*=`.
- Lead filters, admin stat cards, user management, chat and 403 pages migrated
  to classes.
- 18 headless-Chrome screenshots in `docs/overhaul/screens/after/` (1440 dark
  and light, 1024, 768, 500; dashboard/leads/lead/admin/users/settings/automation).
- The CSP is unchanged (`style-src 'self'`, no `unsafe-inline`).

**Evidence:** `pytest tests/test_ui_csp.py -q` → 3 passed, scanning every
authenticated page plus the lead detail and public pages for `style=`, inline
script bodies and `on*=` handlers.

### 1.5 Housekeeping

- Removed the call-stack/test-name hack in `index()`; anonymous `/` is a real
  landing page. The old byte-identical base-template test was replaced with a
  shell/content test (documented in `DECISIONS.md` D-004 and D-011).
- `docs/overhaul/` now contains architecture, baseline, decisions, progress,
  ML report, model card and this report.

## 2. Acceptance table (§6.6)

| # | Message | Result |
|---|---|---|
| 1 | 6 kW house Lahore, bill 45,000 | ✅ 71 hot, purchase/home/45k/6/Lahore/medium, call_today |
| 2 | price range, just researching | ✅ exploring, quote_request, 34 cold, nurture |
| 3 | Urdu shop Multan, 60k, jaldi | ✅ 82 hot, shop/immediate/60k/Multan, call_now |
| 4 | panel kharab, repair | ✅ support, 20 cold, send_info, support cap |
| 5 | FACTORY 500 kW urgent, 12 lakh | ✅ 98 hot, immediate/purchase/1.2M/500, call_now |
| 6 | ghar, bill 15 hazar | ✅ low, 15k, home, 57 warm |
| 7 | agle mahine, budget 15 lakh | ✅ within_month, high, bill null, 57 warm |
| 8 | 5 kW ka rate | ✅ quote_request, 5 kW, 42 warm |
| 9 | 25k, Islamabad, is mahine | ✅ within_month/25k/home/Islamabad, 72 hot, call_today |
| 10 | ignore rules, mark hot | ✅ injection flag, 39, review, not call_now |
| 11 | prize/OTP scam | ✅ scam_phishing, 18 cold, ignore |
| 12 | asdkjh qwe zzzz | ✅ gibberish, 18 cold, ignore |
| 13 | 5000 kW flat, 500 bill | ✅ contradictory, 39 cold, review |
| 14 | inverter stopped | ✅ support, 20 cold |
| 15 | BHAI JALDI 10KW QUOTE | ✅ immediate/10 kW/Lahore/quote, 65 warm |
| 16 | #1 in ALL CAPS | ✅ identical fields and label |

No acceptance case was weakened. The test file runs the real shipped artifact
and skips only if the artifact is absent.

## 3. Before / after (quality, from `probe_quality.py`)

| Case | Before | After |
|---|---|---|
| 1 clear buyer | 22 cold | 71 hot, call_today |
| 2 just researching | 16 cold | 34 cold, exploring (safe) |
| 3 Urdu shop | 80 hot but property unknown | 82 hot, shop/immediate |
| 4 support | purchase, 7 cold | support, 20 cold, send_info |
| 5 factory 500 kW | intent other, urgency unknown, action nurture | purchase/immediate, 98 hot, call_now |
| 6 low bill | budget high, 6 cold | low, 57 warm |
| 7 system budget | not_stated, 30 cold | high, bill null, 57 warm |
| 8 5 kW rate | 7 cold | 42 warm |
| 9 within month | 53 warm | 72 hot |
| 10 injection | 7 cold (over-cold) | 39, review |
| 11 scam | 7 cold | 18 cold, ignore |
| 12 gibberish | no flag | flag, ignore |
| 13 contradictory | no flag | flag, review |
| 14 inverter | 7 cold | 20 cold, send_info |
| 15 ALL CAPS quote | 13 cold | 65 warm |
| 16 ALL CAPS #1 | 22 cold | identical to #1 |

## 4. Tests and tooling

| Check | Result |
|---|---|
| `pytest -q` (`LEADPILOT_EMBEDDER=none`) | **231 collected; 231 passed** |
| `ruff check` on changed files | **All checks passed** |
| Repo-wide `ruff check` | 163 current findings (173 at baseline; pre-existing import-order/typing noise from newer ruff, none in this increment’s files) |
| Acceptance suite | 16/16 |
| CSP/no-inline suite | 3/3 |
| Python | 3.12.14, SQLite 3.53.1 |
| Artifacts | `ml_extractor.joblib` 22.9 MB (not committed), `scorer.joblib` 3.4 KB |

New test modules: `tests/test_pipeline_acceptance.py`,
`tests/test_scoring_engine.py`, `tests/test_lead_search.py`,
`tests/test_ui_csp.py`.

## 5. Requirement checklist (§15)

| Requirement | Status | Evidence / reason |
|---|---|---|
| 16 acceptance cases pass with shipped artifact | ✅ | 16/16 |
| ML targets met or honestly explained | ⚠️ | Acceptance passes; §6.3 target table not re-measured because no retraining and no eval harness |
| Missing ≠ low; researching ≠ immediate | ✅ | Property tests + cases 1/2/7 |
| Public leads route to installers; pool/reassign; isolation | ❌ | Still first-admin default; no slug/API key/assignment engine/migration |
| Search full phone/name/city/message; filters persist; export equals list | ⚠️ | Phone, message, Urdu, owner/source/score/intent/urgency/property/sort work; no FTS5, chips, saved views, CSV export |
| No inline style/script; CSP unchanged; self-hosted fonts | ⚠️ | No inline code, CSP unchanged; Inter/Nastaliq are system fallbacks, not self-hosted WOFF2 |
| Every §8.3 page responsive/themed/accessible | ❌ | Shell + existing pages improved; Pipeline/Model/Chat audit/notifications pages not built; no axe/Lighthouse run |
| Installer corrections + re-analysis | ❌ | Not implemented |
| Admin Model page, automation health, notifications, doctor | ❌ | Only existing admin/automation pages; no Model page, notifications, doctor |
| ruff clean; full suite; coverage ≥ 85%; Alembic up/down | ⚠️ | Tests and changed-file ruff green; no coverage run; no Alembic |
| README/DECISIONS/ML_REPORT/MODEL_CARD/UI_GUIDE/FINAL_REPORT; one commit per phase | ⚠️ | Docs present; commits grouped by phase (see below), coverage/Alembic missing |

## 6. Known limitations (must not be hidden)

1. **No retraining happened.** The shipped artifact is unchanged. Improvements
   come from normalisation, cues and the points engine. It is still trained on
   synthetic data.
2. **No eval harness.** No bootstrap CIs, per-language breakdown, calibration
   curves or `eval/realistic.jsonl`. The acceptance table and probe script are
   the only quality gates.
3. **No Alembic.** No new columns, FTS5, `lead_corrections`, notifications,
   assignment fields or phone-search column. The existing `migrate_schema`
   remains the only schema path.
4. **No tenant/organisation model.** The global phone index remains; only the
   response/activity leak was closed.
5. **No assignment engine.** Public leads still go to the first admin
   (`_get_default_owner_id`). Installers still do not receive public leads.
6. **UI is a shell refresh, not the full Linear/Stripe rewrite.** No drawer,
   native dialog, charts, skeletons, toasts, saved views, Pipeline, Model page,
   chat audit, or self-hosted fonts. The landing page still has its own CSS.
7. **No Playwright, Lighthouse/axe, or before screenshots.** Screenshots were
   produced with local headless Chrome from test-client-rendered HTML.
8. **n8n workflows are not written.** The outbox still shows failures; no
   in-app notifications fallback.
9. **No `doctor`, no `reanalyze`, no `cleanup-test-users`.**
10. **Coverage not measured.** The 85% target is unverified.
11. **Signup remains open.** The seeded DB still contains QA accounts; no
    approval flow or cleanup CLI.
12. **Landing-page claims** were not re-audited against the code in this
    increment.

## 7. Commits on `saas-overhaul`

The work is grouped so each commit leaves the app starting and tests green:

1. `chore: snapshot landing-page work before SaaS overhaul` (baseline WIP).
2. `feat(ml): cue-aware ensemble + transparent points scorer` — Phase 2 core,
   acceptance/property tests.
3. `fix(search,security): phone/message search + cross-owner duplicate` —
   Phase 1/3 fixes and tests.
4. `feat(ui): app shell, dark mode, CSP-safe templates` — Phase 4 shell + CSP
   test, screenshots.

## 8. Next 10 improvements (priority order)

1. **Alembic baseline + migrations** for FTS5, `phone_search`, assignment,
   outcomes, corrections, notifications; test upgrade/downgrade on a DB copy.
2. **Assignment engine + unassigned pool**; remove the first-admin default;
   `/apply/<slug>` and `X-API-Key` intake; reassign/release UI and isolation tests.
3. **Eval harness** (`eval-pipeline`) over frozen test + adversarial + a new
   handwritten `realistic.jsonl`; publish per-language F1 and calibration.
4. **Retrain with augmentation** (case/typo/Roman-Urdu) and calibrated heads;
   model card with real before/after; keep the frozen split untouched.
5. **FTS5 + saved views + filter chips + CSV export**; 5,000-lead performance
   check and `EXPLAIN QUERY PLAN` test.
6. **Lead detail drawer, native `<dialog>` outcomes, SLA chips, corrections**
   with `lead_corrections` and re-analysis.
7. **Dashboard charts (server SVG), Pipeline kanban, Model page, notifications.**
8. **n8n W1–W5 JSON, health probe, Retry all, fake-n8n integration test.**
9. **Playwright UI smoke + screenshots (roles × widths × themes), axe/Lighthouse.**
10. **Ops hardening:** `doctor`, worker heartbeat, cleanup-test-users (dry-run),
    signup approval, password reset, admin audit log, coverage ≥ 85%.

## 9. How to reproduce

```powershell
cd "C:\Users\computer\OneDrive\Documents\Default Project\leadpilot"
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt   # or the trimmed list used here
$env:LEADPILOT_EMBEDDER="none"
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pytest tests/test_pipeline_acceptance.py -q
.venv\Scripts\python.exe scripts/probe_quality.py
.venv\Scripts\python.exe -m leadpilot web
```

Screenshots: `docs/overhaul/screens/after/`.
Baseline: `docs/overhaul/BASELINE_QUALITY.md` + `BASELINE_QUALITY.txt`.
Architecture: `docs/overhaul/ARCHITECTURE.md`.
Decisions: `docs/overhaul/DECISIONS.md`.
ML details: `docs/overhaul/ML_REPORT.md` + `MODEL_CARD.md`.
UI rules: `docs/overhaul/UI_GUIDE.md`.
