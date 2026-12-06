# LeadPilot (local, no Docker)

AI lead qualification and follow-up for Pakistani SMEs (solar installers as the demo vertical).
A lead arrives from a form or the API; Python validates it, removes duplicates, runs **your AI model** to read English, Urdu or Roman Urdu text into 12 fields, scores it, and tells n8n so it can alert, escalate and follow up. If your model fails, a rules extractor answers, so no lead is lost.

Flask code makes every decision. The model only extracts fields. n8n only sends messages.

## What runs
| Process | Port | Needed for |
| --- | --- | --- |
| web (Waitress + Flask) | 8000 | form, API, dashboard |
| worker | none | analysis jobs, delivery to n8n |
| your model server (optional) | yours | extraction (or load it in-process) |
| n8n (optional, later) | 5678 | alerts, escalation, follow-ups, digest |
| Mailpit (optional, later) | 1025 / 8025 | catches all email |

Data: one SQLite file, `data/leadpilot.db`. No Docker, Redis or Postgres.

## Quick start
Python 3.12 and Git. From this folder:

```text
python -m venv .venv
.venv\Scripts\activate              (Windows PowerShell)      source .venv/bin/activate   (macOS, Linux)
pip install -r requirements.txt
copy .env.example .env              (Windows)                 cp .env.example .env        (macOS, Linux)
```
Edit `.env`: set `FLASK_SECRET_KEY`, `LP_HMAC_SECRET`, `LP_INTERNAL_TOKEN` to long random values
(`python -c "import secrets;print(secrets.token_urlsafe(32))"`), then:

```text
python -m leadpilot init            creates the database, trains the demo scorer, creates your admin login
python -m leadpilot check-env       shows what it found (Python, SQLite, node, n8n, Ollama, scorer)
python -m leadpilot up              starts web + worker; Ctrl+C stops everything
```
Open http://127.0.0.1:8000/apply (public form) and http://127.0.0.1:8000/login (staff).

With no model configured the chain tries `custom_http` first, fails fast, and the rules extractor answers: the system works end to end before your model is connected.

## Connect your model
Read and fill `docs/MODEL.md`, set the matching variables in `.env`, then:
```text
python -m leadpilot spike-a                                   12 hand-written messages: validity and speed
python -m leadpilot eval-extraction --adapter custom_http --split dev
```
Three ways in: an Ollama-style or OpenAI-style local server, a plain HTTP endpoint, or Python code (`examples/custom_extractor_example.py`).

## Commands
| Command | What it does |
| --- | --- |
| `init` | database, demo scorer, first admin |
| `up` | web + worker (+ Mailpit and n8n if `START_*=1`) |
| `web`, `worker` | run one of them alone |
| `seed-user EMAIL --role admin\|user` | add a staff user |
| `train`, `eval-scoring` | retrain the demo scorer; pipeline-validation report |
| `train-ml-extractor` | train the ML text extractor on the real JSONL dataset |
| `eval-ml-extractor` | evaluate ML extractor on test split + adversarial set |
| `dataset-stats` | print statistics from the extracted dataset package |
| `spike-a`, `eval-extraction` | check your model adapter |
| `test` | ruff + pytest |
| `export-n8n` | save n8n workflows into `n8n/workflows/` |

## Extraction and scoring

The default chain is **`ensemble,rules`**. The `ensemble` adapter combines the
shipped ML extractor with a deterministic multilingual cue layer and the rules
parser, then the transparent `PointsEngine` turns the fields into an
explainable 0–100 score. The rules extractor always runs last as a guaranteed
fallback. See `docs/overhaul/ML_REPORT.md` and `MODEL_CARD.md`.

> **Data honesty:** the shipped artifact is trained on **synthetic** messages
> generated from phrase banks, not real customer conversations. Metrics below
> are held-out synthetic metrics, not production accuracy.

The built-in ML extractor classifies 6 signals simultaneously using TF-IDF +
LinearSVC:

