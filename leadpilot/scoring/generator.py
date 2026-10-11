"""Synthetic lead generator (versioned, seeded). Labels come from a documented rule plus noise,
so metrics measure pipeline correctness, NOT real-world conversion."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .features import FEATURES, PROPS

GENERATOR_VERSION = "v1"
WEIGHTS = {"bill": 0.35, "urgency": 0.30, "property": 0.15, "city": 0.10, "completeness": 0.10}
PROP_VALUE = {"factory": 1.0, "farm": 0.8, "shop": 0.6, "home": 0.4, "unknown": 0.4}
LABELS = ["cold", "warm", "hot"]


def generate(n: int, seed: int = 7, missing: float = 0.27, noise: float = 0.08, hidden: float = 0.10,
             flip: float = 0.05, return_oracle: bool = False):
    rng = np.random.default_rng(seed)
    bill = np.exp(rng.normal(np.log(25_000), 0.7, n))
    urg = rng.choice(4, n, p=[0.25, 0.25, 0.25, 0.25])
    bud = np.clip(np.round(np.log(bill / 5000) / np.log(40) * 3 + rng.normal(0, 0.7, n)), 0, 3).astype(int)
    prop = rng.choice(len(PROPS) - 1, n, p=[0.55, 0.2, 0.15, 0.10])  # unknown is only produced by missingness
    tier = rng.choice([1, 2, 3], n, p=[0.35, 0.35, 0.30])
    has_email = (rng.random(n) < 0.6).astype(float)
    miss_bill, miss_city, miss_prop = (rng.random(n) < missing for _ in range(3))
    present = 2 + (~miss_city) + (~miss_bill) + (~miss_prop)
    completeness = present / 5
    prop_names = np.array(PROPS[:-1])[prop]
    bill_norm = np.clip(np.log(bill / 5000) / np.log(40), 0, 1)
    latent = (WEIGHTS["bill"] * bill_norm + WEIGHTS["urgency"] * urg / 3
              + WEIGHTS["property"] * np.array([PROP_VALUE[p] for p in prop_names])
              + WEIGHTS["city"] * (3 - tier) / 2 + WEIGHTS["completeness"] * completeness)
    oracle = latent.copy()
    z = latent + rng.normal(0, noise, n) + rng.normal(0, hidden, n)
    hot_cut, warm_cut = np.quantile(z, 0.80), np.quantile(z, 0.45)
    y = np.where(z >= hot_cut, "hot", np.where(z >= warm_cut, "warm", "cold")).astype(object)
    flips = rng.random(n) < flip
    y[flips] = rng.choice(LABELS, flips.sum())
    shown_prop = np.where(miss_prop, "unknown", prop_names)
    df = pd.DataFrame({
        "log_bill": np.where(miss_bill, np.nan, np.log1p(bill)), "urgency": urg, "budget": bud,
        **{f"prop_{p}": (shown_prop == p).astype(float) for p in PROPS},
        "city_tier": np.where(miss_city, 3, tier), "completeness": completeness, "has_email": has_email,
    })[FEATURES]
    return (df, pd.Series(y, name="label"), oracle) if return_oracle else (df, pd.Series(y, name="label"))
