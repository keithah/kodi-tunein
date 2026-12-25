"""The time of day, the way Kodi's region settings write it."""
from datetime import datetime

import pytest
import xbmc

from kodiui import context


@pytest.mark.parametrize("region, hour, text", [
    ("%H:%M:%S", 0, "00:05"), ("%H:%M:%S", 15, "15:05"),
    ("%I:%M:%S %p", 0, "12:05 AM"), ("%I:%M:%S %p", 15, "3:05 PM")])
def test_clock(monkeypatch, region, hour, text):
    monkeypatch.setattr(xbmc, "region_time", region)
    assert context.clock(datetime(2026, 12, 25, hour, 5, 9)) == text
