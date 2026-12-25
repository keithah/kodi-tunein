"""Keep the player's details fresh while something from TuneIn plays.

player.py says what it resolved in the Home window's tunein.guide_id and
tunein.url properties. Once this module has updated the player's details, Kodi
gives the item's plugin:// URL as the playing file instead of tunein.url.

This module adds tunein.np.title, subtitle and image for the skinned interface,
and clears them all once that stream is no longer playing.
"""
import time

import xbmc
import xbmcgui

from . import context
from .player import HOME_WINDOW, SUBTITLE

NOW_PLAYING = ("tunein.np.title", "tunein.np.subtitle", "tunein.np.image")
PROPERTIES = ("tunein.guide_id", "tunein.url", "tunein.play") + NOW_PLAYING


class NowPlayingUpdater:
    INTERVAL = 30  # seconds between requests for the same station
    STOP_GRACE = 3  # seconds away before the stream counts as stopped
    START_GRACE = 60  # seconds a resolved stream has to start playing

    def __init__(self, client, player, monitor, clock=time.monotonic):
        self._client = client
        self._player = player
        self._monitor = monitor
        self._clock = clock
        self._key = ("", "", "")  # the (guide_id, url, play) being followed
        self._played = False  # whether it has been heard playing
        self._away_since = None
        self._pushed = None  # what was published last
        self._path = None  # the item path last given to updateInfoTag
        self._logo = None  # the station's picture, read once, before any update
        self._due = 0.0

    def run(self) -> None:
        """Watch the player until Kodi shuts down."""
        while not self._monitor.waitForAbort(1):
            try:
                if self._follow() and self._clock() >= self._due:
                    self.tick()
            except Exception as error:  # the service must outlive anything
                # The type only: a message can quote a URL.
                context.log("Now playing: %s" % type(error).__name__, xbmc.LOGWARNING)

    def restarted(self) -> None:
        """Playback (re)started, so the player has forgotten what was pushed."""
        self._pushed = None
        self._due = 0.0

    def tick(self) -> bool:
        """Publish what is on now. True if that changed anything."""
        if not self._follow():
            return False
        self._due = self._clock() + self.INTERVAL
        if self._key[0].startswith("s"):
            return self._update_station()
        return self._publish_labels()

    def _follow(self) -> bool:
        """True while the TuneIn stream is playing. Clears up after it is gone."""
        window = xbmcgui.Window(HOME_WINDOW)
        key = self._resolved(window)
        if key != self._key:
            if self._key[0]:
                self._clear(NOW_PLAYING)
            self._key, self._played, self._away_since = key, False, None
            self._path = self._logo = None
            self.restarted()
        if not key[0]:
            return False
        url = self._playing_url()
        if url and url in (key[1], self._path):
            self._played, self._away_since = True, None
            return True
        # Not playing it: either not started yet, between two plays, or over.
        self.restarted()
        if self._away_since is None:
            self._away_since = self._clock()
        grace = self.STOP_GRACE if self._played else self.START_GRACE
        if self._clock() - self._away_since >= grace:
            self._clear(PROPERTIES)
        return False

    @staticmethod
    def _resolved(window) -> tuple:
        """What player.publish() wrote. Reads the id again in case it is writing now."""
        while True:
            guide_id = window.getProperty("tunein.guide_id")
            url = window.getProperty("tunein.url")
            play = window.getProperty("tunein.play")
            if window.getProperty("tunein.guide_id") == guide_id:
                return guide_id, url, play

    def _playing_url(self):
        try:
            if self._player.isPlayingAudio():
                return self._player.getPlayingFile()
        except RuntimeError:  # it stopped between the two calls
            pass
        return None

    def _update_station(self) -> bool:
        key = self._key
        now = self._client.now_playing(key[0])
        # The request takes a while; the listener may have moved on.
        if now is None or now == self._pushed or not self._follow() or self._key != key:
            return False
        # TuneIn's title is the station's name; its subtitle is the show or track.
        title = now.subtitle or now.title
        item = self._playing_item()
        if item and self._logo is None:
            self._logo = item.getArt("thumb")
        # Kodi silently ignores the update unless the path is the playing item's,
        # which is the plugin:// URL it was played from, not the stream's.
        path = item.getPath() if item else context.build_url("play", id=key[0])
        listitem = xbmcgui.ListItem(now.title, path=path, offscreen=True)
        tag = listitem.getMusicInfoTag()
        if hasattr(tag, "setTitle"):
            tag.setTitle(title)
            tag.setArtist(now.title)
        else:  # Kodi 19 has no tag setters
            listitem.setInfo("music", {"title": title, "artist": now.title})
        image = now.image or self._logo or ""  # the update replaces all the item's art
        if image:
            listitem.setArt({"thumb": image})
        self._player.updateInfoTag(listitem)
        self._path = path
        self._publish(title, now.title, image)
        self._pushed = now
        return True

    def _playing_item(self):
        getter = getattr(self._player, "getPlayingItem", None)  # Kodi 20 and up
        return getter() if getter else None

    def _publish_labels(self) -> bool:
        """Episodes have nothing to poll: show what the playing item says, once."""
        if self._pushed is not None:
            return False
        tag = self._player.getMusicInfoTag()
        item = self._playing_item()
        title = tag.getTitle() or (item.getLabel() if item else "")
        comment = getattr(tag, "getComment", None)
        subtitle = (tag.getArtist() or (comment() if comment else "")
                    or (item.getProperty(SUBTITLE) if item else ""))
        image = item.getArt("thumb") if item else ""
        self._publish(title, subtitle, image)
        self._pushed = (title, subtitle, image)
        return True

    @staticmethod
    def _publish(*values: str) -> None:
        window = xbmcgui.Window(HOME_WINDOW)
        for name, value in zip(NOW_PLAYING, values):
            window.setProperty(name, value)

    @staticmethod
    def _clear(names: tuple) -> None:
        window = xbmcgui.Window(HOME_WINDOW)
        for name in names:
            window.clearProperty(name)


SERVICE_TIMEOUT = 4  # seconds: a hung request must not hold up Kodi's shutdown


class _Client:
    """Built for each request, so changed settings apply and a failure is retried."""

    def now_playing(self, guide_id):
        return context.get_client(timeout=SERVICE_TIMEOUT).now_playing(guide_id)


class _Player(xbmc.Player):
    updater = None

    def onAVStarted(self):
        if self.updater:
            self.updater.restarted()


def run_service() -> None:
    """Run until Kodi shuts down, then let go of the player and the monitor.

    Kodi logs a warning for a script that ends with either still referenced, and the
    player and the updater refer to each other.
    """
    player = _Player()
    player.updater = NowPlayingUpdater(_Client(), player, xbmc.Monitor())
    try:
        player.updater.run()
    finally:
        player.updater = None
