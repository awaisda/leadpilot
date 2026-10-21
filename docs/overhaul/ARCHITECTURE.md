# Architecture — as-is and to-be

## As-is (before this branch)

```text
public form/API ──► leads.service.create_lead ──► leads + jobs
                                                   │
                                          worker.claim_job
                                                   │
                          chain: ml_extractor (4 heads) → rules
                                                   │
                                    build_features (11 numeric features)
                                                   │
                                  SyntheticScorer (logistic regression)
                                                   │
                          lead_analyses + lead_scores + webhook outbox
                                                   │
                                          n8n (W1 alert, SLA, digest)
```

UI: Flask/Jinja + HTMX, top-bar navigation, one `app.css`, 26 inline
`style=` attributes silently blocked by `style-src 'self'`.

Data isolation: single tenant. `Lead.owner_id` is the only boundary. Public
intake uses the first admin as owner. Roles: `admin`, `user`.

## To-be (target)

```text
public /apply, /apply/<slug>, /api/leads (X-API-Key)
        │
        ▼
 intake (honeypot, limits, phone normalisation, dedup)
        │
        ▼
 unassigned pool ──► assignment engine (city_match → round_robin)
        │
        ▼
 worker ──► ensemble extractor (normalise → ML + cues + parsers)
        │            │
        │            └─ signals: cue overrides, grounded numbers, flags
        ▼
 points engine (transparent 0–100, caps, exact factors)
        │
        ├─ notifications (in-app, works with n8n off)
        └─ outbox → n8n workflows W1–W5
```

Search: FTS5 over name/city/phone digits/message/summary, optional
multilingual vector layer fused with reciprocal rank fusion. Until the
migration lands, the current branch uses indexed `LIKE` + normalised phone
matching, which fixes every reported miss.

UI: sidebar shell, tokens, light/dark, cards, table, drawer, native dialogs,
server-rendered SVG charts, no inline styles or scripts, self-hosted assets.

## Module table

| Module | Responsibility | Status on this branch |
|---|---|---|
| `leads/service.py` | intake, dedup, rate limits | dedup no longer leaks another owner's lead |
| `ai/normalize.py` | NFKC, digits, zero-width, case, repeat collapse | new |
| `ai/cues.py` | multilingual cue lexicon + negation + budget/contradiction | new |
| `ai/ensemble.py` | ML + cues + parsers, deterministic summary/action | new, default adapter |
| `ai/fallback.py` | rules extractor, city list, amount parsing | unchanged, still last |
| `scoring/engine.py` | transparent points scorer | new, default |
| `scoring/model.py` | legacy synthetic LR challenger | unchanged, opt-in via `SCORING_ENGINE=legacy` |
| `scoring/features.py` | 11 features, form precedence | unchanged |
| `web/routes.py` | UI, auth, admin, search/filter | search fixed, stack hack removed |
| `search.py` | optional embeddings/sqlite-vec | unchanged |
| `jobs/worker.py` | queue + analysis + outbox | unchanged |

## Deferred (see `FINAL_REPORT.md`)

Alembic revisions, tenant/organisation model, assignment engine, slug/API-key
intake, FTS5 virtual table, notifications, n8n workflow JSON, full design-system
rewrite, Playwright screenshots, retraining with real data.
