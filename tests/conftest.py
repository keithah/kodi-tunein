import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin.audio.tuneinradio" / "resources" / "lib"))
sys.path.insert(0, str(ROOT / "tests" / "kodistubs"))  # stand-ins for Kodi's modules


def pytest_configure(config):
    config.addinivalue_line("markers", "live: talks to the real TuneIn service (run with -m live)")


@pytest.fixture
def pacific_time(monkeypatch):
    monkeypatch.setenv("TZ", "PST8PDT,M3.2.0,M11.1.0")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()
