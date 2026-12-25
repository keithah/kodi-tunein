"""Script entry point: opens the full-screen TuneIn interface."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

from kodiui.window import open_window  # noqa: E402

if __name__ == "__main__":
    open_window()
