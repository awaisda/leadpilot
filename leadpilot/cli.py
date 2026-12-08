"""python -m leadpilot <command>   (same on Windows PowerShell, macOS, Linux)"""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import math
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from werkzeug.security import generate_password_hash

from .config import Settings

# ---------------------------------------------------------------------------
# Logging: all processes use local time, ISO-style
# ---------------------------------------------------------------------------

def _configure_logging(level: int = logging.INFO) -> None:
    """Set up root logging with local-time ISO timestamps (consistent across web/worker/up)."""
    formatter = logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s",
                                  datefmt="%Y-%m-%d %H:%M:%S")
    formatter.converter = time.localtime  # use local time, not UTC
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(handler)
    root.setLevel(level)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _settings() -> Settings:
    return Settings.from_env()


def _engine(s: Settings):
    from .db import init_db, make_engine
    e = make_engine(s.database_url)
    init_db(e)
    return e


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------

def cmd_init(a) -> int:
    from sqlalchemy import select

    from .db import User, read_session, write_session
    from .scoring.model import train_and_save
    s = _settings()
    Path("data").mkdir(exist_ok=True)
    e = _engine(s)
    if not s.custom_scorer_path and not Path(s.scorer_path).exists():
        m = train_and_save(s.scorer_path)
        print(f"trained synthetic scorer: AUC(hot)={m['roc_auc_hot']:.3f} (synthetic data: validates the pipeline only)")
    with read_session(e) as r:
        has_user = r.scalar(select(User.id).limit(1)) is not None
    if not has_user:
        email = a.email or input("Admin email: ").strip().lower()
        pw = a.password or os.getenv("LEADPILOT_PASSWORD") or getpass.getpass("Admin password (min 10 chars, typing hidden): ")
        if len(pw) < 10:
            print("Error: password must be at least 10 characters."); return 1
        with write_session(e) as w:
            w.add(User(email=email, password_hash=generate_password_hash(pw), role="admin"))
        print(f"created admin {email}")
    print("ready. Start with: python -m leadpilot up")
    return 0


def cmd_send_test_email(_a) -> int:
    from . import mail
    s = _settings()
    if not mail.configured(s):
        print("Set SMTP_USER and SMTP_PASSWORD in .env first.")
        return 1
    try:
        mail.send(s, s.smtp_user, "LeadPilot test", "Email from LeadPilot works.")
    except Exception as e:  # show the user the server's reason
        print(f"Failed: {type(e).__name__}: {e}")
        return 1
    print(f"Sent to {s.smtp_user}. Check the inbox.")
    return 0


def cmd_backup(_a) -> int:
    from .db import backup_db
    path = backup_db(_settings().database_url)
    print(f"backup saved: {path}" if path else "no database to back up")
    return 0 if path else 1


def cmd_seed_user(a) -> int:
    from sqlalchemy.exc import IntegrityError

    from .db import User, write_session
    s = _settings()
    e = _engine(s)

    # Password resolution: --password flag > LEADPILOT_PASSWORD env > interactive prompt
    pw = a.password or os.getenv("LEADPILOT_PASSWORD")
    if not pw:
        print("Note: typing is hidden — your keystrokes will not appear.")
        pw = getpass.getpass("Password (min 10 chars): ")

    if len(pw) < 10:
        print("Error: password must be at least 10 characters."); return 1

    role = a.role
    if role not in ("admin", "user"):
        print(f"Error: role must be 'admin' or 'user', got {role!r}"); return 1

    try:
        with write_session(e) as w:
            w.add(User(email=a.email.strip().lower(),
                       password_hash=generate_password_hash(pw),
                       role=role, active=True))
    except IntegrityError:
        print(f"Error: a user with email '{a.email}' already exists."); return 1

    print(f"User '{a.email}' created with role='{role}'.")
    return 0


def cmd_train(_a) -> int:
    from .scoring.model import train_and_save
    s = _settings()
    print(json.dumps(train_and_save(s.scorer_path), indent=2))
    return 0


def cmd_train_ml(a) -> int:
    """Train the ML text extractor on the real JSONL dataset."""
    _configure_logging()
    from .scoring.ml_extractor import train_and_save as ml_train
    s = _settings()
    dataset_dir = getattr(a, "dataset_dir", None) or s.dataset_dir
    artifact = getattr(a, "artifact", None) or s.ml_extractor_path
    print(f"Training ML extractor: dataset={dataset_dir}  artifact={artifact}")
    metrics = ml_train(artifact, dataset_dir)
    print(json.dumps(metrics, indent=2))
    print(f"\nArtifact saved: {artifact}")
    return 0


