# LeadPilot v2: final report (2026-12-05)

Branch `v2` (base `4567e7e`). Nothing is committed yet.

## Architecture
```mermaid
flowchart LR
  C[Customer: /apply, /track] --> W[Flask + Waitress]
  S[Admin / installer] --> W
  W --> DB[(SQLite: WAL, FTS5, Alembic)]
  K[Worker: ML extractor, scoring, alerts] --> DB
  K -. signed webhook .-> N[n8n, optional]
  W -. masked question only .-> L[Chat model API, optional]
```

## Database
```mermaid
erDiagram
  users ||--o{ leads : owns
  users ||--o{ notifications : receives
  users ||--o{ chat_messages : writes
  users |o--o{ audit_log : acts
  leads ||--o| lead_analyses : has
  leads ||--o| lead_scores : has
  leads ||--o{ activities : timeline
  leads ||--o{ followups : has
  leads ||--o{ crm_tasks : has
  leads ||--o{ webhook_events : emits
  leads ||--o{ jobs : queued
```
Plus `app_settings` and the `leads_fts` search table.

## What changed
- **Roles:** customer without account, installer, admin. Signup removed; installers see only their own leads and the pool.
- **Flow:** order wizard, assignment by city (else pool, admins notified), claim, contacted, site visit, quote, won/lost, customer tracking.
- **Database:** safe timestamped backups, Alembic migrations, indexes, full-text search, notifications, audit log.
- **Security:** login lockout, CSV formula guard, repeat enquiries reveal nothing, CSRF and strict CSP kept.
- **Assistant:** rebuilt (see build log). Read-only.
- **UI:** redesigned, animated, responsive, light and dark.
- **Automation:** in-app alerts built in; n8n JSON provided.

## Test results
| Check | Result |
| --- | --- |
| pytest (fake model and fake n8n, no network) | 264 passed |
| ruff on `leadpilot` and `tests` | 1 unused variable in an old test |
| Upgrade on a copy of the real database | counts unchanged, integrity ok |
| Browser walkthrough, 3 widths | no overflow; only expected 403s and a favicon 404 (fixed afterwards) |
| Offline assistant router | 63/63 |

The 63 questions were written during this work and the router was adjusted until they passed, so the score shows
coverage of those phrasings, **not** accuracy on unseen questions.

## Screenshots
![01-landing](screenshots/01-landing.png)
![02-order-form-mobile](screenshots/02-order-form-mobile.png)
![03-installer-today](screenshots/03-installer-today.png)
![04-pipeline](screenshots/04-pipeline.png)
![05-lead-detail](screenshots/05-lead-detail.png)
![06-assistant](screenshots/06-assistant.png)
![07-admin-overview](screenshots/07-admin-overview.png)
![08-team](screenshots/08-team.png)
![09-automation](screenshots/09-automation.png)
![10-leads-mobile](screenshots/10-leads-mobile.png)
![11-admin-dark](screenshots/11-admin-dark.png)

The screenshots come from a copy of the real database and show its account and lead names. Review them before sharing or committing.

## Live tests (2026-12-06, supersede older lines above)
| Check | Result |
| --- | --- |
| End-to-end over HTTP on the running app (admin, installers, customers, assistant) | 53/53 checks |
| Assistant on the real model `openai/gpt-oss-20b`, 63 questions | 57/63 before the last fixes; 5 of the 6 misses passed on re-run, the sixth ("aaj", model sends 0 days) is handled by the app. The full set was not re-run. |
| n8n 2.50.7, real install, fake local SMTP | W1 (202 good signature, 401 bad, 1 mail), W2, W3, W4 ran; W2 to W4 with a test webhook in place of the timer. W5 and the timers themselves not tested |
| App email (SMTP) | unit test only; no real mail until `SMTP_PASSWORD` is set |

Fixed from live testing: empty model answers (reasoning ran out of tokens), the model answering an older question, Urdu city names.

The demo data is in the real database: admin plus five installers (`data/demo_accounts.txt`), seven demo customers. The nine old accounts are disabled, not deleted; their 26 leads are in the pool. Backup taken before: `data/backups/`.

## Not done or not verified
- Follow-up questions ("us ki timeline") may still ask which lead.
- No new REST API beyond `/api/leads`, `/api/v1/leads` and `/api/internal/*`.
- No load test, deployment or off-computer backup; extraction model is trained on synthetic data.

## What you need to do
1. Put your Gmail App Password after `SMTP_PASSWORD=` in `.env`, then `python -m leadpilot send-test-email`.
2. The chat key was pasted in a chat: replace it with a new one at console.groq.com when convenient.
3. Decide whether to delete the nine disabled accounts.
