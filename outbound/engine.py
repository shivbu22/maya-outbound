"""Campaign engine + the simulated call driver.

SIMULATION ONLY: `SimulatedCallDriver` is the only driver in this repo.
There is deliberately no telephony driver — the engine talks to a driver
interface, and nothing here can reach a real phone network.
"""
from dataclasses import dataclass
from datetime import datetime, timezone

from .brain import ScriptedBrain, SimulatedCustomer
from .consent import REASON_DUPLICATE, evaluate_lead
from .phones import normalize_phone

FINAL_OUTCOMES = ("booked", "callback_requested", "not_interested", "handoff_to_owner")


@dataclass
class CampaignConfig:
    max_attempts: int = 2
    retry_gap_seconds: int = 3600
    topic: str = ""


class SimulatedCallDriver:
    """Stands in for the phone network. Deterministic per lead persona."""

    def attempt_connect(self, lead: dict, attempt_number: int) -> bool:
        persona = (lead or {}).get("persona") or "books"
        if persona == "no_answer":
            return False
        if persona == "no_answer_then_books":
            return attempt_number >= 2
        return True

    def make_customer(self, lead: dict) -> SimulatedCustomer:
        return SimulatedCustomer(lead)


class CampaignEngine:
    def __init__(self, store, business, config: CampaignConfig = None, driver=None):
        self.store = store
        self.business = business or {}
        self.config = config or CampaignConfig()
        self.driver = driver or SimulatedCallDriver()

    # -- import ------------------------------------------------------------
    def import_leads(self, leads, do_not_call=()):
        """Bulk import through the consent gate.

        Returns {"accepted": [...stored lead rows...],
                 "rejected": [{"lead": <input>, "reason": <why>}, ...]}
        """
        dnc = self.store.add_dnc(
            [n for n in (normalize_phone(x) for x in do_not_call) if n])
        # Dedupe by normalised phone: a number already in the store (any
        # status) is never queued twice — that would double-call the lead
        # and could double-book an appointment. Phones accepted earlier in
        # this same batch join the seen set, so a repeated row inside one
        # file is rejected as a duplicate too.
        seen = {row.get("phone") for row in self.store.leads()}
        seen.discard(None)
        accepted, rejected = [], []
        for lead in leads or []:
            phone_norm = (normalize_phone(lead.get("phone"))
                          if isinstance(lead, dict) else None)
            if phone_norm is not None and phone_norm in seen:
                rejected.append({"lead": lead, "reason": REASON_DUPLICATE})
                continue
            ok, reason, phone = evaluate_lead(lead, dnc)
            if not ok:
                rejected.append({"lead": lead, "reason": reason})
                continue
            row = {
                "name": (lead.get("name") or "").strip(),
                "phone": phone,
                "interest": lead.get("interest", ""),
                "persona": lead.get("persona", ""),
                "preferred_when": lead.get("preferred_when", ""),
                "consent": True,
                "status": "queued",
                "attempts": 0,
                "outcome": None,
            }
            self.store.add_lead(row)
            seen.add(phone)
            accepted.append(row)
        return {"accepted": accepted, "rejected": rejected}

    # -- calling -------------------------------------------------------------
    def _run_conversation(self, lead):
        brain = ScriptedBrain(self.business, lead, topic=self.config.topic)
        customer = self.driver.make_customer(lead)
        brain.start()
        outcome = None
        while outcome is None:
            _line, outcome = brain.step(customer.reply())
        transcript = "\n".join(brain.transcript_lines)
        return brain, outcome, transcript

    def run(self, sleeper=None):
        """Run the simulation over all queued leads. Returns metrics.

        `sleeper` (callable taking seconds) is invoked with the retry gap
        before a retry; the default is None = simulation records the gap
        on the call record but does not actually wait.
        """
        for lead in self.store.queued_leads():
            attempts = int(lead.get("attempts") or 0)
            final_outcome = None
            while attempts < self.config.max_attempts:
                attempts += 1
                ts = datetime.now(timezone.utc).isoformat()
                answered = self.driver.attempt_connect(lead, attempts)
                if not answered:
                    will_retry = attempts < self.config.max_attempts
                    self.store.add_call({
                        "ts": ts, "phone": lead["phone"], "name": lead.get("name", ""),
                        "attempt": attempts, "answered": False,
                        "outcome": "no_answer", "transcript": "",
                        "retry_gap_seconds": self.config.retry_gap_seconds if will_retry else None,
                    })
                    final_outcome = "no_answer"
                    if will_retry and sleeper is not None:
                        sleeper(self.config.retry_gap_seconds)
                    continue
                brain, outcome, transcript = self._run_conversation(lead)
                self.store.add_call({
                    "ts": ts, "phone": lead["phone"], "name": lead.get("name", ""),
                    "attempt": attempts, "answered": True,
                    "outcome": outcome, "transcript": transcript,
                    "retry_gap_seconds": None,
                })
                final_outcome = outcome
                if outcome == "booked":
                    self.store.add_appointment({
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "name": lead.get("name", ""),
                        "phone": lead["phone"],
                        "when": brain.booking_when or brain.proposed_slot,
                        "topic": brain.topic,
                        "transcript": transcript,
                    })
                break  # any answered outcome is final
            self.store.update_lead(lead["phone"], status="done",
                                   attempts=attempts, outcome=final_outcome)
        return compute_metrics(self.store)


def compute_metrics(store):
    calls = store.calls()
    leads = store.leads()
    attempts = len(calls)
    contacts = sum(1 for c in calls if c.get("answered"))
    outcomes = {}
    for lead in leads:
        if lead.get("status") == "done" and lead.get("outcome"):
            outcomes[lead["outcome"]] = outcomes.get(lead["outcome"], 0) + 1
    return {
        "attempts": attempts,
        "contacts": contacts,
        "contact_rate": round(contacts / attempts, 4) if attempts else 0.0,
        "booked": outcomes.get("booked", 0),
        "outcomes": outcomes,
        "leads_total": len(leads),
        "leads_completed": sum(1 for l in leads if l.get("status") == "done"),
        "leads_queued": sum(1 for l in leads if l.get("status") == "queued"),
        "appointments": len(store.appointments()),
    }
