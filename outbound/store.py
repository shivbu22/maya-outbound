"""JSON persistence — crash-safe append, same pattern as the inbound
receptionist: a lock plus temp-file + os.replace atomic rewrite."""
import json
import os
import tempfile
import threading

_lock = threading.Lock()


def append_json(path: str, record: dict):
    with _lock:
        rows = read_json_list(path)
        rows.append(record)
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(rows, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
    return rows


def write_json_list(path: str, rows: list):
    with _lock:
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(rows, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise


def read_json_list(path: str):
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            rows = json.load(f)
        return rows if isinstance(rows, list) else []
    except (json.JSONDecodeError, OSError):
        return []


class CampaignStore:
    """Leads / calls / appointments / DNC persistence in one data directory."""

    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.leads_path = os.path.join(data_dir, "leads.json")
        self.calls_path = os.path.join(data_dir, "calls.json")
        self.appointments_path = os.path.join(data_dir, "appointments.json")
        self.dnc_path = os.path.join(data_dir, "dnc.json")

    # -- leads ------------------------------------------------------------
    def add_lead(self, lead: dict):
        return append_json(self.leads_path, lead)

    def leads(self):
        return read_json_list(self.leads_path)

    def queued_leads(self):
        return [l for l in self.leads() if l.get("status") == "queued"]

    def update_lead(self, phone: str, **fields):
        rows = self.leads()
        for row in rows:
            if row.get("phone") == phone:
                row.update(fields)
                break
        write_json_list(self.leads_path, rows)
        return rows

    # -- calls --------------------------------------------------------------
    def add_call(self, call: dict):
        return append_json(self.calls_path, call)

    def calls(self):
        return read_json_list(self.calls_path)

    def calls_for(self, phone: str):
        return [c for c in self.calls() if c.get("phone") == phone]

    # -- appointments ---------------------------------------------------------
    def add_appointment(self, appointment: dict):
        return append_json(self.appointments_path, appointment)

    def appointments(self):
        return read_json_list(self.appointments_path)

    # -- do-not-call -----------------------------------------------------------
    def dnc_numbers(self):
        return set(read_json_list(self.dnc_path))

    def add_dnc(self, numbers):
        current = self.dnc_numbers()
        current.update(numbers)
        write_json_list(self.dnc_path, sorted(current))
        return current
