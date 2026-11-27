"""Indian mobile number normalisation — same rule as the inbound receptionist."""
import re


def normalize_phone(raw) -> str | None:
    """Normalise an Indian mobile number to 10 digits, or None if invalid.

    Strips spaces/punctuation and a leading +91, 91 or 0 prefix.
    """
    if raw is None:
        return None
    digits = re.sub(r"\D", "", str(raw))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        return digits
    return None
