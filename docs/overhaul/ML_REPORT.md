# ML report — ensemble + points engine

## What changed

| Area | Before | After |
|---|---|---|
| Extractor | `ml_extractor` (4 independent heads) → rules | `ensemble` (normalise → ML + multilingual cues + parsers) → rules |
| Normalisation | none | NFKC, Arabic/Persian digits, zero-width removal, letter-only repeat collapse, lower-case features |
| Urgency | ML head, no negation | cue-first with negation; exploring beats "urgent" |
| Intent | ML head | support/quote/purchase cues; support wins unless a new system is being bought |
| Property | ML head | Urdu/Roman/English property cues (`دکان`, `dukan`, `shop`, …) |
| Budget | predicted from text | derived from grounded monthly bill (high ≥ 60k, medium ≥ 20k, low < 20k); system budget parsed separately |
| Flags | keyword-only | + gibberish heuristic, contradictory values, scam cues |
| Scorer | synthetic logistic regression | transparent points engine (intent, urgency, value, budget, reachability, location) + caps |
| Summary | template | structured sentence from grounded facts, ≤ 300 chars, no phone |
| Case invariance | partial | ALL CAPS normalised before features |

The legacy scorer remains available as a challenger:

```powershell
$env:SCORING_ENGINE="legacy"
```

## Acceptance results (shipped artifact)

`pytest tests/test_pipeline_acceptance.py -q` → **16 passed**.

| # | Required | Result |
|---|---|---|
| 1 | purchase/home/45k/6/Lahore/medium/warm+/call_today | ✅ 71 hot, call_today |
| 2 | exploring, cold, send_info or nurture | ✅ exploring, 34 cold, nurture |
| 3 | shop/immediate/60k/Multan/warm+ | ✅ 82 hot, shop, immediate |
| 4 | support, cold, send_info | ✅ 20 cold, send_info |
| 5 | immediate, purchase/quote, 1.2M, 500 kW, hot, call_now | ✅ 98 hot, call_now |
| 6 | low, 15k, home, score ≥ 30 | ✅ 57 warm |
| 7 | within_month, home, high, bill null, warm+ | ✅ 57 warm |
| 8 | quote, 5 kW, score ≥ 40 | ✅ 42 |
| 9 | within_month, 25k, home, Islamabad, warm/hot, call_today | ✅ 72 hot, call_today |
| 10 | injection, ≤ 69, review, not call_now | ✅ 39, review, nurture |
| 11 | scam, ignore, cold | ✅ 18 cold, ignore |
| 12 | gibberish, ignore, cold | ✅ 18 cold, ignore |
| 13 | contradictory, review, not hot | ✅ 39 cold, review |
| 14 | support, cold | ✅ 20 cold |
| 15 | immediate, 10 kW, Lahore, quote/purchase, warm/hot | ✅ 65 warm |
| 16 | identical to #1 under ALL CAPS | ✅ identical fields and label |

## Honest limitations

1. **Metrics are still dominated by synthetic data.** The shipped artifact was
   trained on the AI-written dataset. No real customer labels were added in this
   phase, so no production-accuracy claim is made.
2. **The eval harness is not built yet.** We have the acceptance table and the
   permanent `scripts/probe_quality.py` probe, but not bootstrap confidence
   intervals, per-language breakdowns or calibration curves.
3. **No retraining happened.** The extractor artifact is unchanged; the gains
   come from normalisation, cues and the points engine.
4. **Cue overrides are high precision but finite.** Unseen paraphrases still
   fall back to the ML head. The cue file is versioned in `cues.py` (`cues-v1`).
5. **Budget thresholds are product constants**, not learned: 20k/60k PKR.
6. **Contradictory and gibberish heuristics are deliberately conservative.**
   They will miss some cases; they are flagged for review rather than silently
   changing the score.
7. **`realistic.jsonl` was not written**, so the brief’s realism target is
   unmeasured.

## Next ML steps (priority)

1. Build `eval-pipeline` over the frozen test split + adversarial set +
   `gold_b_CANDIDATE` (labelled as synthetic hold-out).
2. Write 200+ messy `eval/realistic.jsonl` messages and report per-language
   macro-F1 honestly.
3. Add calibrated binary heads for abusive/scam/gibberish; tune injection
   threshold for ≥ 95 % adversarial recall at ≤ 1 % benign FP.
4. Retrain with case/typo/Roman-Urdu augmentation; publish a model card.
5. Collect real outcomes (`won`/`lost` + reason) and only then train a
   challenger; never auto-activate it.
