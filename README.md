# Maya Outbound — simulation-only outbound calling campaign engine

> **SIMULATION MODE ONLY.** This software cannot place a real phone call.
> There is no telephony code in this repository — no SIP, no carrier API,
> no dialer. A simulated call driver stands in for the phone network and
> plays deterministic, scripted customers. Everything below runs offline
> against fictional sample leads.

Maya Outbound is the outbound sibling of the
[AI Voice Receptionist](https://github.com/shivbu22/ai-voice-receptionist):
the receptionist *answers* calls for a business; Maya Outbound *originates*
them — working a consented lead list, running a pitch conversation, and
booking appointments into the exact same `appointments.json` format the
inbound receptionist writes (`ts, name, phone, when, topic, transcript`),
using the same `business.json` config and the same Indian phone
normalisation rule. One business config and one appointment inbox serve both.

## Safety design (the point of this project)

- **Consent gate** — a lead enters the call queue only if **all** hold:
  `consent` is explicitly `true`, the phone normalises to a valid 10-digit
  Indian mobile (strip `+91`/`91`/`0`), and the number is not on the
  campaign do-not-call list. Anything else is rejected at import with a
  reason (`missing_consent`, `invalid_phone`, `do_not_call`) and is never
  queued, never called.
- **Retry policy** — at most **2 attempts** per lead, and a retry happens
  **only** after a no-answer, after a configurable gap
  (`retry_gap_seconds`, default 3600). Booked, callback-requested,
  not-interested and handoff outcomes are final.
- **Script engine** — a deterministic state machine
  (greeting → pitch → objection handling → booking offer → close), so every
  conversation is reproducible and testable. It never invents prices: on a
  price objection it says pricing depends on requirements and offers an
  owner-led meeting. An `LLMBrain` interface is defined for a future
  LLM-backed brain, but it is **not shipped** — it raises
  `NotImplementedError`.
- **Outcomes** — `booked` (writes an appointment), `callback_requested`,
  `not_interested`, `no_answer`, `handoff_to_owner`.

## Run it

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt -r requirements-dev.txt

venv/bin/python cli.py demo          # end-to-end demo with the 5 sample leads
venv/bin/python -m pytest tests/ -q  # 41 tests, fully offline

venv/bin/python server.py            # API on http://127.0.0.1:8766
```

Demo result (deterministic): 3 of 5 sample leads accepted, 2 rejected
(one without consent, one with an invalid phone); 4 call attempts,
3 contacts, **2 appointments booked** — one on the first try, one after a
no-answer retry — and 1 not-interested.

## API

| Endpoint | What |
|---|---|
| `POST /api/leads` | Bulk import `{leads: [...], do_not_call: [...]}` (or a bare list). Returns a per-lead accept/reject report with reasons. |
| `POST /api/campaigns/run` | Runs the simulation over queued leads. Optional `{max_attempts, retry_gap_seconds, topic}`. |
| `GET /api/metrics` | Attempts, contacts, contact rate, booked count, per-outcome counts. |
| `GET /api/calls` | Every simulated call record, with outcome and transcript. |
| `GET /api/leads` / `GET /api/appointments` | Stored leads / booked appointments. |
| `GET /api/health` | `{"ok": true, "simulation": true, "telephony": null}` |

Data lives in `MAYA_DATA_DIR` (default `./data/`): `leads.json`,
`calls.json`, `appointments.json`, `dnc.json` — all written atomically
(lock + temp file + rename), same pattern as the inbound receptionist.

## Dashboard

A single-file campaign console lives at `web/dashboard.html` and is served
by the API at `GET /` — start `venv/bin/python server.py` and open
http://127.0.0.1:8766/. It carries a persistent "Simulation only — no real
calls are placed" banner and reads only the real API: metric figures
(attempts, contacts, contact rate, booked) from `GET /api/metrics`, the
calls table from `GET /api/calls`, a pill button that imports the bundled
sample leads via `POST /api/leads` (the five leads from `sample_leads.json`
are mirrored in the page, since the JSON file is not served over HTTP), and
a circular Run button that posts to `POST /api/campaigns/run` and refreshes
the view. Leads rejected at import are listed with their reasons
(no consent on record, invalid phone, do-not-call) — consent status stays
visible, never hidden. Vanilla HTML/CSS/JS, no build step.

![Maya Outbound dashboard](docs/dashboard.png)

## What a real telephony version would need (not built, on purpose)

Swapping the simulated driver for a real one is the easy part technically —
and the hard part legally and ethically. Before any real call could ever
be placed, this project would need, at minimum:

- A licensed telephony provider / TSP integration and registered caller ID.
- **TRAI compliance for commercial communication in India**: the DLT
  (Distributed Ledger Technology) regime — entity/header/template
  registration, and scrubbing against the National Customer Preference
  Register (NCPR / DND) before every campaign, not just a local DNC list.
- Verifiable, auditable **consent records** per lead (who consented, when,
  to what, via which channel) — a boolean in a spreadsheet is not enough
  for real calling.
- Calling-hour restrictions, per-number attempt caps beyond this engine's
  policy, instant opt-out handling ("stop" ends all future contact), and
  clear disclosure at call start that the caller is an AI.
- A human review + pilot process with opted-in test recipients first.

None of that exists here yet, which is exactly why this version ships with
the simulated driver only.

## Files

- `PLAN.md` — design + how the inbound receptionist was examined and reused
- `TESTING.md` — the error/testing checklist and what is not automated, and why
- `outbound/` — config, phones, store, consent, brain, engine, api
- `cli.py`, `server.py`, `sample_leads.json`, `business.json`, `tests/`
- `web/dashboard.html` — the campaign console (served at `GET /`); `docs/dashboard.png` — screenshot

## License

MIT © 2026 Shivam Yadav
