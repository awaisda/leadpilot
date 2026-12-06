# LeadPilot v2 build log

Plan approved 2026-12-05 (one company; admin / installer / customer; free tools; chatbot on a free-tier hosted API). Branch `v2`, base `4567e7e`.

## Phase 0: safety
- Backup `data/backups/pre-v2-20261205_204954Z.db`: integrity ok, all 17 ordinary tables identical to the source.
- Restore: stop the app, delete `data/leadpilot.db-wal` and `-shm`, copy the backup over `data/leadpilot.db`.

## Phase 1: database
- Alembic added (`leadpilot/migrations`), run at start-up by `init_db`.
- Problem: the old backup copied only the main file (missed WAL data) and overwrote itself on every start. Fix: sqlite backup API, timestamped, integrity-checked, only before a pending upgrade. Manual: `python -m leadpilot backup`.
- Problem: `ix_leads_owner` was missing on upgraded databases. Fixed in migration 0001, plus indexes on `created_at` and `phone_e164`.
- FTS5 (trigram) over name, city, message; the leads search uses it for 3+ characters.
- Moved: new columns and tables (tracking code, new statuses, quotes, site visits, notifications, audit log) will each arrive in the phase that uses them.
- Rehearsal on a copy of the real database: row counts unchanged, integrity and foreign keys ok.
- Tests: 271 passed (new: `tests/test_db_v2.py`). Repo-wide ruff still has old findings.

## Phase 2: backend and roles
- Public signup removed (anyone who signed up could read every customer's details). Access rules in `leads/access.py`.
- City-based assignment, claim, reassign, tracking codes, notifications, audit log, login lockout, CSV export with formula guard.
- `web/routes.py` split into public, auth, leads, chat, admin. Migration 0002.
- Existing `user` accounts are now installers.

## Phase 3-4: UI
- New "solar + nature" theme, light and dark, order wizard, pipeline drag and drop, animated assistant. No new dependencies, strict CSP kept.

## Phase 5: assistant
- Old regex chat replaced by `ai/assistant.py`: the model picks one of five read-only tools; database rows are never sent to it; phones and emails are masked.
- Offline router for no key / API failure; added "X ki detail", "timeline of X", status, pool, date and Urdu words after testing.

## Phase 6: automation
- n8n workflow JSON W1-W5 in `n8n/workflows/` (never imported into a real n8n).
- Built into the worker, no n8n needed: heartbeat, hot-lead and missed-SLA notifications.

## Phase 7: testing
- Tests updated for the new rules; 260 passed. `ruff leadpilot tests`: 17 findings left (unused imports, import order).
- Upgrade rehearsed on a copy of the real database: 9 users and 26 leads unchanged, integrity and foreign keys ok, backup taken first.
- Browser walkthrough (customer, installer, admin, assistant) at 375/768/1440: no horizontal overflow; installer gets 403 on admin pages.
- Found and fixed: missing favicon; two old leads stuck on "pending" with no job (the worker now queues them); landing section alignment.

## Phase 8: report
- `docs/v2/FINAL_REPORT.md`, screenshots in `docs/v2/screenshots/`.

## Follow-up
- Groq docs checked; endpoint reachable (401 without key). Live evaluation: `python -m tests.chat_eval --live`.
- "this week" / "is hafte" now counts as immediate (it matched the model prompt's definition only after this).
- Pipeline drag and drop tested in a browser. Lint cleaned. 264 tests passed.

## Live round (2026-12-06)
- Chat key in `.env`; email module `leadpilot/mail.py` (customer confirmation and status, office alert); demo data; end-to-end 53/53; n8n tested; see FINAL_REPORT.
