# LeadPilot AI dataset (built for LeadPilot_AI_Colab_v5.ipynb)

IMPORTANT, please read: this is **not real customer data and not human-collected**. Every message was written by Claude (an AI) from hand-authored
phrase banks in Roman Urdu, English and Urdu script, then assembled with a different slot for each fact (property, city, bill, kW, urgency...).
That is why the labels are exact. It is realistic in style (WhatsApp spelling, typos, code-switching, number formats) but real customers will phrase
things I did not think of. Use it to train and to test the pipeline; before you report accuracy to anyone, add real anonymised leads and get a human-labelled Gold-B.

## What is in the box
| path | what |
|---|---|
| dataset/train.jsonl, val.jsonl, test.jsonl | 6,200 / 1,300 / 1,300 labelled messages (the notebook picks them up by file name) |
| dataset/adversarial.csv | 377 distinct held-out security texts (286 injection incl. code/markup/obfuscation, 29 scam, 23 abuse, 25 off-topic, 14 implausible-number "contradictory") |
| dataset/city_tiers.csv | 81 cities with tiers (43 are not in the notebook's built-in list; the loader adds them) |
| dataset/test_sha256.txt | checksum of test.jsonl (the loader reports MATCH) |
| dataset/dataset_stats.json, split_manifest.json | counts |
| gold_candidate/gold_b_CANDIDATE.csv | 420 rows from phrase banks never used in train/val/test. NOT human gold (see below) |
| review_csv_copy/ | the same train/val/test as CSV for reading in Excel. Keep it out of the upload folder: the loader would read both copies |
| NOTEBOOK_SETTINGS.md | the 2 settings to change (ADD_SYNTHETIC=False, EXTRA_URGENCY_PHRASES) |
| LABEL_GUIDE.md | exact labelling rules |
| generator_source/ | the code, if you want more rows |

## How it was checked (all run with the notebook's own code on this folder)
* Loader cell 6B: all files accepted with no re-mapping; SHA-256 MATCH; 0 template-artifact rows; 0 conflicting duplicates; 0 near-duplicates; budget bands recovered as 15,000 / 60,000.
* Parsers vs labels: bill 1,947/1,947 exact, kW 994/994 exact, city 1,387/1,387 exact, 0 false extractions.
* No contradictions between a row's urgency label and the notebook's urgency cue regexes; no benign row triggers the injection regex.
* Leakage control: val/test rows are never near-duplicates (char-5-gram Jaccard > 0.75) of any earlier-split row. Roughly 45% of the core phrases in val and in test come from phrase pools that train never sees.
* The notebook's own TF-IDF baseline on val: intent 0.91, urgency 0.93, property_type 0.93, budget 0.85, red-flags 0.97 macro-F1 (mean 0.915). That is a baseline the transformer has to beat, and the data is not trivially solved.

## Known limits (honest list)
* Synthetic text, one author (me): style diversity is wide but not infinite. Real leads will be messier and the score on them will be lower.
* City appears in ~16% of messages, bill in ~22%, kW in ~11% (so the budget head learns from ~2,000 bill-bearing rows).
* The notebook's regex backup catches only ~40-60% of my injection phrasings (41% on val); the trained flag head has to do the rest. That is intended.
* The notebook's language router agrees with my language labels on 96.8% of val leads, partly because "mixed" follows the router's own 20%-each definition.
* gold_b_CANDIDATE.csv is useful as a harder, phrase-held-out check, but it was written by the same author as the training data, so it cannot replace a Gold-B labelled by real people.
  If you use it, rename it to gold_b.csv and call it a "synthetic hold-out" in any report.
