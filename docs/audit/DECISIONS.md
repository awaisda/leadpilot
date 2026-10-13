# LeadPilot Hardening Decisions (Phase 0+)

This document tracks decisions made during the hardening initiative on branch `hardening/phase-0` and subsequent phases.
The original pre-hardening decisions document remains untouched at `docs/DECISIONS.md`.

---

## Phase 0 Decisions

### 1. Decision Log Location and Separation
- **Context:** An existing `docs/DECISIONS.md` already documented pre-hardening architecture and deviations from initial plans.
- **Decision:** Do NOT modify `docs/DECISIONS.md`. All hardening phase decisions are tracked in this new document (`docs/audit/DECISIONS.md`), keeping historical context intact.

### 2. Baseline Test Preservation (Zero Code Fixes in Phase 0)
- **Context:** Running the untouched test suite against the target schema revealed 7 failures in `tests/test_search.py` due to `leads.phone_e164` NOT NULL constraints and vector embedder lifecycle in test helpers.
- **Decision:** In strict accordance with Phase 0 rules, no application code (`leadpilot/`) or existing test code (`tests/`) is modified in Phase 0. The baseline is recorded red as found. All fixes and regression tests are deferred to Phase 1.

### 3. Regression Test Authoring Deferred to Phase 1
- **Context:** Initial Phase 0 proposals suggested creating a standalone `tests/test_regressions.py`.
- **Decision:** `tests/test_regressions.py` is removed from Phase 0 scope. Each regression test will be authored together with its corresponding fix during Phase 1 to maintain atomic, test-driven validation.

### 4. Dependency & Environment Management
- **Context:** Running `uv run` or editable installs (`uv pip install -e .`) generates untracked `uv.lock` or `.egg-info` artifacts and can alter dependency resolution.
- **Decision:** Do not use `uv run`, `uv sync`, `uv lock`, or `uv pip install -e .`. The environment is provisioned with `uv pip install -r requirements.txt pytest-cov`, and tests/scripts are executed directly via `.venv\Scripts\python.exe`.

### 5. Database Snapshotting & Integrity Verification
- **Context:** Before applying migrations or schema alterations in subsequent phases, an exact, verified snapshot of the active database must be preserved.
- **Decision:** Created `scripts/snapshot_db.py` using SQLite's Online Backup API (`sqlite3.Connection.backup()`) and validated with `PRAGMA integrity_check;`. Backups are stored in `data/backups/pre-hardening-<UTC>.db`.

### 6. Ignore Rules & Git Cleanliness
- **Context:** Test runs generate `.coverage`, `htmlcov/`, and possible package build artifacts.
- **Decision:** Updated `.gitignore` to explicitly ignore `.coverage`, `htmlcov/`, and `*.egg-info/`. `data/backups/` was already present in `.gitignore`.

### 7. `answer_question()` Localhost Guard Audit
- **Context:** `CustomHttpExtractor` in `leadpilot/ai/adapters/custom_http.py` enforces a strict localhost check (`host in {"127.0.0.1", "localhost", "::1"}`). Question arose whether `answer_question()` in `leadpilot/web/routes.py` also enforces this localhost guard.
- **Decision / Audit Result:** Today, `answer_question()` in `web/routes.py` does **NOT** enforce the localhost-only guard. It only checks if `url in _DEFAULT_URLS` when `model` is empty, and otherwise passes `url` directly to `httpx.post(url, ...)`. Any remote URL is accepted without validation.

### 8. `/chat` AI Provider Support Audit
- **Context:** Verification of whether the `/chat` Ask AI endpoint supports Anthropic (`ANTHROPIC_*`) configuration.
- **Decision / Audit Result:** Today, `/chat` in `web/routes.py` has **NO** Anthropic path. It routes exclusively through `answer_question()`, which only handles `dialect == "ollama"` and `dialect in ("openai", "openai_compatible")` via `CUSTOM_HTTP_*`. The Anthropic adapter is only wired for lead extraction chains, not for `/chat`.

---

## Phase 1 Decisions

### 9. Chat Local-Only Guard and Model Configuration Enforcement (Task 1.5 Addendum)
- **Context:** `answer_question()` previously lacked a localhost guard and allowed outbound HTTP requests to arbitrary hosts if a URL was provided. Furthermore, an empty model only triggered an unconfigured warning if the URL matched default Ollama URLs.
- **Decision:**
  - Chat is local-only by design; external/cloud LLMs for chat are deliberately unsupported because lead text contains customer PII.
  - Extracted shared helper `is_localhost(url)` into `leadpilot/security.py` and reused across `CustomHttpExtractor` and `answer_question()`.
  - Enforced that if `model` is empty, `answer_question()` returns ("No AI model is configured...", False) regardless of URL.
  - Enforced that if `url` is not localhost, `answer_question()` refuses outbound requests and returns ("AI endpoint must be localhost", False) without raising a 500.
  - Do NOT add an Anthropic path to chat.

