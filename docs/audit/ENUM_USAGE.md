# Enum and Literal Grep Map (Phase 0.4 Audit)

This audit documents every enum, literal type, check constraint, and status transition set in LeadPilot, along with their usage across the codebase.

---

## 1. Database Check Constraints & Model Enums (`leadpilot/db.py`)

| Table | Column / Constraint | Allowed Values / Constraint Definition | Code References / Usages |
|---|---|---|---|
| `leads` | `status`<br>(`ck_leads_status`) | `'new'`, `'contacted'`, `'quoted'`, `'won'`, `'lost'` | `leadpilot/leads/state.py`: `ALLOWED`, `allowed_next`, `transition`<br>`leadpilot/web/routes.py`: status filters, transition buttons<br>`leadpilot/leads/service.py`: default creation status |
| `leads` | `analysis_state`<br>(`ck_leads_astate`) | `'pending'`, `'done'` | `leadpilot/jobs/worker.py`: sets `done`<br>`leadpilot/db.py`: `ix_leads_pending`<br>`leadpilot/web/routes.py`: query filter |
| `leads` | `label`<br>(`ck_leads_label`) | `NULL`, `'hot'`, `'warm'`, `'cold'` | `leadpilot/scoring/model.py`: model output classes<br>`leadpilot/jobs/worker.py`: assigned from scorer<br>`leadpilot/web/routes.py`: badge rendering & filter |
| `leads` | `property_type`<br>(`ck_leads_prop`) | `NULL`, `'home'`, `'shop'`, `'factory'`, `'farm'` | `leadpilot/schemas.py`: `PropertyForm`<br>`leadpilot/scoring/features.py`: `PROPS` (includes `'unknown'`)<br>`leadpilot/web/routes.py`: form parsing |
| `leads` | `bill_band`<br>(`ck_leads_band`) | `NULL`, `'under_10k'`, `'10_20k'`, `'20_40k'`, `'40_80k'`, `'over_80k'` | `leadpilot/schemas.py`: `BillBand`<br>`leadpilot/scoring/features.py`: `BAND_MID`<br>`leadpilot/web/routes.py`: form intake |
| `leads` | `source` | `'api'`, `'form'`, `'csv'` (default `'api'`) | `leadpilot/web/routes.py`<br>`leadpilot/internal/routes.py`<br>`leadpilot/cli.py` |
| `users` | `role` | `'admin'`, `'user'` (default `'user'`) | `leadpilot/db.py`: migration drops `'agent'`<br>`leadpilot/web/routes.py`: `@admin_required`, permission checks<br>`leadpilot/search.py`: query scope isolation |
| `chat_messages` | `role` | `'user'`, `'assistant'` | `leadpilot/web/routes.py`: chat query & response persistence |
| `activities` | `actor`<br>(`ck_act_actor`) | `'system'`, `'user'`, `'n8n'` | `leadpilot/leads/state.py`: `actor="user"`<br>`leadpilot/jobs/worker.py`: `actor="system"`<br>`leadpilot/internal/routes.py`: webhook events |
| `activities` | `type` | `'status_change'`, `'analysis'`, `'intake'` | `leadpilot/leads/state.py`<br>`leadpilot/jobs/worker.py` |
| `webhook_events` | `direction`<br>(`ck_we_dir`) | `'out'`, `'in'` | `leadpilot/jobs/worker.py`<br>`leadpilot/internal/routes.py` |
| `webhook_events` | `status`<br>(`ck_we_status`) | `'pending'`, `'delivered'`, `'failed'`, `'rejected'` | `leadpilot/jobs/worker.py`<br>`leadpilot/internal/routes.py` |
| `followups` | `kind`<br>(`ck_fu_kind`) | `'email'`, `'call_task'` | `leadpilot/leads/state.py`: created on `'contacted'`<br>`leadpilot/jobs/worker.py` |
| `jobs` | `kind`<br>(`ck_jobs_kind`) | `'analyze'` | `leadpilot/jobs/queue.py`<br>`leadpilot/jobs/worker.py` |
| `jobs` | `state`<br>(`ck_jobs_state`) | `'queued'`, `'running'`, `'done'`, `'failed'` | `leadpilot/jobs/queue.py`<br>`leadpilot/jobs/worker.py` |

---

## 2. Pydantic Model Literals (`leadpilot/schemas.py`)

