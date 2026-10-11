"""Template for plugging YOUR model in as Python code (adapter: custom_inprocess).

    EXTRACTOR_CHAIN=custom_inprocess,rules
    CUSTOM_EXTRACTOR=examples.custom_extractor_example:MyExtractor

Rules: no-argument constructor (load weights there, once); extract() returns an Extraction or a dict with the 12 fields.
This demo does not use a model: it only shows the shape. Replace the body of extract() with your model call."""
from leadpilot.ai.base import ExtractionContext
from leadpilot.ai.fallback import RulesExtractor


class MyExtractor:
    version = "demo-0"

    def __init__(self):
        self._rules = RulesExtractor()  # e.g. self.model = load_my_model("path/to/weights")

    def extract(self, text: str, ctx: ExtractionContext) -> dict:
        base = self._rules.extract(text, ctx).model_dump()
        # your model's output goes here; return the same 12 keys (see leadpilot/schemas.py: Extraction)
        return base
