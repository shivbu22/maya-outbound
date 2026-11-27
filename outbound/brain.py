"""Conversation brains.

One interface (`ConversationBrain`): `start()` returns Maya's opening line,
`step(customer_reply)` returns (maya_line, outcome_or_None).

The shipped brain is `ScriptedBrain` — a deterministic state machine, fully
mockable in tests. `LLMBrain` defines the LLM-backed interface but is NOT
shipped: its methods raise NotImplementedError.
"""
from typing import Protocol, runtime_checkable

OUTCOMES = ("booked", "callback_requested", "not_interested",
            "no_answer", "handoff_to_owner")

MAX_STEPS = 8


@runtime_checkable
class ConversationBrain(Protocol):
    def start(self) -> str: ...
    def step(self, customer_reply: str): ...


def _has(text: str, *phrases: str) -> bool:
    return any(p in text for p in phrases)


def classify_reply(reply: str) -> str:
    """Classify a customer reply into an intent (deterministic keywords)."""
    t = (reply or "").strip().lower()
    if not t:
        return "no_answer"
    if _has(t, "real person", "human", "owner", "someone real", "actual person"):
        return "handoff"
    if _has(t, "not interested", "no thanks", "don't call", "do not call",
            "stop calling", "not interested."):
        return "not_interested"
    if _has(t, "call later", "call back", "callback", "busy", "later please"):
        return "callback"
    if _has(t, "price", "cost", "how much", "expensive", "charge"):
        return "objection"
    if _has(t, "book", "tomorrow", "today", "monday", "tuesday", "wednesday",
            "thursday", "friday", "saturday", "sunday", "am", "pm"):
        return "booking"
    if _has(t, "yes", "interested", "sure", "ok", "okay", "sounds good", "tell me"):
        return "positive"
    if _has(t, "no", "nope"):
        return "not_interested"
    return "unclear"


class ScriptedBrain:
    """Deterministic state machine:
    greeting -> pitch -> objection handling -> booking offer -> close."""

    def __init__(self, business: dict, lead: dict, topic: str = ""):
        self.business = business or {}
        self.lead = lead or {}
        self.topic = topic or self.lead.get("interest") or "our services"
        self.proposed_slot = self.lead.get("preferred_when") or "tomorrow 11:00 AM"
        self.state = "greeting"
        self.outcome = None
        self.booking_when = None
        self.steps = 0
        self._pitch_repeats = 0
        self.transcript_lines = []

    # -- helpers ---------------------------------------------------------
    def _say(self, line: str) -> str:
        self.transcript_lines.append(f"Maya: {line}")
        return line

    def _close(self, outcome: str, line: str):
        self.state = "close"
        self.outcome = outcome
        return self._say(line), outcome

    # -- interface ---------------------------------------------------------
    def start(self) -> str:
        name = self.lead.get("name") or "there"
        biz = self.business.get("name") or "our team"
        services = self.business.get("services") or []
        services_text = ", ".join(str(s) for s in services) if isinstance(services, list) else str(services)
        self.state = "pitch"
        return self._say(
            f"Hello {name}, this is Maya calling from {biz}. "
            f"We help businesses with {services_text}. "
            f"Do you have a minute to hear how it could help you?"
        )

    def step(self, customer_reply: str):
        if self.state == "close":
            return "", self.outcome
        self.steps += 1
        self.transcript_lines.append(f"Customer: {customer_reply}")
        intent = classify_reply(customer_reply)

        if intent == "handoff":
            return self._close("handoff_to_owner",
                               "Of course. I'll flag this for the owner and they will call you back shortly.")
        if intent == "not_interested":
            return self._close("not_interested",
                               "No problem at all. Thanks for your time, and we won't call again about this.")
        if intent == "callback":
            return self._close("callback_requested",
                               "Sure, I'll note that and we'll call back at a better time. Thank you!")

        if self.steps >= MAX_STEPS:
            return self._close("handoff_to_owner",
                               "Let me have the owner continue this conversation with you directly.")

        if self.state == "pitch":
            if intent == "objection":
                self.state = "booking_offer"
                return self._say(
                    "Pricing depends on your exact requirements, so I never quote a figure on a call. "
                    f"The owner can walk you through it in a short meeting — shall I book {self.proposed_slot}?"
                ), None
            if intent in ("positive", "booking"):
                self.state = "booking_offer"
                return self._say(
                    f"Great! I can book a short meeting to discuss {self.topic} at {self.proposed_slot}. "
                    "Shall I confirm that slot for you?"
                ), None
            # unclear: re-pitch once, then move to the booking offer
            self._pitch_repeats += 1
            if self._pitch_repeats >= 2:
                self.state = "booking_offer"
                return self._say(
                    f"I can book a short meeting at {self.proposed_slot} and the owner will explain everything. Shall I confirm it?"
                ), None
            return self._say(
                f"In short: we set up {self.topic} for businesses like yours, end to end. Would a short meeting help?"
            ), None

        if self.state == "booking_offer":
            if intent in ("booking", "positive"):
                self.booking_when = self.proposed_slot
                return self._close("booked",
                                   f"Done! I've booked {self.proposed_slot} to discuss {self.topic}. "
                                   "We'll confirm on your phone shortly. Thank you!")
            if intent == "objection":
                return self._say(
                    "The owner will cover exact pricing in the meeting — there is no charge for the meeting itself. "
                    f"Shall I confirm {self.proposed_slot}?"
                ), None
            # unclear at the offer: repeat the offer once, stay in state
            return self._say(f"Shall I confirm {self.proposed_slot} for the meeting?"), None

        # fallback (should not happen)
        return self._close("handoff_to_owner",
                           "Let me have the owner continue this conversation with you directly.")


class LLMBrain:
    """LLM-backed brain — interface defined, NOT shipped in this version.

    A future implementation would generate each Maya line with a local LLM
    behind this same start()/step() contract. Until then, constructing a
    conversation with it is an explicit error, never a silent fallback.
    """

    def __init__(self, business: dict, lead: dict, topic: str = ""):
        self.business = business or {}
        self.lead = lead or {}
        self.topic = topic

    def start(self) -> str:
        raise NotImplementedError(
            "LLMBrain is an interface only in this version; use ScriptedBrain.")

    def step(self, customer_reply: str):
        raise NotImplementedError(
            "LLMBrain is an interface only in this version; use ScriptedBrain.")


class SimulatedCustomer:
    """Deterministic scripted customer, driven by the lead's `persona`.

    Personas: books, not_interested, callback, handoff,
    objection_then_books, no_answer, no_answer_then_books.
    (No-answer behaviour is decided by the call driver, not here.)
    """

    REPLIES = {
        "books": ["Yes, I'm interested", "Yes, book it please"],
        "not_interested": ["Not interested, thanks"],
        "callback": ["I'm busy right now, call later please"],
        "handoff": ["Can I speak to a real person?"],
        "objection_then_books": ["How much does it cost?", "Ok, book it"],
        "no_answer_then_books": ["Yes, I'm interested", "Yes, book it please"],
    }

    def __init__(self, lead: dict):
        self.lead = lead or {}
        self.persona = self.lead.get("persona") or "books"
        self._replies = list(self.REPLIES.get(self.persona, self.REPLIES["books"]))
        self._idx = 0

    def reply(self) -> str:
        if self._idx < len(self._replies):
            text = self._replies[self._idx]
            self._idx += 1
            return text
        return "Ok"
