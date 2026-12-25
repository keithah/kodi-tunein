"""Service entry point: Kodi runs this in the background from start to shutdown."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

from kodiui.nowplaying import run_service  # noqa: E402

if __name__ == "__main__":
    run_service()
