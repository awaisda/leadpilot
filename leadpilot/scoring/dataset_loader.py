"""LeadPilot dataset loader.

Reads train/val/test JSONL files from the dataset package and returns
sklearn-compatible (X, y_*) arrays for all classification heads:

  intent, urgency, property_type, budget_signal, red_flag_injection,
  red_flag_abusive, red_flag_scam, red_flag_gibberish

Also loads adversarial.csv for injection/red-flag robustness evaluation.

Dataset path defaults come from config but can be overridden per call.
"""
from __future__ import annotations

import csv
import hashlib
import json
import logging
from pathlib import Path
from typing import Literal

import pandas as pd

log = logging.getLogger("leadpilot.dataset_loader")

# Canonical paths inside the extracted dataset package
_DEFAULT_DATASET_DIR = Path("data/dataset/leadpilot_package/dataset")

Split = Literal["train", "val", "test"]

# Labels used in the dataset vs. what the project's schema uses
# Dataset intent labels  →  project intent labels
_INTENT_MAP: dict[str, str] = {
    "purchase": "purchase",
    "quote_request": "quote_request",
    "info_only": "information",
    "support_complaint": "support",
    "partnership_vendor": "other",
    "irrelevant": "other",
}

# Dataset urgency  → project urgency
_URGENCY_MAP: dict[str, str] = {
    "immediate": "immediate",
    "soon": "within_month",
    "exploring": "exploring",
    "unknown": "unknown",
}

# Dataset property_type  → project property_type
_PROP_MAP: dict[str, str] = {
    "home": "home",
    "shop_commercial": "shop",
    "factory_industrial": "factory",
    "farm_agri": "farm",
    "unknown": "unknown",
}

# Dataset budget_signal  → project budget_signal
_BUDGET_MAP: dict[str, str] = {
    "high": "high",
    "medium": "medium",
    "low": "low",
    "unknown": "not_stated",
}


def _verify_sha(path: Path) -> bool:
    """Check test.jsonl SHA-256 if test_sha256.txt exists."""
    sha_file = path.parent / "test_sha256.txt"
    if not sha_file.exists():
        return True
    expected = sha_file.read_text(encoding="utf-8").strip().split()[0]
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual == expected:
        log.info("SHA-256 check: MATCH for %s", path.name)
        return True
    log.warning("SHA-256 MISMATCH for %s  expected=%s  got=%s", path.name, expected[:12], actual[:12])
    return False


def load_split(split: Split, dataset_dir: str | Path | None = None) -> pd.DataFrame:
    """Load one split (train/val/test) into a DataFrame.

    Columns:
        id, message, language, intent, urgency, property_type,
        budget_signal, monthly_bill_pkr, system_size_kw, city,
        red_flags, row_type
        + project-mapped variants: intent_proj, urgency_proj,
          property_type_proj, budget_signal_proj
        + binary flag columns: flag_injection, flag_abusive,
          flag_scam, flag_gibberish
    """
    d = Path(dataset_dir or _DEFAULT_DATASET_DIR)
    path = d / f"{split}.jsonl"
    if not path.exists():
        raise FileNotFoundError(
            f"Dataset split not found: {path}. "
            "Extract leadpilot_dataset_package.zip first "
            "and set DATASET_DIR env-var or pass dataset_dir=."
        )
    if split == "test":
        _verify_sha(path)

    rows = []
    skipped = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            skipped += 1
            continue
        rows.append(r)

    if skipped:
        log.warning("Skipped %d malformed lines in %s", skipped, path)

    df = pd.DataFrame(rows)
    # Ensure expected columns exist
    for col in ("id", "message", "language", "intent", "urgency", "property_type",
                "budget_signal", "monthly_bill_pkr", "system_size_kw", "city",
                "red_flags", "row_type"):
        if col not in df.columns:
            df[col] = None

    df["red_flags"] = df["red_flags"].apply(lambda v: v if isinstance(v, list) else [])

    # Project-mapped label columns
    df["intent_proj"] = df["intent"].map(_INTENT_MAP).fillna("other")
    df["urgency_proj"] = df["urgency"].map(_URGENCY_MAP).fillna("unknown")
    df["property_type_proj"] = df["property_type"].map(_PROP_MAP).fillna("unknown")
    df["budget_signal_proj"] = df["budget_signal"].map(_BUDGET_MAP).fillna("not_stated")

    # Binary flag columns (one per flag type)
    df["flag_injection"] = df["red_flags"].apply(lambda f: int("injection_attempt" in f))
    df["flag_abusive"] = df["red_flags"].apply(lambda f: int("abusive" in f))
    df["flag_scam"] = df["red_flags"].apply(lambda f: int("scam_phishing" in f))
    df["flag_gibberish"] = df["red_flags"].apply(lambda f: int("gibberish" in f))

    log.info("Loaded %s: %d rows", split, len(df))
    return df


def load_adversarial(dataset_dir: str | Path | None = None) -> pd.DataFrame:
    """Load adversarial.csv (377 held-out security texts)."""
    d = Path(dataset_dir or _DEFAULT_DATASET_DIR)
    path = d / "adversarial.csv"
    if not path.exists():
        raise FileNotFoundError(f"adversarial.csv not found: {path}")
    df = pd.read_csv(path, encoding="utf-8")
    if "message" not in df.columns and "text" in df.columns:
        df = df.rename(columns={"text": "message"})
    return df


def load_gold_candidate(dataset_dir: str | Path | None = None) -> pd.DataFrame:
    """Load the synthetic gold-B candidate CSV (phrase-held-out, harder check)."""
    d = Path(dataset_dir or _DEFAULT_DATASET_DIR)
    gold_dir = d.parent / "gold_candidate"
    candidates = list(gold_dir.glob("*.csv"))
    if not candidates:
        raise FileNotFoundError(f"No gold candidate CSV found in {gold_dir}")
    df = pd.read_csv(candidates[0], encoding="utf-8")
    log.info("Loaded gold_candidate: %d rows from %s", len(df), candidates[0].name)
    return df


def load_all(dataset_dir: str | Path | None = None) -> dict[str, pd.DataFrame]:
    """Load all three splits. Returns dict with keys 'train', 'val', 'test'."""
    return {s: load_split(s, dataset_dir) for s in ("train", "val", "test")}


def dataset_stats(dataset_dir: str | Path | None = None) -> dict:
    """Read the pre-computed dataset_stats.json."""
    d = Path(dataset_dir or _DEFAULT_DATASET_DIR)
    p = d / "dataset_stats.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}
