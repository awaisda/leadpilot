"""Phone normalisation. is_possible_number alone is NOT enough (12345 passes it)."""
from __future__ import annotations

import phonenumbers
from phonenumbers import PhoneNumberType as T

_ALLOWED = {T.FIXED_LINE, T.MOBILE, T.FIXED_LINE_OR_MOBILE}


class InvalidPhone(ValueError):
    pass


def normalize_phone(raw: str, region: str = "PK") -> str:
    try:
        num = phonenumbers.parse(raw, region)
    except phonenumbers.NumberParseException as e:
        raise InvalidPhone("unparseable phone number") from e
    if not phonenumbers.is_valid_number(num):
        raise InvalidPhone("not a valid phone number")
    if phonenumbers.number_type(num) not in _ALLOWED:
        raise InvalidPhone("only mobile and fixed-line numbers are accepted")
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
