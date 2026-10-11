"""Scorer slot. Default: standardised multinomial logistic regression trained on synthetic data.
HistGradientBoosting is compared and adopted only if it wins by >= 0.02 macro-F1 (5-fold)."""
from __future__ import annotations

import hashlib
import importlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from leadpilot.schemas import Extraction

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, confusion_matrix, f1_score, roc_auc_score
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .features import BUDGET, FEATURES, GROUPS, PROPS, URGENCY
from .generator import GENERATOR_VERSION, generate


class Scorer(Protocol):
    version: str

    def predict_proba(self, features: dict) -> dict[str, float]: ...


def _pipe(kind: str) -> Pipeline:
    if kind == "gb":
        return Pipeline([("clf", HistGradientBoostingClassifier(random_state=1))])
    return Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler()),
                     ("clf", LogisticRegression(max_iter=3000))])


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def train_and_save(path: str | Path, n: int = 12_000, seed: int = 7) -> dict:
    X, y = generate(n, seed)
    cv = {k: float(cross_val_score(_pipe(k), X, y, cv=5, scoring="f1_macro").mean()) for k in ("lr", "gb")}
    kind = "gb" if cv["gb"] >= cv["lr"] + 0.02 else "lr"
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.3, random_state=seed, stratify=y)
    pipe = _pipe(kind).fit(Xtr, ytr)
    proba = pipe.predict_proba(Xte)
    classes = list(pipe.classes_)
    pred = pipe.predict(Xte)
    hot = classes.index("hot")
    metrics = {
        "model": kind, "cv_macro_f1": cv, "macro_f1": float(f1_score(yte, pred, average="macro")),
        "roc_auc_hot": float(roc_auc_score(yte == "hot", proba[:, hot])),
        "pr_auc_hot": float(average_precision_score(yte == "hot", proba[:, hot])),
        "confusion": {"labels": classes, "matrix": confusion_matrix(yte, pred, labels=classes).tolist()},
        "generator": GENERATOR_VERSION, "n": n, "seed": seed,
        "caveat": "Synthetic labels from a documented rule: validates the pipeline, not real conversion.",
    }
    pipe = _pipe(kind).fit(X, y)  # final model on all synthetic data
    ref = {c: float(np.nanmedian(X[c])) for c in FEATURES}
    modal = max(PROPS, key=lambda p: X[f"prop_{p}"].mean())
    ref.update({f"prop_{p}": 1.0 if p == modal else 0.0 for p in PROPS})
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": pipe, "features": FEATURES, "reference": ref, "classes": list(pipe.classes_),
                 "metrics": metrics}, path)
    path.with_suffix(".metrics.json").write_text(json.dumps(metrics, indent=2))
    return metrics


class SyntheticScorer:
    """Loads a joblib artifact YOU trained (pickle executes code on load: fixed path from config only)."""

    def __init__(self, path: str | Path):
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"scorer artifact not found at {path}. Run: python -m leadpilot train")
        art = joblib.load(path)
        self._pipe, self.features, self.reference, self.classes = art["pipeline"], art["features"], art["reference"], art["classes"]
        self.version = "synthetic:" + _sha(path)[:12]

    def predict_proba(self, feats: dict) -> dict[str, float]:
        X = pd.DataFrame([[feats[c] for c in self.features]], columns=self.features)
        p = self._pipe.predict_proba(X)[0]
        out = {c: float(v) for c, v in zip(self.classes, p, strict=True)}
        return {k: out.get(k, 0.0) for k in ("hot", "warm", "cold")}


def load_scorer(settings) -> Scorer:
    if settings.custom_scorer_path:
        mod, cls = settings.custom_scorer_path.split(":", 1)
        return getattr(importlib.import_module(mod), cls)()
    return SyntheticScorer(settings.scorer_path)


@dataclass
class ScoreResult:
    score: int
    label: str
    p_hot: float
    factors: list[str]
    caps: list[str] = field(default_factory=list)
    needs_review: bool = False


def _score(p: dict[str, float]) -> int:
    return round(100 * (p["hot"] + 0.5 * p["warm"]))


def to_label(score: int, hot_t: int, warm_t: int) -> str:
    return "hot" if score >= hot_t else "warm" if score >= warm_t else "cold"


