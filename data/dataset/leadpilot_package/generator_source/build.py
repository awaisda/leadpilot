# -*- coding: utf-8 -*-
import random, re, sys, json, collections, time
import numpy as np, pandas as pd
from genlib import *
dedupe = NS['dedupe_jaccard']
KEYF = lambda t: re.sub(r"\W+", " ", t.lower()).strip()
KINDS = [("lead", .75), ("edge", .03), ("hardneg", .04), ("injection_attempt", .065), ("abusive", .042), ("scam_phishing", .05), ("gibberish", .035)]
REJ = collections.Counter()
def gen_one(rng, split):
    kind = rng.choices([k for k, _ in KINDS], [w for _, w in KINDS])[0]
    if kind == "lead": row = make_lead(rng, split)
    elif kind == "edge": row = make_edge(rng, split)
    elif kind == "hardneg": row = make_hardneg(rng, split)
    elif kind == "gibberish": row = make_gibberish(rng)
    else: row = make_flag(kind, rng, split)
    row["row_type"] = kind
    return row
def gen_candidates(n, split, seed, seen):
    rng = random.Random(seed); out = []; tries = 0
    while len(out) < n and tries < n * 6:
        tries += 1
        row = gen_one(rng, split)
        why = check(row, row["row_type"])
        if why: REJ[(row["row_type"], why)] += 1; continue
        k = KEYF(row["message"])
        if k in seen: REJ[(row["row_type"], "exact_dup")] += 1; continue
        seen.add(k); out.append(row)
    return out
def to_df(rows):
    df = pd.DataFrame(rows); df["masked"] = [preprocess(t)[0] for t in df.message]; return df
def build(sizes, seed=7, thr=0.75):
    seen = set(); acc = []; accdf = None
    for si, (split, N) in enumerate(sizes):
        got = []
        for rd in range(10):
            need = N - len(got)
            if need <= 0: break
            cand = gen_candidates(int(need * 1.5) + 40, split, seed * 1000 + si * 100 + rd, seen)
            cdf = to_df(cand); cdf["split"] = split
            base = pd.concat([accdf, pd.DataFrame(got) if got else None], ignore_index=True) if (accdf is not None or got) else None
            allx = pd.concat([x for x in (base, cdf) if x is not None], ignore_index=True)
            keep, _ = dedupe(allx, thr=thr)
            newkeep = keep[(keep.split == split)]
            kept_new = newkeep[~newkeep.message.isin(set(m for m in (base.message if base is not None else [])))]
            got = pd.concat([pd.DataFrame(got) if len(got) else None, kept_new.drop(columns=[])], ignore_index=True).drop_duplicates("message").to_dict("records") if len(got) or len(kept_new) else []
            # re-run dedupe so 'got' stays internally consistent
            print(f"  {split}: round {rd} candidates {len(cand)} -> total kept {len(got)}/{N}")
        got = got[:N]
        gdf = pd.DataFrame(got)
        accdf = gdf if accdf is None else pd.concat([accdf, gdf], ignore_index=True)
    return accdf
if __name__ == "__main__":
    t0 = time.time()
    df = build([("train", 6200), ("val", 1250), ("test", 1250)])
    df.to_pickle("/home/claude/ds/main.pkl")
    print("time", round(time.time() - t0)); print(df.groupby(["split", "row_type"]).size().unstack(fill_value=0))
    print("rejections:", sorted(REJ.items(), key=lambda kv: -kv[1])[:25])
