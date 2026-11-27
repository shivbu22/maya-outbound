"""Business configuration — same business.json shape and load pattern
as the inbound AI Voice Receptionist, so one business.json serves both."""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_BUSINESS = {
    "name": "Pixalified",
    "tagline": "a VelocitiQ Technologies venture",
    "services": ["websites", "automation", "CRM"],
    "hours": "",
    "language": "en",
    "owner_phone": "",
}


def load_business_config(path=None):
    """Load business config from JSON, merged over the Pixalified defaults.

    Path resolution: explicit argument > $BUSINESS_CONFIG > ./business.json.
    A missing or malformed file is not fatal — defaults are used.
    """
    cfg_path = path or os.environ.get("BUSINESS_CONFIG") or os.path.join(BASE, "business.json")
    config = dict(DEFAULT_BUSINESS)
    try:
        with open(cfg_path) as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            for key in DEFAULT_BUSINESS:
                value = loaded.get(key)
                if value not in (None, "", []):
                    config[key] = value
    except (OSError, json.JSONDecodeError) as exc:
        print(f"business config: using defaults ({exc})", file=sys.stderr)
    return config
