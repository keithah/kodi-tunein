import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin.audio.tuneinradio" / "resources" / "lib"))
sys.path.insert(0, str(ROOT / "tests" / "kodistubs"))  # stand-ins for Kodi's modules


def pytest_configure(config):
    config.addinivalue_line("markers", "live: talks to the real TuneIn service (run with -m live)")