def cmd_eval_ml(a) -> int:
    """Evaluate the ML extractor on the test split and adversarial set."""
    _configure_logging()
    from .scoring.ml_extractor import evaluate_on_test
    s = _settings()
    dataset_dir = getattr(a, "dataset_dir", None) or s.dataset_dir
    artifact = getattr(a, "artifact", None) or s.ml_extractor_path
    report = evaluate_on_test(artifact, dataset_dir)
    Path("reports").mkdir(exist_ok=True)
    out = Path(f"reports/ml_extractor_eval_{datetime.now():%Y%m%d_%H%M}.json")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nReport saved: {out}")
    return 0


def cmd_dataset_stats(_a) -> int:
    """Print dataset statistics from the extracted dataset package."""
    from .scoring.dataset_loader import dataset_stats, load_split
    s = _settings()
    stats = dataset_stats(s.dataset_dir)
    if stats:
        print(json.dumps(stats, indent=2))
    else:
        for split in ("train", "val", "test"):
            try:
                df = load_split(split, s.dataset_dir)
                print(f"{split}: {len(df)} rows")
            except FileNotFoundError as e:
                print(f"{split}: not found ({e})")
    return 0


def cmd_web(_a) -> int:
    from waitress import serve

    from .app import create_app
    _configure_logging()
    s = _settings()
    app = create_app(s)
    print(f"web on http://{s.web_host}:{s.web_port}", flush=True)
    serve(app, host=s.web_host, port=s.web_port, threads=8)
    return 0


def cmd_worker(_a) -> int:
    from .jobs.worker import Worker
    _configure_logging()
    s = _settings()
    Worker(s, _engine(s)).run_forever()
    return 0


def _pump(name: str, p: subprocess.Popen) -> None:
    for line in p.stdout:  # type: ignore[union-attr]
        print(f"[{name}] {line.rstrip()}", flush=True)


def _kill_tree(p: subprocess.Popen) -> None:
    if p.poll() is not None:
        return
    if platform.system() == "Windows":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()


def cmd_up(_a) -> int:
    s = _settings()
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    procs: dict[str, subprocess.Popen] = {}
    py = sys.executable
    specs: dict[str, tuple[list[str], dict]] = {
        "web": ([py, "-m", "leadpilot", "web"], env), "worker": ([py, "-m", "leadpilot", "worker"], env)}
    if os.getenv("START_MAILPIT") == "1" and os.getenv("MAILPIT_PATH") and Path(os.getenv("MAILPIT_PATH", "")).exists():
        specs["mailpit"] = ([os.environ["MAILPIT_PATH"]], env)
    if os.getenv("START_N8N") == "1":
        from . import n8n_setup
        cmd = n8n_setup.command()
        if cmd:
            specs["n8n"] = ([*cmd, "start"], {**n8n_setup.environment(s), "PYTHONUNBUFFERED": "1"})
        else:
            print("START_N8N=1 but n8n was not found (npm install n8n@2 in a folder named n8n-local beside the project)")
    try:
        for name, (cmd, e) in specs.items():
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=e)
            procs[name] = p
            threading.Thread(target=_pump, args=(name, p), daemon=True).start()
        print(f"running: {', '.join(procs)}  (Ctrl+C to stop)  app: {s.base_url}", flush=True)
        # n8n may stop without taking the app down: its events wait in the outbox
        while all(procs[n].poll() is None for n in ("web", "worker")):
            time.sleep(0.5)
        dead = [n for n, p in procs.items() if p.poll() is not None]
        print(f"process exited unexpectedly: {dead}")
        return 1
    except KeyboardInterrupt:
        print("\nstopping...")
        return 0
    finally:
        for p in procs.values():
            _kill_tree(p)
        print("all processes stopped.")


def cmd_n8n_setup(_a) -> int:
    from . import n8n_setup
    print("Setting up n8n (takes a few minutes; n8n must not be running)...", flush=True)
    failed = n8n_setup.setup(_settings())
    print("FAILED: " + ", ".join(failed) if failed else "OK: 5 workflows imported and active. Set START_N8N=1 in .env, then: python -m leadpilot up")
    return 1 if failed else 0


