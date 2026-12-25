import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin.audio.tuneinradio" / "resources" / "lib"))


def pytest_configure(config):
    config.addinivalue_line("markers", "live: talks to the real TuneIn service (run with -m live)")
