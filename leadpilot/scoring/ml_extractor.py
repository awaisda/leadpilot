"""ML-based text extractor trained on the real LeadPilot dataset.

Architecture
------------
Six independent TF-IDF + LinearSVC one-vs-rest classifiers:
  1. intent      (purchase / quote_request / information / support / other)
  2. urgency     (immediate / within_month / exploring / unknown)
  3. property    (home / shop / factory / farm / unknown)
  4. budget      (high / medium / low / not_stated)
  5. red_flag_hard  (injection_attempt – safety-critical; high recall target)
  6. red_flag_soft  (abusive / scam_phishing / gibberish)

Number extraction (bill PKR, system kW, city) is delegated to the existing
deterministic rules extractor – these parsers already achieve 100 % accuracy
on the dataset, so retraining them would be wasteful.

The artifact saved by train_and_save() is a dict:
  {
    "version": "<hash>",
    "intent": <Pipeline>,
    "urgency": <Pipeline>,
    "property_type": <Pipeline>,
    "budget_signal": <Pipeline>,
    "flag_injection": <Pipeline>,
    "flag_soft": <Pipeline>,
    "metrics": {train: {}, val: {}, ...},
    "dataset_dir": "<path used during training>",
  }
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import get_args

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import classification_report, f1_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

log = logging.getLogger("leadpilot.ml_extractor")

# ── label constants ──────────────────────────────────────────────────────────
INTENT_LABELS = ["purchase", "quote_request", "information", "support", "other"]
URGENCY_LABELS = ["immediate", "within_month", "exploring", "unknown"]
PROPERTY_LABELS = ["home", "shop", "factory", "farm", "unknown"]
BUDGET_LABELS = ["high", "medium", "low", "not_stated"]

DEFAULT_DATASET_DIR = "data/dataset/leadpilot_package/dataset"


# ── feature extraction ───────────────────────────────────────────────────────

def _tfidf_pipe(*, C: float = 1.0, ngram: tuple = (1, 3), max_features: int = 60_000,
                calibrate: bool = True) -> Pipeline:
    """Character + word n-gram TF-IDF → (calibrated) LinearSVC."""
    vec = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=ngram,
        max_features=max_features,
        sublinear_tf=True,
        strip_accents=None,  # keep Arabic/Urdu chars as-is
        lowercase=True,
        min_df=1,
    )
    clf = LinearSVC(C=C, max_iter=5000, class_weight="balanced", dual="auto")
    if calibrate:
        clf = CalibratedClassifierCV(clf, cv=3, method="sigmoid")
    return Pipeline([("tfidf", vec), ("clf", clf)])


def _word_tfidf_pipe(*, C: float = 1.0, max_features: int = 40_000,
                     calibrate: bool = True) -> Pipeline:
    vec = TfidfVectorizer(
        analyzer="word",
        ngram_range=(1, 3),
        max_features=max_features,
        sublinear_tf=True,
        lowercase=True,
        min_df=2,
    )
    clf = LinearSVC(C=C, max_iter=5000, class_weight="balanced", dual="auto")
    if calibrate:
        clf = CalibratedClassifierCV(clf, cv=3, method="sigmoid")
    return Pipeline([("tfidf", vec), ("clf", clf)])


def _combined_pipe(*, C: float = 0.5, max_char: int = 50_000,
                   max_word: int = 30_000, calibrate: bool = True) -> Pipeline:
    """Char + word TF-IDF concatenation via FeatureUnion."""
    from sklearn.pipeline import FeatureUnion

    char_vec = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(2, 4),
        max_features=max_char, sublinear_tf=True, lowercase=True,
    )
    word_vec = TfidfVectorizer(
        analyzer="word", ngram_range=(1, 2),
        max_features=max_word, sublinear_tf=True, lowercase=True, min_df=2,
    )
    union = FeatureUnion([("char", char_vec), ("word", word_vec)])
    clf = LinearSVC(C=C, max_iter=5000, class_weight="balanced", dual="auto")
    if calibrate:
        clf = CalibratedClassifierCV(clf, cv=3, method="sigmoid")
    return Pipeline([("feat", union), ("clf", clf)])


# ── training ─────────────────────────────────────────────────────────────────

def _fit_head(pipe: Pipeline, X_train, y_train, X_val, y_val,
              name: str, labels: list[str] | None = None) -> dict:
    """Fit one classifier head and return val metrics."""
    t0 = time.perf_counter()
    pipe.fit(X_train, y_train)
    elapsed = time.perf_counter() - t0
    y_pred = pipe.predict(X_val)
    macro_f1 = float(f1_score(y_val, y_pred, average="macro", zero_division=0))
    report = classification_report(y_val, y_pred, labels=labels, zero_division=0, output_dict=True)
    log.info("  %-18s  macro-F1=%.3f  (%.1fs)", name, macro_f1, elapsed)
    return {"macro_f1": macro_f1, "report": report, "fit_seconds": round(elapsed, 1)}


def _fit_binary(pipe: Pipeline, X_train, y_train, X_val, y_val, name: str) -> dict:
    """Fit a binary classifier (flag detection)."""
    t0 = time.perf_counter()
    if y_train.sum() < 5:
        log.warning("  %s: very few positive examples (%d) – skipping fit", name, int(y_train.sum()))
        return {"macro_f1": float("nan"), "skip": True}
    pipe.fit(X_train, y_train)
    elapsed = time.perf_counter() - t0
    y_pred = pipe.predict(X_val)
    macro_f1 = float(f1_score(y_val, y_pred, average="binary", zero_division=0))
    try:
        proba = pipe.predict_proba(X_val)[:, 1]
        auc = float(roc_auc_score(y_val, proba))
    except Exception:
        auc = float("nan")
    log.info("  %-18s  binary-F1=%.3f  AUC=%.3f  (%.1fs)", name, macro_f1, auc, elapsed)
    return {"binary_f1": macro_f1, "auc": auc, "fit_seconds": round(elapsed, 1)}


def train_and_save(
    artifact_path: str | Path,
    dataset_dir: str | Path | None = None,
) -> dict:
    """Train all ML extractor heads on the real dataset and save the artifact.

    Parameters
    ----------
    artifact_path:
        Where to save the .joblib artifact (e.g. "data/ml_extractor.joblib").
    dataset_dir:
        Path to the extracted dataset package's `dataset/` folder.
        Defaults to DEFAULT_DATASET_DIR.

    Returns
    -------
    dict
        Training metrics (macro-F1 per head on val split).
    """
    from .dataset_loader import load_split

    ddir = Path(dataset_dir or DEFAULT_DATASET_DIR)
    log.info("Loading dataset from %s", ddir)

    tr = load_split("train", ddir)
    va = load_split("val", ddir)

    X_tr, X_va = tr["message"].tolist(), va["message"].tolist()

    log.info("Training ML extractor heads on %d train / %d val messages …", len(X_tr), len(X_va))
    metrics: dict[str, dict] = {}

    # 1. Intent ---------------------------------------------------------------
    intent_pipe = _combined_pipe(C=0.5)
    metrics["intent"] = _fit_head(
        intent_pipe, X_tr, tr["intent_proj"].tolist(),
        X_va, va["intent_proj"].tolist(),
        name="intent", labels=INTENT_LABELS,
    )

    # 2. Urgency --------------------------------------------------------------
    urg_pipe = _combined_pipe(C=0.3)
    metrics["urgency"] = _fit_head(
        urg_pipe, X_tr, tr["urgency_proj"].tolist(),
        X_va, va["urgency_proj"].tolist(),
        name="urgency", labels=URGENCY_LABELS,
    )

    # 3. Property type --------------------------------------------------------
    prop_pipe = _combined_pipe(C=0.5)
    metrics["property_type"] = _fit_head(
        prop_pipe, X_tr, tr["property_type_proj"].tolist(),
        X_va, va["property_type_proj"].tolist(),
        name="property_type", labels=PROPERTY_LABELS,
    )

    # 4. Budget signal --------------------------------------------------------
    budget_pipe = _combined_pipe(C=0.5)
    metrics["budget_signal"] = _fit_head(
        budget_pipe, X_tr, tr["budget_signal_proj"].tolist(),
        X_va, va["budget_signal_proj"].tolist(),
        name="budget_signal", labels=BUDGET_LABELS,
    )

    # 5. Injection flag (safety-critical; use high-recall config) ------------
    inj_pipe = _combined_pipe(C=0.2)
    metrics["flag_injection"] = _fit_binary(
        inj_pipe, X_tr, tr["flag_injection"].values,
        X_va, va["flag_injection"].values,
        name="flag_injection",
    )

    # 6. Soft flags (abusive | scam | gibberish) – binary any-flag -----------
    soft_tr = ((tr["flag_abusive"] | tr["flag_scam"] | tr["flag_gibberish"]).values)
    soft_va = ((va["flag_abusive"] | va["flag_scam"] | va["flag_gibberish"]).values)
    soft_pipe = _combined_pipe(C=0.3)
    metrics["flag_soft"] = _fit_binary(
        soft_pipe, X_tr, soft_tr, X_va, soft_va, name="flag_soft",
    )

    # Save -------------------------------------------------------------------
    artifact_path = Path(artifact_path)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)

    artifact = {
        "version": f"ml-v1:{hashlib.sha256(str(ddir).encode()).hexdigest()[:8]}",
        "intent": intent_pipe,
        "urgency": urg_pipe,
        "property_type": prop_pipe,
        "budget_signal": budget_pipe,
        "flag_injection": inj_pipe,
        "flag_soft": soft_pipe,
        "metrics": metrics,
        "dataset_dir": str(ddir),
        "intent_labels": INTENT_LABELS,
        "urgency_labels": URGENCY_LABELS,
        "property_labels": PROPERTY_LABELS,
        "budget_labels": BUDGET_LABELS,
    }
    joblib.dump(artifact, artifact_path)
    metrics_path = artifact_path.with_suffix(".metrics.json")
    # Convert numpy floats for JSON serialisation
    import math

    def _clean(obj):
        if isinstance(obj, dict):
            return {k: _clean(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [_clean(v) for v in obj]
        if isinstance(obj, float):
            return None if math.isnan(obj) else round(obj, 4)
        if isinstance(obj, (np.floating, np.integer)):
            return float(obj)
        return obj

    metrics_path.write_text(json.dumps(_clean(metrics), indent=2), encoding="utf-8")
    log.info("Artifact saved → %s", artifact_path)
    log.info("Metrics saved  → %s", metrics_path)
    return _clean(metrics)


# ── inference ────────────────────────────────────────────────────────────────

class MLExtractor:
    """Loaded ML extractor that implements the Extractor protocol.

    Uses six trained sklearn pipelines for text classification, then
    delegates numeric/city parsing to RulesExtractor.
    """

    name = "ml_extractor"

    def __init__(self, artifact_path: str | Path):
        path = Path(artifact_path)
        if not path.exists():
            raise FileNotFoundError(
                f"ML extractor artifact not found: {path}. "
                "Run: python -m leadpilot train-ml-extractor"
            )
        art = joblib.load(path)
        self._intent: Pipeline = art["intent"]
        self._urgency: Pipeline = art["urgency"]
        self._property: Pipeline = art["property_type"]
        self._budget: Pipeline = art["budget_signal"]
        self._flag_inj: Pipeline = art["flag_injection"]
        self._flag_soft: Pipeline = art.get("flag_soft")
        self.version: str = art.get("version", "ml-v1")
        self._metrics: dict = art.get("metrics", {})
        log.debug("MLExtractor loaded: version=%s", self.version)

    def _predict_label(self, pipe: Pipeline, text: str) -> str:
        return str(pipe.predict([text])[0])

    def _predict_proba_flag(self, pipe: Pipeline | None, text: str) -> float:
        if pipe is None:
            return 0.0
        try:
            p = pipe.predict_proba([text])
            return float(p[0, 1])
        except Exception:
            return float(pipe.predict([text])[0])

    def extract(self, text: str, ctx=None):
        """Return an Extraction object using ML predictions + rules fallback."""
        from ..ai.fallback import RulesExtractor
        from ..schemas import Extraction

        # Numeric/city parsing from deterministic rules (100 % parser accuracy)
        rules = RulesExtractor()
        rules_ext = rules.extract(text, ctx)

        # ML predictions
        intent = self._predict_label(self._intent, text)
        urgency = self._predict_label(self._urgency, text)
        prop = self._predict_label(self._property, text)
        budget = self._predict_label(self._budget, text)

        # Flag detection (ML + always-run rule-based injection check)
        inj_prob = self._predict_proba_flag(self._flag_inj, text)
        soft_prob = self._predict_proba_flag(self._flag_soft, text)

        red_flags: list[str] = list(rules_ext.red_flags)  # rules always run

        # ML injection detection (threshold 0.4 for high recall)
        if inj_prob >= 0.4 and "injection_attempt" not in red_flags:
            red_flags.append("injection_attempt")

        # ML soft flag detection (threshold 0.5)
        if soft_prob >= 0.5:
            # Determine which specific soft flag fired via rules hint
            low = text.lower()
            if any(w in low for w in ("casino", "crypto", "bitcoin", "http://", "https://", "prize", "otp", "winner")):
                if "scam_phishing" not in red_flags:
                    red_flags.append("scam_phishing")
            elif any(w in low for w in ("idiot", "stupid", "fraud", "bakwas", "ullu", "harami")):
                if "abusive" not in red_flags:
                    red_flags.append("abusive")

        # Map intent: if rules detected spam, override ML
        if "spam" in (rules_ext.intent or ""):
            intent = "other"

        # Derive suggested_action from ML intent + urgency
        if "injection_attempt" in red_flags:
            action = "nurture"
        elif intent == "other" and any(f in red_flags for f in ("scam_phishing", "abusive")):
            action = "ignore"
        elif urgency == "immediate":
            action = "call_now"
        elif intent in ("purchase", "quote_request"):
            action = "call_today"
        elif intent in ("information", "support"):
            action = "send_info"
        else:
            action = "nurture"

        # Filter red_flags against valid schema RedFlag values
        from ..schemas import RedFlag
        allowed_flags = set(get_args(RedFlag))
        valid_flags = []
        for f in set(red_flags):
            if f in allowed_flags:
                valid_flags.append(f)
            else:
                log.warning("Dropping unknown or invalid red flag: %s", f)
        red_flags = sorted(valid_flags)

        # Confidence: high if no flags and not other/unknown
        if red_flags:
            confidence = "low"
        elif intent == "other" or urgency == "unknown":
            confidence = "medium"
        else:
            confidence = "high"

        # Build summary
        summary = (
            f"{intent.replace('_', ' ').capitalize()} message. "
            f"Urgency: {urgency.replace('_', ' ')}."
        )[:300]

        return Extraction(
            language=rules_ext.language,
            intent=intent,  # type: ignore[arg-type]
            urgency=urgency,  # type: ignore[arg-type]
            budget_signal=budget,  # type: ignore[arg-type]
            property_type=prop,  # type: ignore[arg-type]
            monthly_bill_pkr=rules_ext.monthly_bill_pkr,
            system_size_kw=rules_ext.system_size_kw,
            city=rules_ext.city,
            red_flags=red_flags,  # type: ignore[arg-type]
            summary=summary,
            suggested_action=action,  # type: ignore[arg-type]
            confidence=confidence,  # type: ignore[arg-type]
        )


# ── evaluation ───────────────────────────────────────────────────────────────

def evaluate_on_test(
    artifact_path: str | Path,
    dataset_dir: str | Path | None = None,
) -> dict:
    """Evaluate a saved ML extractor artifact on the test split.

    Returns a report dict with per-head macro-F1 and full classification
    reports, plus adversarial injection detection metrics.
    """
    from .dataset_loader import load_adversarial, load_split

    ddir = Path(dataset_dir or DEFAULT_DATASET_DIR)
    te = load_split("test", ddir)
    extractor = MLExtractor(artifact_path)

    heads = {
        "intent": (extractor._intent, te["intent_proj"]),
        "urgency": (extractor._urgency, te["urgency_proj"]),
        "property_type": (extractor._property, te["property_type_proj"]),
        "budget_signal": (extractor._budget, te["budget_signal_proj"]),
    }

    report: dict = {"split": "test", "n": len(te), "heads": {}}
    for head, (pipe, y_true) in heads.items():
        y_pred = pipe.predict(te["message"].tolist())
        macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
        cr = classification_report(y_true, y_pred, zero_division=0, output_dict=True)
        report["heads"][head] = {"macro_f1": round(macro_f1, 4), "report": cr}
        log.info("Test %-18s  macro-F1=%.3f", head, macro_f1)

    # Injection recall on test injection rows
    inj_rows = te[te["flag_injection"] == 1]
    if len(inj_rows):
        inj_pred = extractor._flag_inj.predict(inj_rows["message"].tolist())
        recall = float((inj_pred == 1).mean())
        report["injection_recall_on_test_injections"] = round(recall, 4)
        log.info("Injection recall on test injection rows: %.3f (%d rows)", recall, len(inj_rows))

    # Adversarial injection recall
    try:
        adv = load_adversarial(ddir)
        if "message" in adv.columns:
            adv_pred = extractor._flag_inj.predict(adv["message"].dropna().tolist())
            adv_recall = float((adv_pred == 1).mean())
            report["adversarial_injection_recall"] = round(adv_recall, 4)
            log.info("Adversarial injection recall: %.3f (%d rows)", adv_recall, len(adv))
    except FileNotFoundError:
        pass

    return report
