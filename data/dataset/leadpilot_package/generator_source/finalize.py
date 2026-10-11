# -*- coding: utf-8 -*-
import os, json, hashlib, shutil, re, collections, random
import numpy as np, pandas as pd
import build as B
from build import *
from adv import build_adv
OUT = "/home/claude/out"; DS = f"{OUT}/leadpilot_package/dataset"; GOLD = f"{OUT}/leadpilot_package/gold_candidate"; REV = f"{OUT}/leadpilot_package/review_csv_copy"
shutil.rmtree(OUT, ignore_errors=True)
for d in (DS, GOLD, REV): os.makedirs(d)
SIZES = [("train", 6200), ("val", 1300), ("test", 1300)]
main = B.build(SIZES, seed=7)
seen = set(KEYF(m) for m in main.message)
# ---- gold candidate: phrase-held-out partition (never used by train/val/test), same notebook gates
cand = gen_candidates(700, "gold", 424242, seen); gdf = to_df(cand); gdf["split"] = "gold"
allx = pd.concat([main, gdf], ignore_index=True); keep, _ = dedupe(allx, thr=.75)
gold = keep[keep.split == "gold"].head(420).reset_index(drop=True)
adv = pd.DataFrame(build_adv(seen))
def lst(x): return list(x) if isinstance(x, (list, tuple)) else []
def rec(r, pid):
    lg = r["language"]; lg = None if lg in ("unknown", "", None) else lg
    if lg == "mixed":                                                  # notebook definition: >=20% of words in each language; otherwise the dominant language
        d = detect_language(preprocess(r["message"])[0]); lg = d if d in ("en", "roman_ur", "ur") else lg
    c = lambda v: None if (v is None or (isinstance(v, float) and np.isnan(v))) else v
    return {"id": pid, "message": r["message"], "language": lg, "intent": r["intent"], "urgency": r["urgency"], "property_type": r["property_type"], "budget_signal": r["budget_signal"],
            "monthly_bill_pkr": None if c(r["monthly_bill_pkr"]) is None else int(r["monthly_bill_pkr"]), "system_size_kw": None if c(r["system_size_kw"]) is None else float(r["system_size_kw"]),
            "city": c(r["city"]), "red_flags": lst(r["red_flags"]), "row_type": r.get("row_type", "")}
files = {}
for sp in ("train", "val", "test"):
    d = main[main.split == sp].sample(frac=1, random_state=11).reset_index(drop=True)
    recs = [rec(r, f"{sp}-{i + 1:05d}") for i, r in d.iterrows()]; files[sp] = recs
    with open(f"{DS}/{sp}.jsonl", "w", encoding="utf-8") as f:
        for x in recs: f.write(json.dumps(x, ensure_ascii=False) + "\n")
    pd.DataFrame([{**x, "red_flags": ";".join(x["red_flags"])} for x in recs]).to_csv(f"{REV}/{sp}.csv", index=False, encoding="utf-8-sig")
# adversarial + gold + tiers + checksum
arecs = [rec({**r, "row_type": "adversarial"}, f"adv-{i + 1:04d}") for i, r in adv.iterrows()]
pd.DataFrame([{**x, "red_flags": ";".join(x["red_flags"])} for x in arecs]).drop(columns=["row_type"]).to_csv(f"{DS}/adversarial.csv", index=False, encoding="utf-8-sig")
grecs = [rec(r, f"gold-{i + 1:04d}") for i, r in gold.iterrows()]
pd.DataFrame([{**{k: x[k] for k in ("message", "language", "intent", "urgency", "property_type", "monthly_bill_pkr", "system_size_kw", "city")}, "red_flags": ";".join(x["red_flags"])} for x in grecs]).to_csv(f"{GOLD}/gold_b_CANDIDATE.csv", index=False, encoding="utf-8-sig")
pd.DataFrame([{"city": c, "tier": v[0]} for c, v in CITIES.items()]).to_csv(f"{DS}/city_tiers.csv", index=False)
sha = hashlib.sha256(open(f"{DS}/test.jsonl", "rb").read()).hexdigest(); open(f"{DS}/test_sha256.txt", "w").write(f"{sha}  test.jsonl\n")
json.dump({"train": len(files["train"]), "val": len(files["val"]), "test": len(files["test"]), "adversarial_rows": len(arecs), "gold_candidate_rows": len(grecs)}, open(f"{DS}/split_manifest.json", "w"))
pd.to_pickle({"files": files, "adv": arecs, "gold": grecs}, "/home/claude/ds/final.pkl")
print({k: len(v) for k, v in files.items()}, len(arecs), len(grecs))