def cmd_test(_a) -> int:
    rc = subprocess.call([sys.executable, "-m", "ruff", "check", "."])
    return rc or subprocess.call([sys.executable, "-m", "pytest"])


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]


def _adapter(s: Settings, name: str):
    from .ai.chain import build_adapters
    for ad in build_adapters(s.with_(extractor_chain=(name,))):
        if ad.name == name:
            return ad
    raise SystemExit(f"adapter {name!r} not available")


def cmd_spike_a(a) -> int:
    from .ai.base import ExtractionContext, ProviderError
    from .ai.validators import apply_grounding
    _configure_logging()
    s = _settings()
    name = a.adapter or next((n for n in s.extractor_chain if n != "rules"), "rules")
    ad = _adapter(s, name)
    rows = _load_jsonl(Path("eval/spike_a.jsonl"))
    out, ok = [], 0
    print(f"Spike A: adapter={name} version={getattr(ad, 'version', '?')} messages={len(rows)}")
    for r in rows:
        t0 = time.perf_counter()
        try:
            ext, _ = apply_grounding(ad.extract(r["message"], ExtractionContext()), r["message"])
            res, ok = "ok", ok + 1
            fields = {k: getattr(ext, k) for k in ("language", "intent", "urgency", "monthly_bill_pkr", "red_flags")}
        except ProviderError as e:
            res, fields = e.kind, {}
        ms = int((time.perf_counter() - t0) * 1000)
        print(f"{r['id']:>3} {r['lang']:<9} {res:<14} {ms:>6} ms  {fields}")
        out.append({"id": r["id"], "result": res, "ms": ms, **fields})
    print(f"valid: {ok}/{len(rows)}")
    Path("reports").mkdir(exist_ok=True)
    Path(f"reports/spike_a_{datetime.now():%Y%m%d_%H%M}.json").write_text(json.dumps(
        {"adapter": name, "version": getattr(ad, "version", ""), "hardware_note": "fill in CPU/RAM/GPU", "results": out}, indent=2))
    return 0


FIELDS = ("language", "intent", "urgency", "budget_signal", "property_type", "monthly_bill_pkr", "system_size_kw")


def cmd_eval_extraction(a) -> int:
    from .ai.base import ExtractionContext, ProviderError
    from .ai.validators import apply_grounding
    _configure_logging()
    s = _settings()
    ad = _adapter(s, a.adapter)
    path = Path(a.file or f"eval/golden/{a.split}.jsonl")
    rows = _load_jsonl(path)
    if any(r.get("status") == "draft" for r in rows):
        print("WARNING: file contains draft labels; confirm them before trusting results")
    stats: dict[str, dict[str, list[int]]] = {}
    valid = 0
    for r in rows:
        lang = r["language"]
        try:
            ext, _ = apply_grounding(ad.extract(r["message"], ExtractionContext()), r["message"])
            valid += 1
            got = ext.model_dump()
        except ProviderError:
            got = None
        for f in FIELDS:
            if f in r["gold"]:
                hit = int(got is not None and got[f] == r["gold"][f])
                for key in (lang, "ALL"):
                    stats.setdefault(key, {}).setdefault(f, []).append(hit)
    report = {"adapter": a.adapter, "file": str(path), "n": len(rows), "schema_valid_rate": valid / max(1, len(rows)), "by_language": {}}
    for lang, fs in stats.items():
        report["by_language"][lang] = {}
        for f, hits in fs.items():
            lo, hi = wilson(sum(hits), len(hits))
            report["by_language"][lang][f] = {"acc": round(sum(hits) / len(hits), 3), "n": len(hits), "ci95": [round(lo, 3), round(hi, 3)]}
    Path("reports").mkdir(exist_ok=True)
    out = Path(f"reports/extraction_{a.adapter}_{a.split}_{datetime.now():%Y%m%d_%H%M}.json")
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2)); print(f"saved {out}")
    return 0


def cmd_eval_scoring(_a) -> int:
    from .scoring.model import evaluate
    rep = evaluate()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/scoring_eval.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps(rep, indent=2))
    return 0