### 10. Spam Routing & derive_action Guard (Task 1.3)
- **Context:** The ML extractor previously overrode rules-detected spam intent to `intent = "other"`. The ML classifier heads were trained on solar inquiry categories and cannot output a distinct `spam` label.
- **Decision:**
  - Preserved rules-detected `intent = "spam"` in `ml_extractor.py` without retraining the ML model, as the ML head cannot output spam.
  - Implemented `derive_action()` as a guard layer at the end of `run_chain` (routing spam, abusive, scam_phishing, gibberish to `ignore`, and downgrading `injection_attempt` from `call_now` to `call_today`).
  - Stored original model suggestion in `trail` as `model_suggested_action`.
  - In worker post-scoring, downgraded cold leads with `call_now` or `call_today` to `nurture` while preserving `ignore`.

### 11. RedFlag Literal Extension & Adapter Flag Filtering (Task 1.1)
- **Context:** The ML extractor trained heads emit `scam_phishing`, but `RedFlag` schema previously lacked the literal, causing schema validation failures when the ML extractor detected phishing leads.
- **Decision:**
  - Added `"scam_phishing"` to `RedFlag` literal union in `leadpilot/schemas.py`.
  - Filtered output red flags in `leadpilot/ai/adapters/ml_extractor_adapter.py` against `get_args(RedFlag)` to guard against unexpected labels.

### 12. Multiple Score Caps Recording & Lowest-Cap Enforcement (Task 1.2)
- **Context:** When multiple cap conditions triggered (e.g. injection attempt, spam intent, red flags), the scorer only recorded the first matched cap or overrode earlier caps without recording all applied limits.
- **Decision:**
  - Updated `score_lead()` in `leadpilot/scoring/model.py` to evaluate all cap rules and enforce the minimum ceiling among all applicable caps.
  - Stored `caps: list[str]` on `ScoreResult` and persisted in `LeadScore.features["caps"]`.
  - Updated web lead template to render all applied score caps gracefully from `features["caps"]`.

### 13. Case-Insensitive City Matching & Hybrid Fallback Resolution (Task 1.4)
- **Context:** Differences in casing between model output (e.g. "Lahore") and rules output ("lahore") caused false disagreement flags during `_hybrid()` merging.
- **Decision:**
  - Normalized city comparison to case-insensitive trimming in `_hybrid()` in `leadpilot/ai/chain.py`.
  - Maintained 10% numeric tolerance for `monthly_bill_pkr` and `system_size_kw`.
  - Adopted meaningful model values when rules extraction returns `None`.

### 14. Shared Local Chat Client & Custom HTTP API Key Forwarding (Task 1.5)
- **Context:** `CustomHttpExtractor` and `answer_question()` duplicated HTTP request construction and configuration handling. Additionally, custom HTTP endpoints requiring authorization bearer tokens had no explicit header forwarding.
- **Decision:**
  - Extracted shared HTTP client logic and environment configuration handling.
  - Supported `CUSTOM_HTTP_API_KEY` header forwarding (`Authorization: Bearer <token>`) when configured.

### 15. End-to-End Worker Phishing Triage Validation (Task 1.6)
- **Context:** Need automated regression assurance that phishing leads triaged end-to-end through `Worker` and `MLExtractorAdapter` receive appropriate cold scoring, ignore actions, and `needs_review` flags.
- **Decision:**
  - Added `test_worker_triage_phishing_lead_end_to_end` in `tests/test_worker.py` validating the full pipeline from intake through extraction, scoring caps, and status updates.

### 16. Numeric-Only Grounding Restriction
- **Context:** Entity grounding in `apply_grounding()` was previously extended to check city and property type, which led to dropping valid ML model predictions when phrasings or casing differed from heuristic keywords.
- **Decision:**
  - Restricted `apply_grounding()` in `leadpilot/ai/validators.py` strictly to numeric fields (`monthly_bill_pkr` and `system_size_kw`) within 10% tolerance, adhering strictly to the architecture specification in `docs/MODEL.md`.

### 17. Embedding Serialization Hardening & Chat Resiliency
- **Context:** When running LeadPilot with `fastembed` active, `search_similar_leads()` and `index_lead()` failed with `TypeError: Object of type float32 is not JSON serializable` because NumPy arrays produce `float32` scalar instances that standard `json.dumps()` rejects. Furthermore, semantic search lookup failures caused an unhandled 500 error on the `/chat` route.
- **Decision:**
  - Hardened `embed_text()` and `_try_fastembed()` in `leadpilot/search.py` to always coerce vector elements to native Python `float`s before JSON serialization.
  - Wrapped `search_similar_leads()` in `leadpilot/ai/chat.py` in a try/except block so that semantic search failures log a warning and degrade gracefully without failing the user's chat prompt.
  - Wrapped `answer_question()` in `leadpilot/web/routes.py` to return a friendly user-facing error message instead of an unhandled HTTP 500 internal server error.
  - Added regression tests `test_embed_text_and_search_handles_numpy_float32` in `tests/test_search.py` and `test_chat_handles_search_failure_gracefully` in `tests/test_chat.py`.


