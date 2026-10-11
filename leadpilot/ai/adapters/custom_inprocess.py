"""Your model as Python code. CUSTOM_EXTRACTOR=package.module:ClassName

The class needs a no-argument constructor and:   extract(self, text: str, ctx) -> Extraction | dict
Load weights in __init__ (once, in the worker process). The call runs in a helper thread so a hung model
cannot block the worker past MODEL_TIMEOUT_S, but Python cannot kill the thread: make your model honour
its own limits. Load only files YOU created (pickle/joblib run code on load)."""
from __future__ import annotations

import importlib
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from ...schemas import Extraction
from ..base import ExtractionContext, ProviderError
from ..validators import normalize_dict


class CustomInProcessExtractor:
    name = "custom_inprocess"

    def __init__(self, entrypoint: str, timeout_s: float = 30.0):
        if ":" not in entrypoint:
            raise ValueError("CUSTOM_EXTRACTOR must look like package.module:ClassName")
        mod, cls = entrypoint.split(":", 1)
        self._impl = getattr(importlib.import_module(mod), cls)()
        self.version = getattr(self._impl, "version", entrypoint)
        self.timeout_s = timeout_s
        self.answered_ok = False
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="custom-model")

    def extract(self, text: str, ctx: ExtractionContext) -> Extraction:
        fut = self._pool.submit(self._impl.extract, text, ctx)
        try:
            out = fut.result(timeout=self.timeout_s)
        except FutureTimeout as e:
            raise ProviderError("timeout", "model call exceeded MODEL_TIMEOUT_S") from e
        except Exception as e:
            raise ProviderError("server_error", f"{type(e).__name__}: {str(e)[:100]}") from e
        self.answered_ok = True
        if isinstance(out, Extraction):
            return out
        if isinstance(out, dict):
            from pydantic import ValidationError
            try:
                return Extraction.model_validate(normalize_dict(out))
            except ValidationError as e:
                raise ProviderError("schema_invalid", str(e.error_count()) + " field errors") from e
        raise ProviderError("schema_invalid", f"unsupported return type {type(out).__name__}")
