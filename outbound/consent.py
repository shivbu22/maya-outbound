"""The consent gate.

A lead may enter the call queue ONLY if all three hold:
  1. consent is explicitly True (missing/False/anything else = no),
  2. the phone normalises to a valid 10-digit Indian mobile,
  3. the number is not on the campaign do-not-call list.

Rejections are returned with a machine-readable reason and are never queued.
"""
from .phones import normalize_phone

REASON_MISSING_CONSENT = "missing_consent"
REASON_INVALID_PHONE = "invalid_phone"
REASON_DO_NOT_CALL = "do_not_call"
REASON_DUPLICATE = "duplicate"


def evaluate_lead(lead: dict, dnc_numbers=()):
    """Return (accepted: bool, reason: str | None, normalized_phone: str | None).

    Consent is checked first: without consent we do not even consider
    queueing the number, whatever its shape.
    """
    if not isinstance(lead, dict):
        return False, REASON_INVALID_PHONE, None
    if lead.get("consent") is not True:
        return False, REASON_MISSING_CONSENT, None
    phone = normalize_phone(lead.get("phone"))
    if phone is None:
        return False, REASON_INVALID_PHONE, None
    dnc = {normalize_phone(n) for n in dnc_numbers}
    dnc.discard(None)
    if phone in dnc:
        return False, REASON_DO_NOT_CALL, phone
    return True, None, phone
