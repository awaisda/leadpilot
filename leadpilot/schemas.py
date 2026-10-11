"""Pydantic models: the model-output contract (Extraction) and the intake contract (LeadIn)."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1"

Language = Literal["en", "ur", "roman_ur", "mixed"]
Intent = Literal["purchase", "quote_request", "information", "support", "spam", "other"]
Urgency = Literal["immediate", "within_month", "exploring", "unknown"]
Budget = Literal["high", "medium", "low", "not_stated"]
PropertyExt = Literal["home", "shop", "factory", "farm", "unknown"]
RedFlag = Literal["injection_attempt", "abusive", "gibberish", "contradictory", "off_topic", "scam_phishing"]
Action = Literal["call_now", "call_today", "send_info", "nurture", "ignore"]
Confidence = Literal["high", "medium", "low"]

# fields whose string values must be lower-cased before validation
ENUM_FIELDS = ("language", "intent", "urgency", "budget_signal", "property_type", "suggested_action", "confidence")


class Extraction(BaseModel):
    """What a model must return. All 12 fields required; two are nullable numbers."""

    model_config = ConfigDict(extra="forbid")

    language: Language
    intent: Intent
    urgency: Urgency
    budget_signal: Budget
    property_type: PropertyExt
    monthly_bill_pkr: int | None = Field(description="Monthly electricity bill in PKR if stated, else null", ge=0, le=5_000_000)
    system_size_kw: float | None = Field(description="Requested system size in kW if stated, else null", ge=0, le=5000)
    city: str = Field(description="City named in the text, or empty string", max_length=60)
    red_flags: list[RedFlag]
    summary: str = Field(description="Two short sentences in English", max_length=300)
    suggested_action: Action
    confidence: Confidence


PropertyForm = Literal["home", "shop", "factory", "farm"]
BillBand = Literal["under_10k", "10_20k", "20_40k", "40_80k", "over_80k"]
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class LeadIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=3, max_length=40)
    email: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=60)
    property_type: PropertyForm | None = None
    bill_band: BillBand | None = None
    message: str = Field(min_length=1, max_length=2000)
    consent: bool
    website: str = ""  # honeypot

    @field_validator("email", "city", "property_type", "bill_band", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("email")
    @classmethod
    def _email_ok(cls, v):
        if v is not None and not _EMAIL.match(v):
            raise ValueError("invalid email")
        return v

    @field_validator("consent")
    @classmethod
    def _consent_true(cls, v):
        if v is not True:
            raise ValueError("consent is required")
        return v
