import json
import os

import pytest
from fastapi.testclient import TestClient

from outbound.api import create_app
from outbound.brain import LLMBrain, ScriptedBrain, SimulatedCustomer, classify_reply
from outbound.consent import evaluate_lead
from outbound.engine import CampaignConfig, CampaignEngine, compute_metrics
from outbound.phones import normalize_phone

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def lead(**kw):
    base = {"name": "Test Sample", "phone": "9999999901", "consent": True,
            "interest": "a website", "persona": "books",
            "preferred_when": "tomorrow 11:00 AM"}
    base.update(kw)
    return base


# ---------------------------------------------------------------- phones
@pytest.mark.parametrize("raw,expected", [
    ("9999999901", "9999999901"),
    ("+91 99999 99901", "9999999901"),
    ("919999999901", "9999999901"),
    ("09999999901", "9999999901"),
    ("+919999999901", "9999999901"),
])
def test_phone_valid(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize("raw", ["12345", "", None, "999999990", "99999999011",
                                 "abcdefghij", "1234567890"[:9]])
def test_phone_invalid(raw):
    # note: any exact 10-digit string normalises; the cases above are non-10-digit
    assert normalize_phone(raw) is None


# ---------------------------------------------------------------- consent gate
def test_consent_true_accepted():
    ok, reason, phone = evaluate_lead(lead(), [])
    assert ok and reason is None and phone == "9999999901"


def test_consent_false_rejected():
    ok, reason, _ = evaluate_lead(lead(consent=False), [])
    assert not ok and reason == "missing_consent"


def test_consent_missing_rejected():
    bad = lead()
    del bad["consent"]
    ok, reason, _ = evaluate_lead(bad, [])
    assert not ok and reason == "missing_consent"


def test_consent_truthy_string_rejected():
    ok, reason, _ = evaluate_lead(lead(consent="yes"), [])
    assert not ok and reason == "missing_consent"


def test_invalid_phone_rejected():
    ok, reason, _ = evaluate_lead(lead(phone="12345"), [])
    assert not ok and reason == "invalid_phone"


def test_dnc_rejected_even_with_consent():
    ok, reason, phone = evaluate_lead(lead(), ["+91 99999 99901"])
    assert not ok and reason == "do_not_call" and phone == "9999999901"


def test_dnc_other_number_accepted():
    ok, _r, _p = evaluate_lead(lead(), ["9999999902"])
    assert ok


# ---------------------------------------------------------------- brain branches
def run_brain(business, replies, **lead_kw):
    brain = ScriptedBrain(business, lead(**lead_kw))
    brain.start()
    outcome = None
    for reply in replies:
        _line, outcome = brain.step(reply)
        if outcome:
            break
    return brain, outcome


def test_brain_books(business):
    brain, outcome = run_brain(business, ["Yes, I'm interested", "Yes, book it please"])
    assert outcome == "booked" and brain.booking_when == "tomorrow 11:00 AM"
    assert brain.state == "close"


def test_brain_not_interested(business):
    _b, outcome = run_brain(business, ["Not interested, thanks"])
    assert outcome == "not_interested"


def test_brain_callback(business):
    _b, outcome = run_brain(business, ["I'm busy right now, call later please"])
    assert outcome == "callback_requested"


def test_brain_handoff(business):
    _b, outcome = run_brain(business, ["Can I speak to a real person?"])
    assert outcome == "handoff_to_owner"


def test_brain_objection_then_books(business):
    brain, outcome = run_brain(business, ["How much does it cost?", "Ok, book it"])
    assert outcome == "booked"
    # objection handling must never invent a price figure
    joined = "\n".join(brain.transcript_lines)
    assert "₹" not in joined and "Rs." not in joined


def test_brain_objection_at_offer_stays_open(business):
    brain = ScriptedBrain(business, lead())
    brain.start()
    _l, outcome = brain.step("Yes, I'm interested")
    assert outcome is None and brain.state == "booking_offer"
    _l, outcome = brain.step("How much does it cost?")
    assert outcome is None and brain.state == "booking_offer"
    _l, outcome = brain.step("Ok, book it")
    assert outcome == "booked"


def test_brain_unclear_repitches_then_offers(business):
    brain = ScriptedBrain(business, lead())
    brain.start()
    _l, o1 = brain.step("Hmm, what is this about?")
    _l, o2 = brain.step("I don't follow")
    assert o1 is None and o2 is None and brain.state == "booking_offer"


def test_llm_brain_not_shipped(business):
    brain = LLMBrain(business, lead())
    with pytest.raises(NotImplementedError):
        brain.start()
    with pytest.raises(NotImplementedError):
        brain.step("hello")


def test_classify_no_answer():
    assert classify_reply("") == "no_answer"
    assert classify_reply(None) == "no_answer"


def test_simulated_customer_personas():
    assert SimulatedCustomer(lead(persona="callback")).reply().lower().find("call later") >= 0
    assert SimulatedCustomer(lead(persona="handoff")).reply() == "Can I speak to a real person?"


# ---------------------------------------------------------------- engine: import
def test_bulk_import_mixed_report(store, business):
    engine = CampaignEngine(store, business)
    report = engine.import_leads([
        lead(name="Good One"),
        lead(name="No Consent", phone="9999999902", consent=False),
        lead(name="Bad Phone", phone="123", consent=True),
        lead(name="Blocked", phone="9999999904", consent=True),
    ], do_not_call=["9999999904"])
    assert len(report["accepted"]) == 1
    reasons = [r["reason"] for r in report["rejected"]]
    assert reasons == ["missing_consent", "invalid_phone", "do_not_call"]
    queued = store.queued_leads()
    assert len(queued) == 1 and queued[0]["phone"] == "9999999901"


# ---------------------------------------------------------------- engine: import dedupe
def test_import_twice_second_all_duplicate(store, business):
    engine = CampaignEngine(store, business)
    batch = [
        lead(name="First", phone="9999999901"),
        lead(name="Second", phone="9999999902"),
        lead(name="Third", phone="9999999905"),
    ]
    first = engine.import_leads(batch)
    assert len(first["accepted"]) == 3 and first["rejected"] == []
    second = engine.import_leads(batch)
    assert second["accepted"] == []
    assert [r["reason"] for r in second["rejected"]] == ["duplicate"] * 3
    assert len(store.leads()) == 3


def test_import_mixed_new_and_existing(store, business):
    engine = CampaignEngine(store, business)
    engine.import_leads([lead(name="Existing", phone="9999999901")])
    report = engine.import_leads([
        lead(name="Brand New", phone="9999999902"),
        lead(name="Again", phone="+91 99999 99901"),  # same number, reformatted
    ])
    assert len(report["accepted"]) == 1
    assert report["accepted"][0]["phone"] == "9999999902"
    assert len(report["rejected"]) == 1
    assert report["rejected"][0]["reason"] == "duplicate"
    assert len(store.leads()) == 2


def test_import_duplicates_within_one_file(store, business):
    engine = CampaignEngine(store, business)
    report = engine.import_leads([
        lead(name="Original", phone="9999999901"),
        lead(name="Copy", phone="099999 99901"),  # same number, reformatted
        lead(name="Other", phone="9999999902"),
    ])
    assert len(report["accepted"]) == 2
    assert len(report["rejected"]) == 1
    assert report["rejected"][0]["reason"] == "duplicate"
    assert report["rejected"][0]["lead"]["name"] == "Copy"
    assert len(store.leads()) == 2


def test_import_duplicate_of_completed_lead_rejected(store, business):
    # Dedupe applies to leads in ANY status, including done — re-importing
    # after a campaign run must not re-queue a completed lead.
    engine = CampaignEngine(store, business)
    engine.import_leads([lead(name="Done Already")])
    engine.run()
    assert store.leads()[0]["status"] == "done"
    report = engine.import_leads([lead(name="Done Already")])
    assert report["accepted"] == []
    assert report["rejected"][0]["reason"] == "duplicate"
    assert store.queued_leads() == []


# ---------------------------------------------------------------- engine: retry policy
def test_no_answer_retried_once_only(store, business):
    engine = CampaignEngine(store, business, CampaignConfig(max_attempts=2, retry_gap_seconds=60))
    engine.import_leads([lead(persona="no_answer")])
    engine.run()
    calls = store.calls()
    assert len(calls) == 2 and all(c["outcome"] == "no_answer" for c in calls)
    assert calls[0]["retry_gap_seconds"] == 60 and calls[1]["retry_gap_seconds"] is None
    # running again must not create a third attempt: lead is done, not queued
    engine.run()
    assert len(store.calls()) == 2


def test_retry_gap_sleeper_called(store, business):
    slept = []
    engine = CampaignEngine(store, business, CampaignConfig(max_attempts=2, retry_gap_seconds=42))
    engine.import_leads([lead(persona="no_answer_then_books")])
    engine.run(sleeper=slept.append)
    assert slept == [42]


def test_final_outcome_not_retried(store, business):
    engine = CampaignEngine(store, business, CampaignConfig(max_attempts=2))
    engine.import_leads([lead(persona="not_interested")])
    engine.run()
    assert len(store.calls()) == 1


def test_no_answer_then_booked_on_retry(store, business):
    engine = CampaignEngine(store, business)
    engine.import_leads([lead(persona="no_answer_then_books")])
    metrics = engine.run()
    calls = store.calls()
    assert len(calls) == 2
    assert calls[0]["answered"] is False and calls[1]["answered"] is True
    assert calls[1]["outcome"] == "booked" and metrics["booked"] == 1


# ---------------------------------------------------------------- booking record
def test_booking_writes_inbound_appointment_format(store, business):
    engine = CampaignEngine(store, business)
    engine.import_leads([lead(name="Aarav Sample", phone="+91 99999 99901")])
    engine.run()
    appts = store.appointments()
    assert len(appts) == 1
    appt = appts[0]
    assert set(appt.keys()) == {"ts", "name", "phone", "when", "topic", "transcript"}
    assert appt["name"] == "Aarav Sample"
    assert appt["phone"] == "9999999901"          # normalised, same as inbound
    assert appt["when"] == "tomorrow 11:00 AM"
    assert appt["topic"] == "a website"
    assert "Maya:" in appt["transcript"] and "Customer:" in appt["transcript"]


# ---------------------------------------------------------------- metrics math
def test_metrics_math(store, business):
    engine = CampaignEngine(store, business)
    engine.import_leads([
        lead(name="Booker", phone="9999999901", persona="books"),
        lead(name="Rejecter", phone="9999999902", persona="not_interested"),
        lead(name="Ghost", phone="9999999903", persona="no_answer"),
    ])
    m = engine.run()
    assert m["attempts"] == 4            # 1 + 1 + 2
    assert m["contacts"] == 2
    assert m["contact_rate"] == 0.5
    assert m["booked"] == 1
    assert m["outcomes"] == {"booked": 1, "not_interested": 1, "no_answer": 1}
    assert compute_metrics(store) == m


# ---------------------------------------------------------------- sample leads e2e
def test_sample_leads_full_campaign(store, business):
    with open(os.path.join(BASE, "sample_leads.json")) as f:
        payload = json.load(f)
    engine = CampaignEngine(store, business)
    report = engine.import_leads(payload["leads"], do_not_call=payload.get("do_not_call", []))
    assert len(report["accepted"]) == 3
    assert [r["reason"] for r in report["rejected"]] == ["missing_consent", "invalid_phone"]
    m = engine.run()
    assert m["attempts"] == 4 and m["contacts"] == 3
    assert m["booked"] == 2
    assert m["outcomes"] == {"booked": 2, "not_interested": 1}
    names = sorted(a["name"] for a in store.appointments())
    assert names == ["Aarav Sample", "Eshan Sample"]
    eshan_calls = store.calls_for("9999999905")
    assert len(eshan_calls) == 2 and eshan_calls[1]["outcome"] == "booked"


# ---------------------------------------------------------------- API
@pytest.fixture
def client(tmp_path, business):
    app = create_app(data_dir=str(tmp_path / "api-data"), business=business)
    return TestClient(app)


def test_api_health_simulation(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["simulation"] is True and body["telephony"] is None


def test_api_import_run_metrics_calls(client):
    r = client.post("/api/leads", json={"leads": [
        lead(name="Api Booker"),
        lead(name="Api No Consent", phone="9999999907", consent=False),
    ], "do_not_call": []})
    assert r.status_code == 200
    body = r.json()
    assert body["accepted_count"] == 1 and body["rejected_count"] == 1
    assert body["rejected"][0]["reason"] == "missing_consent"

    r = client.post("/api/campaigns/run", json={})
    assert r.status_code == 200 and r.json()["metrics"]["booked"] == 1

    m = client.get("/api/metrics").json()
    assert m["attempts"] == 1 and m["contacts"] == 1 and m["contact_rate"] == 1.0

    calls = client.get("/api/calls").json()
    assert calls["count"] == 1 and calls["calls"][0]["outcome"] == "booked"

    appts = client.get("/api/appointments").json()
    assert appts["count"] == 1


def test_api_leads_list_body_and_bad_json(client):
    r = client.post("/api/leads", json=[lead(name="List Body")])
    assert r.status_code == 200 and r.json()["accepted_count"] == 1
    r = client.post("/api/leads", content="{not json",
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 400


# ---------------------------------------------------------------- safety: no telephony
def test_no_telephony_imports_anywhere():
    forbidden = ("twilio", "plivo", "exotel", "asterisk", "pjsip", "sip",
                 "vonage", "bandwidth", "socket")
    offenders = []
    for root, _dirs, files in os.walk(os.path.join(BASE, "outbound")):
        for name in files:
            if name.endswith(".py"):
                text = open(os.path.join(root, name)).read().lower()
                for line in text.splitlines():
                    stripped = line.strip()
                    if stripped.startswith(("import ", "from ")):
                        for word in forbidden:
                            if word in stripped:
                                offenders.append(f"{name}: {stripped}")
    assert offenders == []
