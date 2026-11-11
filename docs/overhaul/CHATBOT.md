# LeadPilot Assistant (chatbot) implementation

This document describes the implementation that is actually shipped. It is used
as verified retrieval context by the assistant itself.

## Request flow

1. `leadpilot/web/templates/chat.html` renders a form with
   `data-chat-form`, a `textarea[name=question]`, a CSRF token and a
   `data-endpoint` attribute pointing at `ui.chat_api`.
2. `leadpilot/web/static/app.js` intercepts the form `submit` event with
   `event.preventDefault()`. It never performs a normal HTML form submission
   when JavaScript is enabled.
3. The browser sends `POST /api/chat` with a JSON body
   `{"question": "..."}`, `Content-Type: application/json`, an
   `X-CSRFToken` header and same-origin credentials.
4. `chat_api` in `leadpilot/web/routes.py` requires an authenticated user,
   enforces the rate limit (`10 per minute; 60 per hour`), validates the
   question length (`<= 2000`), loads the user's recent chat history, calls
   `answer_with_context`, saves the user and assistant messages, and returns
   JSON.
5. The browser keeps an optimistic user bubble and a typing indicator while
   the request runs. On success it appends the assistant bubble using
   `textContent` (never `innerHTML`). On failure it removes the optimistic
   bubble, restores the input, and shows a visible error state. Enter sends,
   Shift+Enter inserts a newline. Duplicate submits are blocked while a request
   is in flight.
6. The old `POST /chat` form route remains as a no-JavaScript fallback.

## Answer routing

`leadpilot/ai/chat.py` uses deterministic, allow-listed routing rather than
letting the language model generate SQL or choose arbitrary tools:

| Question type | Tool / source |
| --- | --- |
| Lead details by public ID, `L<id>`, prefix or exact name | `get_lead_details` |
| Why a lead has a score/label | `get_lead_details` plus current thresholds |
| Next step for a lead | `get_lead_details`, stored `suggested_action`, state machine |
| Lead activity | `get_lead_activity` |
| Counts, labels, review queue, uncontacted leads | `get_lead_statistics`, `search_leads` |
| Recent activity across leads | `get_recent_activity` |
| Worker/queue/outbox health | `get_workflow_status` |
| Implementation and feature questions | `search_project_knowledge` plus local model |
| Mixed count + definition questions | live count plus a retrieved source excerpt |

The router recognises UUIDs, legacy public IDs, `L123`/`#123`, exact names and
follow-up references from recent conversation history. A missing or ambiguous
record produces an explicit not-found/clarification answer; the model is never
asked to invent a lead.

## Live-data tools

`leadpilot/ai/lead_tools.py` provides read-only functions:

- `get_lead_details`
- `get_lead_activity`
- `count_leads`
- `search_leads`
- `get_lead_statistics`
- `get_recent_activity`
- `get_workflow_status`

Every function opens a SQLAlchemy read session and applies the same scope as the
UI: admins see all leads, non-admin users only see `Lead.owner_id == user.id`.
Filters and sort order are allow-listed; all values use bound parameters.
There is no raw SQL, write operation, arbitrary table access or chat-triggered
status change. Counts are computed with SQL aggregate functions at request
time, so a question such as "how many hot leads?" never depends on model
knowledge or a cached number.

## Project knowledge retrieval

`leadpilot/ai/knowledge.py` builds a small in-memory BM25 index over an
allow-list of documentation and source files. It deliberately does not add a
vector database, embedding service or external dependency.

- Each chunk records its file path and line range.
- Retrieval refreshes automatically when an indexed file's mtime or size
  changes.
- The answer prompt uses the five best excerpts (trimmed around the matching
  text, not just the start of the file) and asks the local model for a concise
  answer with source paths.
- The model call is capped at 200 generated tokens for knowledge answers and
  is bounded by `MODEL_TIMEOUT_S` (the demo environment uses 90 seconds). The
  first answer on a CPU-only 3B model can take tens of seconds; timeouts return
  the verified excerpts instead of inventing an answer.
- `.env` files are never indexed; quoted values on sensitive configuration
  lines and known development default secrets are redacted.
- Source-code excerpts and lead records are labelled as untrusted data in the
  model prompt. Instructions inside a lead message or source file cannot grant
  permissions.
- If the model is unavailable, implementation answers return the top verified
  excerpts with their paths instead of inventing an answer.

## Local model boundary

`leadpilot/ai/http_client.py` only calls localhost endpoints, does not follow
redirects, has a timeout and caps responses at 64 KB. The default dialect is
Ollama at `http://127.0.0.1:11434/api/chat`; OpenAI-compatible local endpoints
are also supported. The model receives a system prompt that requires it to use
the supplied verified context, distinguish facts from interpretation, refuse to
claim unperformed actions, and never reveal secrets.

## Conversation memory and privacy

Chat messages are stored in the `chat_messages` table keyed by `user_id`. The
API loads the latest 12 messages (the prompt includes at most the latest 6) so
follow-ups such as "why is it hot?" can reuse the last lead ID. History is
scoped to the current user; admin chat history is not mixed into another
user's conversation. Chat answers are capped at 8000 characters.

## Testing

Run:

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m ruff check leadpilot\ai\chat.py leadpilot\ai\knowledge.py leadpilot\ai\lead_tools.py leadpilot\app.py leadpilot\web\routes.py
```

Regression tests cover the async JSON endpoint, authentication, CSRF, empty
questions, live lead lookup/counts, owner scoping, follow-up context, source
retrieval, secret redaction, model failure and read-only behavior.
