# Maya Outbound — Plan

## What this is
Project #5 of the 11/10 series: the **outbound sibling** of the inbound AI Voice
Receptionist (`~/workspace/pixalified-voice-agent/`). The inbound Maya answers
calls; this Maya *originates* them — an outbound calling campaign engine that
works a list of leads, runs a pitch conversation, and books appointments.

**This version is SIMULATION MODE ONLY.** There is no telephony code in the
repo — no imports of any telephony/SIP/Twilio-style library, no network dialer.
A `SimulatedCallDriver` stands in for the phone network and plays scripted
customers. The engine is therefore *technically incapable* of placing a real
call in this version. That is deliberate: consent, retry and script logic can
be built and proven safely before any real line exists.

## Examine — what was reused from the inbound receptionist (v2)
Read from `pixalified-voice-agent/server.py` + `business.json`:
- **Business config**: same `business.json` shape (name, tagline, services,
  hours, language, owner_phone) and same load pattern (explicit path >
  `$BUSINESS_CONFIG` > `./business.json`, merged over Pixalified defaults,
  missing/malformed file falls back to defaults).
- **Phone normalisation**: same rule — strip non-digits, strip a leading
  `+91`/`91` (12 digits) or `0` (11 digits), valid iff exactly 10 digits remain.
- **Appointment format**: identical record to inbound `book_appointment`:
  `{"ts", "name", "phone", "when", "topic", "transcript"}` — so outbound
  bookings land in the same `appointments.json` shape the inbound owner
  endpoints already serve.
- **Storage**: same crash-safe pattern — lock + temp file + `os.replace`
  atomic rewrite of JSON list files.
- **Tool/outcome vocabulary**: `book_appointment` and `handoff_to_owner` are
  shared concepts; outbound adds `callback_requested`, `not_interested`,
  `no_answer` as call outcomes.

## Safety design (non-negotiable)
1. **Consent gate** — a lead enters the call queue only if ALL hold:
   `consent is True`, phone normalises to a valid 10-digit Indian mobile,
   and the number is not on the campaign do-not-call (DNC) list.
   Every rejection carries a machine-readable reason
   (`missing_consent`, `invalid_phone`, `do_not_call`) and is never queued.
2. **Retry policy** — max **2 attempts** per lead, and a retry is allowed
   *only* after a `no_answer` outcome, after a configurable gap
   (`retry_gap_seconds`). `booked`, `callback_requested`, `not_interested`
   and `handoff_to_owner` are final — never re-attempted.
3. **Simulation only** — the only call driver shipped is simulated.
   The engine depends on a driver interface; there is no real driver.

## Build — components
- `outbound/config.py` — business config loader (inbound-compatible).
- `outbound/phones.py` — `normalize_phone`.
- `outbound/store.py` — atomic JSON append/read + `CampaignStore`
  (leads, calls, appointments, DNC list; injectable data directory).
- `outbound/consent.py` — the consent gate: `evaluate_lead(lead, dnc)`.
- `outbound/brain.py` — conversation brains behind one interface
  (`ConversationBrain` protocol: `start()` / `step(reply)`).
  Shipped brain: `ScriptedBrain`, a deterministic state machine
  (greeting → pitch → objection handling → booking offer → close).
  `LLMBrain` is an interface stub that raises `NotImplementedError` —
  defined, not shipped. `SimulatedCustomer` plays deterministic customer
  personas for the simulation.
- `outbound/engine.py` — `SimulatedCallDriver` + `CampaignEngine`
  (queue → attempts → retry policy → outcomes → appointment writes → metrics).
- `outbound/api.py` — FastAPI: `POST /api/leads` (bulk import, per-lead
  accept/reject report), `POST /api/campaigns/run`, `GET /api/metrics`,
  `GET /api/calls`, plus `GET /api/leads`, `GET /api/appointments`,
  `GET /api/health`.
- `cli.py` — import a leads file, run a campaign, or `demo` (sample leads,
  end-to-end, printed report).
- `sample_leads.json` — 5 fictional leads (99999xxxxx placeholder numbers)
  covering: consented→books, consented→not interested, non-consented
  (rejected), invalid phone (rejected), no-answer→booked on retry.
- `business.json` — same default Pixalified config as inbound.

## Outcomes
`booked` (writes an appointment), `callback_requested`, `not_interested`,
`no_answer`, `handoff_to_owner`.

## Metrics
Attempts, contacts (answered attempts), contact rate (contacts / attempts),
booked count, per-outcome counts over final lead outcomes.

## Test plan
See `TESTING.md`. Pytest, fully offline: consent gate branches, DNC,
phone validation, retry limit, every script-engine outcome branch,
appointment record shape, metrics math, bulk import report, full simulated
campaign end-to-end through the sample leads, plus API-level tests.

## Out of scope (future, needs Shiv's decisions + compliance review)
Real telephony (would need a licensed provider, TRAI rules for commercial
communication, DND registry scrubbing, consent records, calling-hour limits,
caller-ID registration) — see README. No real calls are possible today.