| Head | Val macro-F1 |
|---|---|
| Intent (purchase / quote_request / information / support / other) | **0.946** |
| Urgency (immediate / within_month / exploring / unknown) | **0.917** |
| Property type (home / shop / factory / farm / unknown) | **0.936** |
| Budget signal (high / medium / low / not_stated) | **0.860** |
| Injection flag (safety-critical, high recall) | **0.943 F1 / AUC 1.000** |
| Soft flags (abusive / scam / gibberish) | **0.967 F1 / AUC 0.992** |

Numeric fields (bill PKR, system kW) and city are always handled by the deterministic rules parser (100 % accuracy on the dataset).

### Setup

```text
# 1. Extract the dataset (one-time)
Expand-Archive leadpilot_dataset_package.zip -DestinationPath data\dataset

# 2. Train the ML extractor (~30s on a modern CPU)
python -m leadpilot train-ml-extractor

# 3. Pick the chain in .env (default is already ensemble,rules)
EXTRACTOR_CHAIN=ensemble,rules

# 4. Evaluate on held-out test split + adversarial set
python -m leadpilot eval-ml-extractor
```

The artifact is saved to `data/ml_extractor.joblib`. The chain config
`ensemble,rules` means:
- **Ensemble** normalises the text, gets an ML proposal, merges multilingual
  cues and grounded numbers, derives the budget band from the bill, writes a
  factual summary and a deterministic next action
- **Rules extractor** always runs last as a guaranteed fallback (and always
  adds injection flags)

Set `SCORING_ENGINE=legacy` to use the old synthetic logistic-regression scorer
instead of the transparent points engine.

City tiers now cover **81 Pakistani cities** (up from 20), matching the full dataset gazetteer.

## Roles (v2)
| Who | Can do |
| --- | --- |
| Customer (no account) | send an order at `/apply`, follow it at `/track` with the tracking code and the last 4 phone digits |
| Installer (`user` role) | own leads plus the unassigned pool; claim, update status, plan site visit and quote, notes, assistant |
| Admin | everything, plus team (give each installer a **city** so new orders are assigned), reassign, settings, automation, audit log |

There is no public signup. The assistant is read-only; without `CHAT_API_KEY` in `.env` it answers common questions with a keyword router.
Current status and limits: `docs/v2/FINAL_REPORT.md` (`docs/overhaul/` is history).

## How a lead flows
1. `POST /api/leads` or `/apply`: validated, phone normalised to E.164 (junk and toll-free rejected), honeypot, rate limits.
2. One transaction stores the lead and its job. A second enquiry from an open lead's number only adds a timeline note.
3. The worker claims the job (a database row with a lease), asks your model through the adapter chain, repairs and checks the reply (numbers must appear in the message), adds rule-based injection flags, builds features (form fields win), scores, and stores everything with an outbox event, all in one short write.
4. The outbox sender signs the event (HMAC-SHA256 over timestamp, event id and raw body) and posts it to n8n. Failures retry with backoff.
5. n8n alerts on hot leads and calls the internal API for SLA escalation, follow-ups and the digest.

## Security in short
* HMAC with 300 s window and unique event ids (replays get 409); bearer token for polling endpoints; `/api/internal/*` must never be reachable from the internet.
* CSRF on every staff form; intake is exempt but has honeypot, per-IP and per-phone limits.
* Everything from leads or models is HTML-escaped; strict CSP with no inline scripts or styles.
* Models only see message text, city and bill band, with phone-like numbers masked.
* Model URLs must be localhost. Do not load model files from anywhere you did not create (pickle runs code).
* Injection attacks are caught by **both** the ML flag head (AUC 1.000 on val) and the deterministic rule regex – double layer.

## Tests
`python -m leadpilot test` (ruff, then pytest). The tests use temporary SQLite files, a fake model server and a fake n8n; they never call the internet or a real model. Coverage includes parallel dedup, job-queue exclusivity and lease reclaim, every model-failure mode, HMAC (vectors, tamper, stale, replay, previous secret), CSRF, roles, XSS escaping, and the 15 adversarial messages against a gullible model.

ML extractor tests live in `tests/test_ml_extractor.py` and are automatically skipped if the artifact or dataset is not present.

## Read this next
`docs/DECISIONS.md` lists what is not built yet and which behaviours to know about. `n8n/README.md` has the workflow recipes.
