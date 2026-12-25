"""Phone numbers: validated per country and stored in one international format (E.164, e.g. +201001234567).

Uses Google's libphonenumber rules (`phonenumbers`), so a number is accepted only when its
length and prefix are valid for its country — not just "some digits".
"""

import re

import phonenumbers

E164_PATTERN = r"^\+[1-9][0-9]{6,14}$"
DEFAULT_REGION = "EG"  # used only for old data without a country code (PrimeBitWeb is in Egypt)


class InvalidPhone(ValueError):
    pass


def normalize_phone(value: str, region: str | None = None) -> str:
    """Return the E.164 form of `value` or raise InvalidPhone.

    `value` may be international (+20 100 123 4567 or 0020…) or national together with
    `region` (ISO 3166 two-letter code, e.g. "EG" with 0100 123 4567).
    """
    raw = value.strip()
    if raw.startswith("00"):
        raw = "+" + raw[2:]
    if not re.fullmatch(r"\+?[0-9 ()\-.]{4,30}", raw):
        raise InvalidPhone("Phone numbers may only contain digits, spaces, dashes and brackets")
    if not raw.startswith("+") and not region:
        raise InvalidPhone("Choose the country code")
    try:
        number = phonenumbers.parse(raw, None if raw.startswith("+") else region.upper())
    except phonenumbers.NumberParseException:
        raise InvalidPhone("This is not a phone number") from None
    if not phonenumbers.is_valid_number(number):
        country = phonenumbers.region_code_for_country_code(number.country_code)
        raise InvalidPhone(f"This number is not valid for country code +{number.country_code} ({country})")
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def phone_digits_for_search(q: str) -> str | None:
    """Digits to look for in stored E.164 numbers, or None when the text is not phone-like.

    A national leading 0 is dropped ("0100 123" finds +20100123…).
    """
    if not re.fullmatch(r"[+0-9 ()\-.]+", q.strip()):
        return None
    digits = re.sub(r"\D", "", q)
    if q.strip().startswith("00"):
        digits = digits[2:]
    digits = digits.lstrip("0")
    return digits if len(digits) >= 3 else None
