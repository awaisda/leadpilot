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