| Type Alias | Allowed Literals | Context & Usage |
|---|---|---|
| `Language` | `"en"`, `"ur"`, `"roman_ur"`, `"mixed"` | `Extraction.language`: language classification in AI extraction & generator |
| `Intent` | `"purchase"`, `"quote_request"`, `"information"`, `"support"`, `"spam"`, `"other"` | `Extraction.intent`: extracted intent. Note: ML extractor maps `"spam"` -> `"other"` internally |
| `Urgency` | `"immediate"`, `"within_month"`, `"exploring"`, `"unknown"` | `Extraction.urgency`: mapped to integer weights in `features.py:URGENCY` |
| `Budget` | `"high"`, `"medium"`, `"low"`, `"not_stated"` | `Extraction.budget_signal`: mapped to integer weights in `features.py:BUDGET` |
| `PropertyExt` | `"home"`, `"shop"`, `"factory"`, `"farm"`, `"unknown"` | `Extraction.property_type`: model output classification (superset of `PropertyForm`, allows `"unknown"`) |
| `PropertyForm` | `"home"`, `"shop"`, `"factory"`, `"farm"` | `LeadIn.property_type`: strict intake form validation |
| `BillBand` | `"under_10k"`, `"10_20k"`, `"20_40k"`, `"40_80k"`, `"over_80k"` | `LeadIn.bill_band`: intake billing band selection |
| `RedFlag` | `"injection_attempt"`, `"abusive"`, `"gibberish"`, `"contradictory"`, `"off_topic"`, `"scam_phishing"` | `Extraction.red_flags`: security & quality flags from rules and ML classifier |
| `Action` | `"call_now"`, `"call_today"`, `"send_info"`, `"nurture"`, `"ignore"` | `Extraction.suggested_action`: operational recommendations |
| `Confidence` | `"high"`, `"medium"`, `"low"` | `Extraction.confidence`: model confidence rating |

---

## 3. State Machine Transitions (`leadpilot/leads/state.py`)

```python
ALLOWED = {
    "new": {"contacted", "lost"},
    "contacted": {"quoted", "won", "lost"},
    "quoted": {"won", "lost"},
    "lost": {"new"},       # Only admin permitted
    "won": set(),          # Terminal state
}
```

- **Special Rules:**
  - Transitioning from `"lost"` to `"new"` requires `is_admin=True` (raises `NotPermitted` otherwise).
  - Transitioning to `"contacted"` creates two followups: `email` (due in 1 day) and `call_task` (due in 4 days).
  - Leaving `"contacted"` cancels un-sent pending followups.
  - Transitioning to `"won"` or `"lost"` populates `closed_at`. Reopening clears `closed_at` and `escalated_at`.
  - Reopening validates open phone uniqueness on flush (`uq_leads_open_phone`).

---

## 4. Feature Encoding Dictionaries (`leadpilot/scoring/features.py`)

```python
BAND_MID = {
    "under_10k": 7_500,
    "10_20k": 15_000,
    "20_40k": 30_000,
    "40_80k": 60_000,
    "over_80k": 100_000,
}

URGENCY = {
    "unknown": 0,
    "exploring": 1,
    "within_month": 2,
    "immediate": 3,
}

BUDGET = {
    "not_stated": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
}

PROPS = ("home", "shop", "factory", "farm", "unknown")
```

---

## 5. Machine Learning Extractor Labels (`leadpilot/scoring/ml_extractor.py`)

- `INTENT_LABELS = ["purchase", "quote_request", "information", "support", "other"]`
- `URGENCY_LABELS = ["immediate", "within_month", "exploring", "unknown"]`
- `PROPERTY_LABELS = ["home", "shop", "factory", "farm", "unknown"]`
- `BUDGET_LABELS = ["high", "medium", "low", "not_stated"]`
- Soft flags identified: `"abusive"`, `"scam_phishing"`, `"gibberish"`, `"off_topic"`
- Hard flag identified: `"injection_attempt"`

---

## 6. Discrepancies and Boundary Considerations
1. **`PropertyExt` vs `PropertyForm` vs `ck_leads_prop`:**
   - In form input and DB `leads.property_type`, allowed values are `home`, `shop`, `factory`, `farm` (or `NULL`).
   - In extraction (`PropertyExt`), `"unknown"` is allowed as a fallback.
   - When building features, if extracted property is `"unknown"`, it is coerced to `None` for DB storage or one-hot encoded as `prop_unknown: 1.0`.
2. **`Intent` vs `INTENT_LABELS`:**
   - `schemas.py:Intent` includes `"spam"`.
   - `ml_extractor.py:INTENT_LABELS` does NOT include `"spam"`; if rules detect `"spam"`, it is remapped to `"other"`.
3. **`User.role` Legacy Migration:**
   - Migration logic in `leadpilot/db.py` explicitly converts any legacy `agent` role to `user`, leaving only `admin` and `user`.
