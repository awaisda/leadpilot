# n8n (native install, no Docker)

n8n only moves messages. It never decides who is hot, late or due: those decisions come from LeadPilot's internal API.
**Ready-made JSON is in `n8n/workflows/` (W1 to W5). It has NOT been imported into a real n8n yet**, so treat the first import as a test.

Quick setup after installing n8n (below):
1. Import: `n8n import:workflow --separate --input=n8n/workflows`
2. Create the credentials `lp-internal` and `mailpit` (table below) and select them in the nodes.
3. W1: paste `LP_HMAC_SECRET` into the "Verify HMAC" node and set `NODE_FUNCTION_ALLOW_BUILTIN=crypto` for n8n. Do not export or commit the workflow with the secret in it.
4. Replace `owner@localhost` with the real address, set W5 as the error workflow of W1 to W4, then activate.

The recipes below explain what each workflow does (the JSON is a simpler version: it does not report back to `/api/internal/events`).
Items marked VERIFY are from documentation or memory and were not run on your machine.

## Install
1. Node.js 20.19 to 24.x (check `node -v`).
2. `npm install -g n8n@<exact 2.x version>` and write the version here. Do not upgrade: npm installation is deprecated from n8n 3.0 (n8n docs).
3. In `.env` set `START_N8N=1` (and `N8N_ENCRYPTION_KEY`, `N8N_USER_FOLDER=data/n8n`). `python -m leadpilot up` starts n8n with timezone `Asia/Karachi`, host `127.0.0.1`, port 5678.
4. Open http://127.0.0.1:5678 and create the owner account.
5. VERIFY the environment variable names `up` sets (`N8N_USER_FOLDER`, `N8N_HOST`, `N8N_PORT`, `N8N_SECURE_COOKIE`, `EXECUTIONS_DATA_*`) against the docs for your installed version.
6. Mailpit: download the single binary for your OS, set `MAILPIT_PATH` and `START_MAILPIT=1`. Mail appears at http://127.0.0.1:8025. n8n SMTP credential: host `127.0.0.1`, port `1025`, no TLS, no auth.
7. Do not use n8n's tunnel option (it needs Docker). Everything here is on 127.0.0.1.

## Credentials (create in n8n; never in `$env`, n8n 2.x blocks env access in Code nodes)
| Name | Type | Value |
| --- | --- | --- |
| `lp-hmac` | Crypto / generic secret | same as `LP_HMAC_SECRET` |
| `lp-internal` | Header Auth | `Authorization: Bearer <LP_INTERNAL_TOKEN>` |
| `lp-w1-auth` | Header Auth (on the W1 webhook) | `X-LP-Auth: <N8N_HEADER_TOKEN>` (only if you set it) |
| `mailpit` | SMTP | see above |

## Sub-workflow `signed_post` (used by W1, W5)
Inputs: `type` (alert_sent, crm_task_created, workflow_error), `public_id` (optional), `detail` (optional).
1. Set node: `body = JSON.stringify({type, public_id, detail})` as a **string**; `ts = Math.floor(Date.now()/1000)`; `eid = $execution.id + '-' + $now.toMillis()` is NOT a uuid: use `{{ $randomUUID }}` (VERIFY the expression name; any uuid4 works).
2. Crypto node: Action HMAC, Type SHA256, Value `{{ $json.ts }}.{{ $json.eid }}.{{ $json.body }}`, Secret from `lp-hmac`, Encoding hex (VERIFY field names).
3. HTTP Request: POST `http://127.0.0.1:8000/api/internal/events`, send the raw string body exactly as signed (Body Content Type: Raw / `application/json`), headers `X-LP-Timestamp`, `X-LP-Event-Id`, `X-LP-Signature: v1=<hex>`.
Spike B (do this first): sign `tests/vectors/hmac.json` in the Crypto node and compare with `expected_hex`. A one-byte change must give a different value.

## W1 New hot lead (Webhook)
1. Webhook node: POST, path = your `N8N_W1_PATH`, Raw Body ON, respond via "Respond to Webhook". Use the **production** URL (`/webhook/...`), and activate the workflow.
2. Verify: Crypto HMAC over `{{ header X-LP-Timestamp }}.{{ header X-LP-Event-Id }}.{{ raw body }}` must equal `X-LP-Signature` minus `v1=`, and the timestamp must be within 300 s. Otherwise respond 401 and stop.
3. Respond 202.
4. IF `label == "hot"`. LeadPilot decides this; do not recompute it.
5. In parallel: Send Email to the owner (subject `HOT lead: <name> (<score>)`; body with summary, suggested action, factors, phone, `dashboard_url`; plain text) and HTTP Request POST `http://127.0.0.1:8000/api/internal/crm/tasks` with `{public_id, kind:"hot_lead", title:"Call <name>"}` (find-or-create: safe to repeat).
6. Execute `signed_post` for `alert_sent` and `crm_task_created`.
Delivery is at-least-once: a lost 202 can cause a second alert; the CRM step cannot duplicate.

## W2 SLA escalation (Schedule, every 10 min, timezone Asia/Karachi)
GET `/api/internal/sla/due` (bearer) -> split into items -> Send Email to the backup address (`backup_email` field) -> POST `/api/internal/sla/ack` `{public_id}`.

## W3 Follow-up (Schedule, every 15 min)
GET `/api/internal/followups/due` -> Switch on `kind`:
* `email`: IF `email` is set -> Send Email in the lead's language (`en`, `ur`, `roman_ur`; `mixed` uses `en`), plain text, include an opt-out line.
* `call_task`: POST `/api/internal/crm/tasks` `{public_id, kind:"call_again", title:"Call again: <name>"}`.
Then POST `/api/internal/followups/<id>/sent`.

## W4 Daily digest (Schedule 09:00, timezone Asia/Karachi)
GET `/api/internal/digest` (defaults to yesterday, PKT) -> Send Email with `subject` and `text` to the owner.

## W5 Error workflow
Error Trigger. Set it as the error workflow of W1 to W4. Send Email to the maintainer (workflow name, node, message; **no lead data**), then `signed_post` with `workflow_error`. No retries, no loops.

## Test it
1. Stop the stub if running, `python -m leadpilot up`, submit a lead at http://127.0.0.1:8000/apply with a high-value message, and watch the alert arrive in Mailpit.
2. Stop n8n, submit more leads, start n8n again: the Automation page shows delivery retries, then delivered.
Without n8n installed, `python scripts/fake_n8n.py` stands in for W1 (it verifies the signature the same way).
