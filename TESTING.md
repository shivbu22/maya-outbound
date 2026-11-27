# Testing — Maya Outbound

Run: `venv/bin/python -m pytest tests/ -q` (fully offline, no network, no models).
Final result on 2026-11-28: **41 passed, 0 failed** (first full run green; the
fix/re-test cycle required no code fixes — see "Cycle log" below).

## Consent gate (automated)
- [x] consent == True + valid phone → accepted and queued
- [x] consent == False → rejected, reason `missing_consent`, never queued
- [x] consent key missing → rejected, `missing_consent`
- [x] consent as truthy string ("yes") → rejected (only literal `True` passes)
- [x] invalid phone (too short / empty / None / letters) → `invalid_phone`
- [x] number on the do-not-call list → `do_not_call`, even with consent
      (DNC matching is on the normalised number: "+91 99999 99901" blocks "9999999901")
- [x] DNC entry for a different number does not block

## Phone validation (automated)
- [x] Accepts: plain 10-digit, `+91` spaced, `91`-prefixed (12 digits),
      `0`-prefixed (11 digits), `+91` unspaced
- [x] Rejects: 9-digit, 11-digit not starting with 0, empty, None, letters

## Retry policy (automated)
- [x] no-answer lead gets exactly 2 attempts (max), never a third —
      re-running the campaign adds no calls (lead leaves the queue)
- [x] retry only follows a no-answer outcome; the configured gap is recorded
      on the first call record and passed to the sleeper hook
- [x] final outcomes (not_interested shown; same break-path for booked /
      callback / handoff) are attempted exactly once
- [x] no-answer → answered on retry → conversation runs and can book

## Script engine (automated)
- [x] books: interested → offer → accept ⇒ `booked`, slot = preferred_when
- [x] `not_interested`, `callback_requested`, `handoff_to_owner` branches
- [x] objection at pitch → honest no-price answer (asserts no ₹/Rs. figure
      appears) → booking offer → can still book
- [x] objection at the booking offer → stays open, can still book
- [x] unclear replies → one re-pitch, then moves to the booking offer
- [x] empty reply classifies as `no_answer`
- [x] LLMBrain raises NotImplementedError (interface defined, not shipped)
- [x] SimulatedCustomer personas return their scripted first replies

## Booking + storage (automated)
- [x] booked call writes exactly one appointment with the inbound
      receptionist's record shape: keys {ts, name, phone, when, topic,
      transcript}, phone normalised, transcript contains Maya/Customer lines
- [x] bulk import mixed batch → per-lead accept/reject report with reasons
      in order, only accepted leads are queued

## Metrics (automated)
- [x] attempts / contacts / contact_rate / booked / per-outcome counts on a
      mixed campaign (4 attempts, 2 contacts, rate 0.5, 1 booked)
- [x] `compute_metrics` after a run equals the run's returned metrics

## End-to-end (automated)
- [x] sample_leads.json: 3 accepted, 2 rejected (`missing_consent`,
      `invalid_phone`); run → 4 attempts, 3 contacts, 2 booked
      (Aarav Sample first try; Eshan Sample no-answer then booked on retry),
      1 not_interested; 2 appointments written
- [x] CLI `demo` run manually 2026-11-28: identical numbers, printed report
      matches the automated expectations

## API (automated)
- [x] GET /api/health → simulation: true, telephony: null
- [x] POST /api/leads with {leads, do_not_call} → accept/reject counts + reasons
- [x] POST /api/leads with a bare list body → accepted
- [x] POST /api/leads with malformed JSON → 400
- [x] POST /api/campaigns/run → booked metric; GET /api/metrics, /api/calls,
      /api/appointments reflect the run

## Safety (automated)
- [x] source scan: no telephony/SIP/socket imports anywhere in `outbound/`
      (twilio, plivo, exotel, asterisk, pjsip, sip, vonage, bandwidth, socket)

## NOT automated (and why)
- Real phone calls — **by design**: no telephony exists in this version, so
  there is nothing to test against a real network. This is the safety point
  of the project, not a gap.
- Real customer speech/behaviour — the simulated customer is deterministic;
  human variability can only be judged in a future, consent-based pilot.
- LLM brain quality — LLMBrain is an interface stub in this version.
- Retry-gap *timing* — the gap is recorded and passed to a sleeper hook;
  the simulation does not actually wait (tests assert the hook, not a clock).

## Cycle log
- Run 1 (2026-11-28): 41 passed, 0 failed. No fixes required.
- CLI demo (2026-11-28): output verified against the sample-lead design.