def cmd_check_env(_a) -> int:
    s = _settings()
    print(f"python {platform.python_version()} on {platform.system()} | sqlite {sqlite3.sqlite_version}"
          f"{'' if sqlite3.sqlite_version_info >= (3, 35) else '  <-- TOO OLD (need 3.35+)'}")
    for tool in ("node", "n8n", "ollama"):
        print(f"{tool:<8}: {shutil.which(tool) or 'not found'}")
    mp = os.getenv("MAILPIT_PATH", "")
    print(f"mailpit : {mp if mp and Path(mp).exists() else 'not configured'}")
    print(f"scorer  : {'found' if Path(s.scorer_path).exists() else 'missing (run: python -m leadpilot init)'}")
    ml_status = "found" if Path(s.ml_extractor_path).exists() else "missing (run: python -m leadpilot train-ml-extractor)"
    dataset_status = "found" if Path(s.dataset_dir).exists() else f"missing (extract leadpilot_dataset_package.zip to {s.dataset_dir})"
    print(f"ml ext  : {ml_status}")
    print(f"dataset : {dataset_status}")
    print(f"chain   : {s.extractor_chain}  http={s.custom_http_url} dialect={s.custom_http_dialect} model={s.custom_http_model or '-'}")
    print(f"env     : {s.app_env} | secrets {'DEFAULT (change before real use)' if s.hmac_secret.startswith('dev') or s.hmac_secret == 'change-me' else 'set'}")
    return 0


def cmd_export_n8n(_a) -> int:
    n8n = shutil.which("n8n")
    if not n8n:
        print("n8n not found"); return 1
    env = {**os.environ, "N8N_USER_FOLDER": str(Path(os.getenv("N8N_USER_FOLDER", "data/n8n")).resolve())}
    return subprocess.call([n8n, "export:workflow", "--all", "--separate", "--output=n8n/workflows"], env=env)

def cmd_reindex(_a) -> int:
    from .db import Lead, read_session
    from .search import index_lead, is_search_enabled
    _configure_logging()
    s = _settings()
    e = _engine(s)
    if not is_search_enabled(e):
        print("Search is disabled. Cannot reindex.")
        return 1
    
    import sqlalchemy as sa
    with read_session(e) as rs:
        leads = rs.execute(sa.select(Lead.id)).scalars().all()
    
    print(f"Reindexing {len(leads)} leads...")
    for lid in leads:
        index_lead(e, lid)
    print("Done.")
    return 0


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="leadpilot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("--email"); p.add_argument("--password"); p.set_defaults(fn=cmd_init)
    p = sub.add_parser("seed-user")
    p.add_argument("email")
    p.add_argument("--password", default=None, help="Password (or set LEADPILOT_PASSWORD env var)")
    p.add_argument("--role", default="user", choices=["admin", "user"])
    p.set_defaults(fn=cmd_seed_user)
    for n, f in (("train", cmd_train), ("web", cmd_web), ("worker", cmd_worker), ("up", cmd_up), ("test", cmd_test),
                 ("eval-scoring", cmd_eval_scoring), ("check-env", cmd_check_env), ("export-n8n", cmd_export_n8n),
                 ("dataset-stats", cmd_dataset_stats), ("reindex", cmd_reindex), ("backup", cmd_backup),
                 ("send-test-email", cmd_send_test_email), ("n8n-setup", cmd_n8n_setup)):
        sub.add_parser(n).set_defaults(fn=f)
    p = sub.add_parser("train-ml-extractor", help="Train the ML text extractor on the real JSONL dataset")
    p.add_argument("--dataset-dir", dest="dataset_dir", default=None)
    p.add_argument("--artifact", default=None)
    p.set_defaults(fn=cmd_train_ml)
    p = sub.add_parser("eval-ml-extractor", help="Evaluate the ML extractor on test split and adversarial set")
    p.add_argument("--dataset-dir", dest="dataset_dir", default=None)
    p.add_argument("--artifact", default=None)
    p.set_defaults(fn=cmd_eval_ml)
    p = sub.add_parser("spike-a"); p.add_argument("--adapter"); p.set_defaults(fn=cmd_spike_a)
    p = sub.add_parser("eval-extraction"); p.add_argument("--adapter", required=True)
    p.add_argument("--split", default="dev", choices=["dev", "test", "adversarial"]); p.add_argument("--file"); p.set_defaults(fn=cmd_eval_extraction)
    a = ap.parse_args(argv)
    sys.exit(a.fn(a))
