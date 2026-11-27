import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from outbound.config import DEFAULT_BUSINESS
from outbound.store import CampaignStore


@pytest.fixture
def business():
    return dict(DEFAULT_BUSINESS)


@pytest.fixture
def store(tmp_path):
    return CampaignStore(str(tmp_path / "data"))