def _describe(group: str, feats: dict, resolved: dict) -> str:
    inv_u = {v: k for k, v in URGENCY.items()}
    inv_b = {v: k for k, v in BUDGET.items()}
    if group == "bill":
        b = resolved.get("bill")
        return f"Monthly bill: PKR {b:,.0f}" if b else "Monthly bill: unknown"
    if group == "urgency":
        return f"Urgency: {inv_u[int(feats['urgency'])].replace('_', ' ')}"
    if group == "budget":
        return f"Budget signal: {inv_b[int(feats['budget'])].replace('_', ' ')}"
    if group == "property":
        return f"Property: {resolved.get('property', 'unknown')}"
    if group == "city":
        return f"City tier: {int(feats['city_tier'])}"
    if group == "completeness":
        return f"Profile completeness: {feats['completeness']:.0%}"
    return "Email provided" if feats["has_email"] else "No email"


def score_lead(
    scorer: Scorer,
    feats: dict,
    resolved: dict,
    *,
    injection: bool = False,
    hot_t: int,
    warm_t: int,
    extraction: Extraction | None = None,
) -> ScoreResult:
    p = scorer.predict_proba(feats)
    score = _score(p)

    caps: list[str] = []
    cap_values: list[int] = []
    needs_review = False

    # Check injection from parameter or extraction
    is_injection = injection or (extraction is not None and "injection_attempt" in extraction.red_flags)
    if is_injection:
        caps.append("injection_attempt")
        cap_values.append(min(69, hot_t - 1))
        needs_review = True

    if extraction is not None:
        flags = set(extraction.red_flags)
        for f in ("scam_phishing", "abusive", "gibberish"):
            if f in flags:
                caps.append(f)
                cap_values.append(warm_t - 1)
                needs_review = True

        if extraction.intent == "spam":
            caps.append("spam")
            cap_values.append(warm_t - 1)
            # rules-detected spam has needs_review=False

        if extraction.intent == "support":
            caps.append("support")
            cap_values.append(min(69, hot_t - 1))
            # support has needs_review=False

    if cap_values:
        score = min(score, *cap_values)

    factors: list[tuple[float, str]] = []
    ref = getattr(scorer, "reference", None)
    if ref:
        for g, cols in GROUPS.items():
            alt = dict(feats)
            for c in cols:
                alt[c] = ref[c]
            delta = _score(p) - _score(scorer.predict_proba(alt))
            if delta != 0:
                factors.append((abs(delta), f"{_describe(g, feats, resolved)} ({delta:+d})"))
    top = [t for _, t in sorted(factors, reverse=True)[:3]]
    return ScoreResult(score, to_label(score, hot_t, warm_t), p["hot"], top, caps=caps, needs_review=needs_review)


def evaluate(seed: int = 11, n: int = 8000) -> dict:
    """Pipeline-validation report: metrics, noise/missingness sweeps, gap to the oracle rule."""
    out: dict = {"caveat": "synthetic labels: validates the pipeline only"}
    X, y, oracle = generate(n, seed, return_oracle=True)
    Xtr, Xte, ytr, yte, _otr, ote = train_test_split(X, y, oracle, test_size=0.3, random_state=seed, stratify=y)
    pipe = _pipe("lr").fit(Xtr, ytr)
    hot = list(pipe.classes_).index("hot")
    pr = pipe.predict_proba(Xte)[:, hot]
    out["auc_hot"] = float(roc_auc_score(yte == "hot", pr))
    out["oracle_auc_hot"] = float(roc_auc_score(yte == "hot", ote))
    out["gap_to_oracle"] = out["oracle_auc_hot"] - out["auc_hot"]
    out["macro_f1"] = float(f1_score(yte, pipe.predict(Xte), average="macro"))
    sweeps = {}
    for flip in (0.0, 0.05, 0.10, 0.20):
        a, b = generate(n, seed, flip=flip)
        p = _pipe("lr").fit(a.iloc[: n // 2], b.iloc[: n // 2])
        sweeps[f"label_noise_{int(flip * 100)}"] = float(roc_auc_score(b.iloc[n // 2:] == "hot", p.predict_proba(a.iloc[n // 2:])[:, list(p.classes_).index("hot")]))
    for miss in (0.0, 0.25, 0.5):
        a, b = generate(n, seed, missing=miss)
        p = _pipe("lr").fit(a.iloc[: n // 2], b.iloc[: n // 2])
        sweeps[f"missing_{int(miss * 100)}"] = float(roc_auc_score(b.iloc[n // 2:] == "hot", p.predict_proba(a.iloc[n // 2:])[:, list(p.classes_).index("hot")]))
    out["sweeps_auc_hot"] = sweeps
    out["plausible"] = 0.75 <= out["auc_hot"] <= 0.97 and not math.isnan(out["auc_hot"])
    return out
