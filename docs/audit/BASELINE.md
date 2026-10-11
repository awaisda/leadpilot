# LeadPilot Baseline Report (Phase 0)

Date: 2026-10-11  
Branch: `hardening/phase-0`  
State: Pre-hardening untouched codebase baseline  

---

## 1. System & Runtime Environment

- **Python Version**: `3.12.14 (main, Sep  1 2026, 14:17:39) [MSC v.1944 64 bit (AMD64)]`
- **Platform**: `Windows-10-10.0.19045-SP0` (`win32`)
- **Virtual Environment**: `.venv` (managed strictly via `uv pip install -r requirements.txt pytest-cov`, without editable install or `uv.lock`)

---

## 2. Dependency Freeze (`uv pip freeze`)

```text
annotated-doc==0.0.5
annotated-types==0.8.0
anyio==4.15.1
blinker==1.9.0
certifi==2026.7.22
click==8.5.0
cloudpickle==3.1.2
colorama==0.4.6
coverage==7.16.2
deprecated==3.0.0
filelock==4.1.0
flask==3.1.3
flask-limiter==4.1.1
flask-login==0.6.3
flask-talisman==1.1.0
flask-wtf==1.3.0
fsspec==2026.9.0
h11==0.16.0
hf-xet==1.7.0
httpcore==1.0.9
httpx==0.28.1
huggingface-hub==1.33.0
idna==3.20
iniconfig==2.3.1
itsdangerous==2.2.0
jinja2==3.1.6
joblib==1.6.0
limits==5.8.0
markdown-it-py==4.2.0
markupsafe==3.0.4
mdurl==0.1.2
mpmath==1.3.0
narwhals==2.27.1
networkx==3.7
numpy==2.5.4
ordered-set==4.1.0
packaging==26.3
pandas==3.0.6
phonenumbers==9.0.41
pluggy==1.6.0
pydantic==2.14.0
pydantic-core==2.50.0
pygments==2.21.0
pytest==9.1.1
pytest-cov==7.1.0
python-dateutil==2.9.0.post0
python-dotenv==1.2.4
pyyaml==6.0.3
regex==2026.9.29
rich==15.0.0
ruff==0.17.0
safetensors==0.8.0
scikit-learn==1.9.1
scipy==1.18.1
sentence-transformers==6.1.0
setuptools==84.0.0
shellingham==1.5.4
six==1.17.0
sqlalchemy==2.1.4
sqlite-vec==0.1.9
sympy==1.14.0
threadpoolctl==3.7.0
tokenizers==0.23.3
torch==2.14.1
tqdm==4.70.1
transformers==5.19.0
typer==0.27.3
typing-extensions==4.16.0
typing-inspection==0.4.4
tzdata==2026.5
waitress==3.0.2
werkzeug==3.1.9
wrapt==2.5.0
wtforms==3.2.2
```

---

## 3. Test Suite & Coverage Baseline

### Before Fixes (Commit `302f53e`):
- **Total Tests**: 163
- **Passed**: 156
- **Failed**: 7
- **Skipped**: 0
- **Total Statements**: 2,904
- **Missed Statements**: 950
- **Total Coverage**: **67%**

### After Fixes (Commit `07b5214`):
- **Total Tests**: 163
- **Passed**: 163
- **Failed**: 0
- **Skipped**: 0
- **Total Statements**: 2,899
- **Missed Statements**: 891
- **Total Coverage**: **69%** (Search coverage increased from 40% to 75% once vector search test fixtures and leads completed cleanly)

Full test run command:
```powershell
.venv\Scripts\python.exe -m pytest --cov=leadpilot --cov-report=term
```

### Full Coverage Breakdown by Module (Post-Fix)

