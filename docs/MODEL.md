# Your model: fill this in (the code works with the defaults until you do)

| Question | Your answer |
| --- | --- |
| Model type (LLM, small LM, fine-tuned extractor, classifier) | |
| How it runs: local HTTP server (which one, which endpoint) or Python code (module:Class) | |
| Model name, size, quantization | |
| Licence (does it allow the software house's use?) | |
| Hardware used (CPU, RAM, GPU) and idle memory of the model process | |
| Typical reply time on your laptop | |
| Trained or tuned on Urdu and Roman Urdu? | |

## Pick the adapter

| Your model | Set in `.env` |
| --- | --- |
| Ollama (or any server speaking Ollama `/api/chat`) | `EXTRACTOR_CHAIN=custom_http,rules`, `CUSTOM_HTTP_DIALECT=ollama`, `CUSTOM_HTTP_URL=http://127.0.0.1:11434/api/chat`, `CUSTOM_HTTP_MODEL=<model name>` |
| llama.cpp server, vLLM, LM Studio (OpenAI-compatible) | `CUSTOM_HTTP_DIALECT=openai`, `CUSTOM_HTTP_URL=http://127.0.0.1:<port>/v1/chat/completions`, `CUSTOM_HTTP_MODEL=<name>` |
| Your own small API | `CUSTOM_HTTP_DIALECT=plain`. LeadPilot POSTs `{"text","city","bill_band","property_type"}`; your endpoint returns the 12-field JSON object |
| Python code (Hugging Face, ONNX, sklearn pipeline) | `EXTRACTOR_CHAIN=custom_inprocess,rules`, `CUSTOM_EXTRACTOR=package.module:ClassName` (see `examples/custom_extractor_example.py`) |

Every adapter must produce the 12 fields in `leadpilot/schemas.py` (`Extraction`). Whatever your model returns is parsed with `json.loads`, validated, repaired where safe (enum case, long text), and number-checked against the message text. If it fails for any reason, the rules extractor answers, so a lead is never lost.

## Your own scorer (optional)

The default scorer is trained on synthetic data and validates the pipeline only. To use your own, set `CUSTOM_SCORER_PATH=package.module:ClassName`. The class needs a `version` string and `predict_proba(features: dict) -> {"hot": p, "warm": p, "cold": p}`. The feature names are in `leadpilot/scoring/features.py` (`FEATURES`). Optional attribute `reference` (a dict of neutral values per feature) turns on the "Why this score" explanations.

## Check it before trusting it

1. `python -m leadpilot spike-a` runs your first adapter on 12 messages in `eval/spike_a.jsonl` and prints validity and latency.
2. Write your own labelled messages in `eval/golden/` (guide: `eval/labeling_guide.md`), then `python -m leadpilot eval-extraction --adapter custom_http --split dev`.
3. Keep the test split frozen: never tune prompts or models against it.
