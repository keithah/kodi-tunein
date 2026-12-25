"""Service entry point: Kodi runs this in the background from start to shutdown."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

import xbmc  # noqa: E402

from kodiui import context  # noqa: E402
from kodiui.nowplaying import NowPlayingUpdater  # noqa: E402

TIMEOUT = 4  # seconds: a hung request must not hold up Kodi's shutdown


class Client:
    """Built for each request, so changed settings apply and a failure is retried."""

    def now_playing(self, guide_id):
        return context.get_client(timeout=TIMEOUT).now_playing(guide_id)


class Player(xbmc.Player):
    updater = None

    def onAVStarted(self):
        if self.updater:
            self.updater.restarted()


if __name__ == "__main__":
    player = Player()
    player.updater = NowPlayingUpdater(Client(), player, xbmc.Monitor())
    player.updater.run()