| Module | Statements | Miss | Coverage |
|---|---|---|---|
| `leadpilot\__init__.py` | 0 | 0 | 100% |
| `leadpilot\__main__.py` | 2 | 2 | 0% |
| `leadpilot\ai\__init__.py` | 0 | 0 | 100% |
| `leadpilot\ai\adapters\__init__.py` | 0 | 0 | 100% |
| `leadpilot\ai\adapters\anthropic_adapter.py` | 45 | 45 | 0% |
| `leadpilot\ai\adapters\custom_http.py` | 65 | 13 | 80% |
| `leadpilot\ai\adapters\custom_inprocess.py` | 36 | 5 | 86% |
| `leadpilot\ai\adapters\ml_extractor_adapter.py` | 18 | 5 | 72% |
| `leadpilot\ai\base.py` | 19 | 0 | 100% |
| `leadpilot\ai\chain.py` | 103 | 15 | 85% |
| `leadpilot\ai\fallback.py` | 135 | 12 | 91% |
| `leadpilot\ai\prompt.py` | 15 | 0 | 100% |
| `leadpilot\ai\validators.py` | 50 | 5 | 90% |
| `leadpilot\ai\wrap.py` | 14 | 0 | 100% |
| `leadpilot\app.py` | 68 | 3 | 96% |
| `leadpilot\cli.py` | 331 | 331 | 0% |
| `leadpilot\config.py` | 64 | 12 | 81% |
| `leadpilot\db.py` | 286 | 19 | 93% |
| `leadpilot\internal\__init__.py` | 0 | 0 | 100% |
| `leadpilot\internal\routes.py` | 144 | 6 | 96% |
| `leadpilot\jobs\__init__.py` | 0 | 0 | 100% |
| `leadpilot\jobs\queue.py` | 23 | 7 | 70% |
| `leadpilot\jobs\worker.py` | 148 | 33 | 78% |
| `leadpilot\leads\__init__.py` | 0 | 0 | 100% |
| `leadpilot\leads\service.py` | 38 | 0 | 100% |
| `leadpilot\leads\state.py` | 33 | 0 | 100% |
| `leadpilot\phone.py` | 16 | 0 | 100% |
| `leadpilot\schemas.py` | 58 | 0 | 100% |
| `leadpilot\scoring\__init__.py` | 0 | 0 | 100% |
| `leadpilot\scoring\dataset_loader.py` | 87 | 28 | 68% |
| `leadpilot\scoring\features.py` | 22 | 0 | 100% |
| `leadpilot\scoring\generator.py` | 31 | 0 | 100% |
| `leadpilot\scoring\ml_extractor.py` | 207 | 127 | 39% |
| `leadpilot\scoring\model.py` | 134 | 3 | 98% |
| `leadpilot\search.py` | 171 | 43 | 75% |
| `leadpilot\security.py` | 29 | 0 | 100% |
| `leadpilot\web\__init__.py` | 0 | 0 | 100% |
| `leadpilot\web\routes.py` | 507 | 177 | 65% |
| **TOTAL** | **2,899** | **891** | **69%** |

---

## 4. Defect Remediation & Static Analysis (Step A Fixes)

### A. Failing Tests Fix (Commit `b4d6460`)
- **Initial Defect**: 7 tests in `tests/test_search.py` failed with `sqlite3.IntegrityError: NOT NULL constraint failed: leads.phone_e164`.
- **Resolution**:
  - Updated `_make_lead()` in `tests/test_search.py` to populate all `NOT NULL` fields:
    - `phone_e164`: unique counter-based numbers (`+923001000000`...) respecting the partial unique index `uq_leads_open_phone`.
    - `consent_at`: timezone-aware UTC datetime via `utcnow()`.
  - Added an autouse fixture `_patch_embed_fn` in `tests/test_search.py` to ensure mock embeddings are active across lifecycle stages (preventing missing embedder state during delete/re-index tests).
- **Result**: All 163 tests now pass (0 failures).

### B. Ruff Static Analysis (Commit `07b5214`)
- **Execution**: `.venv\Scripts\python.exe -m ruff check leadpilot/ scripts/snapshot_db.py`
- **Result**: `All checks passed!`
- **Remediations**:
  - `leadpilot/scoring/ml_extractor.py`: Removed unused variable assignment while preserving side effects; removed unused imports (`os`, `Literal`, `LogisticRegression`, `OneVsRestClassifier`, `LabelEncoder`, `MultiLabelBinarizer`, `injection_flags`).
  - `leadpilot/web/routes.py`: Renamed ambiguous single-letter variable `l` (E741) to `lead_item` and `item`; organized imports.
  - `leadpilot/scoring/dataset_loader.py`: Removed unused `csv` import.
  - `leadpilot/app.py` & `leadpilot/cli.py`: Removed unused `backup_db` import.
  - `leadpilot/search.py`: Upgraded `Callable` to `collections.abc` (UP035) and `timezone.utc` to `UTC` (UP017).
  - `scripts/snapshot_db.py`: Modernized UTC import (UP017) and sorted imports (I001).
- **Commit Reference Log**:
  - `b4d6460`: `test(p0): fix _make_lead helper for NOT NULL columns`
  - `07b5214`: `style(p0): fix behaviour-neutral ruff findings`

---

## 5. Machine Learning Artifacts & Scikit-Learn Compatibility

- Current installed `scikit-learn`: `1.9.1`
- **`data/ml_extractor.joblib`**:
  - Version identifier: `ml-v1:baacc650`
  - Model components: `Pipeline` instances for text classification
  - `_sklearn_version`: `None`
- **`data/scorer.joblib`**:
  - Model pipeline: `Pipeline(steps=[('imp', SimpleImputer), ('sc', StandardScaler), ('clf', LogisticRegression)])`
  - `_sklearn_version`: `None`
- **Warning Verification**:
  - Deserialization and unpickling of both artifacts was tested with `warnings.simplefilter('always')`.
  - **Zero warnings** were emitted (`InconsistentVersionWarning: None`).
  - No version drift issues detected; test suite failures are not due to scikit-learn incompatibility.

---

## 6. Vector Extension (`sqlite-vec`) on Windows

- Loading test:
  ```python
  import sqlite3, sqlite_vec
  db = sqlite3.connect(":memory:")
  db.enable_load_extension(True)
  sqlite_vec.load(db)
  cur = db.cursor()
  cur.execute("select vec_version()")
  ```
- **Result**: Successfully loads on Windows AMD64.
- **Reported Extension Version**: `v0.1.9`

---

## 7. Decision Logs

- Existing pre-hardening decisions remain preserved in `docs/DECISIONS.md`.
- Active hardening decisions are maintained in `docs/audit/DECISIONS.md`.
