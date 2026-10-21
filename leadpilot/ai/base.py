from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..schemas import Extraction

ERROR_KINDS = ("timeout", "connection", "server_error", "too_large", "bad_json",
               "schema_invalid", "validation_error", "model_unavailable", "refused")


class ProviderError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        assert kind in ERROR_KINDS, kind
        self.kind = kind
        self.detail = detail
        super().__init__(f"{kind}: {detail}" if detail else kind)


@dataclass(frozen=True)
class ExtractionContext:
    city: str | None = None
    bill_band: str | None = None
    property_type: str | None = None


class Extractor(Protocol):
    name: str
    version: str

    def extract(self, text: str, ctx: ExtractionContext) -> Extraction: ...
