# Decisions and known gaps (read before you rely on this)

## Deviations from Plan v2
| Plan said | This code does | Why / what to do |
| --- | --- | --- |
| Alembic migrations | `Base.metadata.create_all` at start-up | Fine for a first local build; add Alembic (with `render_as_batch=True`) before you change the schema on a database that holds data |
| JOB lease = 2 x timeout + 30 | 3 x timeout + 30 | Covers model call, one retry and a second adapter |
| Digest phrased by an optional model call | Fixed plain-text template only | No model sees lead data; add a phrasing call later if wanted |
| Reject reason stored in `webhook_events.error` for bad signatures | Rejections are logged (warning), not stored | An unauthenticated caller can choose event ids; storing them would let it fill the table |
| `ml/` folder holds city CSV | `leadpilot/data/city_tiers.csv` | Package data stays with the code |
| Tailwind build, Chart.js, SortableJS, Kanban, Noto Nastaliq font | Plain CSS, KPI cards, status buttons, system fonts | Not built yet. `.msg[lang=ur]` already asks for Nastaliq fonts if installed |
| CSP-clean pages | Verified by test (no inline script/style attributes in the rendered pages) and header check | Run the browser console check yourself once |
| n8n workflow JSON | Not included | Build W1 to W5 from `n8n/README.md` in the n8n editor, then `python -m leadpilot export-n8n` |
| End-to-end test with real n8n and Mailpit | Not included | Needs n8n installed; a stub (`scripts/fake_n8n.py`) is used in tests |
| Turnstile | Not included | Honeypot, rate limits and the per-phone limit are in |
| Loading the 120-message golden set | Format and 3 draft rows only | You write and label the data |

## Behaviours you should know
* Injection handling is layered, not absolute: rule-based phrase detection runs on every message (English, Urdu, Roman Urdu patterns in `ai/fallback.py`), flags cap the score at 69, form fields outrank extracted fields, invented numbers are removed. A new injection phrase the patterns do not know can still push a score up within the model's normal influence. The 15 messages in `eval/adversarial.jsonl` are a regression gate, not a proof.
* Scores come from a model trained on synthetic labels: they rank leads by the documented rule, they do not predict real sales. Train on your own won/lost data when you have 100+ closed leads.
* SQLite allows one writer at a time. Transactions are short and never wrap a model call. Run exactly one web process and one worker process.
* Windows: code paths for Windows (Waitress, `taskkill` for child processes) were written but only tested on Linux.
* Passwords: min 10 characters at creation. Login is rate limited per IP (5/min), not per account.
* The per-IP rate limiter keeps counts in memory, so a restart resets them.
