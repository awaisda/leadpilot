"""ML extractor adapter: wraps MLExtractor so it fits the Extractor chain protocol."""
from __future__ import annotations

import logging
from pathlib import Path

from ...schemas import Extraction
from ..base import ExtractionContext, Extractor, ProviderError

log = logging.getLogger("leadpilot.ai.adapters.ml_extractor")


class MLExtractorAdapter(Extractor):
    """Adapts the ML text classifier (scoring/ml_extractor.MLExtractor) to
    the Extractor interface used by the extractor chain.

    Raises ProviderError on any exception so the chain can fall through
    to the next adapter (ultimately the always-available RulesExtractor).
    """

    name = "ml_extractor"

    def __init__(self, artifact_path: str | Path):
        from ...scoring.ml_extractor import MLExtractor

        self._ml = MLExtractor(artifact_path)
        self.version = self._ml.version

    def extract(self, text: str, ctx: ExtractionContext | None = None) -> Extraction:
        from pydantic import ValidationError

        try:
            return self._ml.extract(text, ctx)
        except ValidationError as exc:
            log.error("MLExtractor validation error: %s", exc, exc_info=True)
            raise ProviderError("validation_error", str(exc)[:200]) from exc
        except Exception as exc:
            log.warning("MLExtractor failed: %s", exc)
            raise ProviderError("server_error", str(exc)[:200]) from exc
