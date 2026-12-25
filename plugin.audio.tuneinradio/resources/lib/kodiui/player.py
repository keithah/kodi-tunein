"""Resolve a TuneIn id to a stream when Kodi asks to play it."""
import time
from typing import Iterator, Optional

import xbmc
import xbmcgui
import xbmcplugin

from tunein.errors import TuneInError
from tunein.models import Item, Stream
from tunein.streams import working

from . import context
from .context import HOME_WINDOW
from .listing import set_art, set_info

SUBTITLE = "tunein.subtitle"  # property of an item that cannot have a music tag
POLL_SECONDS = 0.1
OPEN_SECONDS = 60  # the longest to wait for any of a station's streams to open
TRY_SECONDS = 25  # for one of them; Kodi itself gives up after about 20
QUIET_SECONDS = 3  # with no player and no message for so long, it was stopped
# TuneIn's name for a format, and one for it that Kodi gives to its music player.
MIME_TYPES = {"mp3": "audio/mpeg", "aac": "audio/aac", "ogg": "audio/ogg", "flac": "audio/flac"}
FAILED_DIALOG = "okdialog"  # how Kodi says "Playback failed"
DIALOG_HEADING = 1  # the control with that dialog's heading
PLAYBACK_FAILED = 16026  # Kodi's own string, which is the heading


def fail(handle: int) -> None:
    xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())


def _details(client, guide_id: str):
    """The station's name and picture, or None. Nice to have, never required."""
    try:
        return client.describe(guide_id).item
    except Exception as error:  # the stream already resolved; nothing here may stop it
        # The type only: an unexpected message can quote a URL.
        context.log("No details for %s: %s" % (guide_id, type(error).__name__),
                    xbmc.LOGWARNING)
        return None


def _remember(item: Item) -> None:
    item.playable = True  # it just played, whatever kind it is
    try:
        context.get_store().add_recent(item)
    except OSError as error:
        context.log("Could not save recents: %s" % error, xbmc.LOGWARNING)


def publish(guide_id: str, url: str) -> None:
    """Tell the service what is playing, and how to know when it no longer is.

    There is no id while the url changes, so an old id never goes with a new url.
    tunein.play differs each time, so the same station played again is a new play: the
    service must not take its opening for the end of the one before.
    """
    window = xbmcgui.Window(HOME_WINDOW)
    window.clearProperty("tunein.guide_id")
    window.setProperty("tunein.url", url)
    window.setProperty("tunein.play", repr(time.time()))
    window.setProperty("tunein.guide_id", guide_id)


def _unpublish(url: str) -> None:
    """Take back publish(), unless something newer has been published since."""
    window = xbmcgui.Window(HOME_WINDOW)
    if window.getProperty("tunein.url") == url:
        window.clearProperty("tunein.guide_id")
        window.clearProperty("tunein.url")
        window.clearProperty("tunein.play")


def _streams(client, guide_id: str) -> Iterator[Stream]:
    """What to try, the best first. Raises TuneInError, here or when it is read."""
    streams = client.tune(guide_id)
    if not streams:
        raise TuneInError(context.string(30040))
    return working(streams, context.setting("quality"))


def _reason(error: TuneInError) -> str:
    return context.string(30044) if error.code == "unavailable" else error.message


def play(handle: int, guide_id: str) -> None:
    """Answer Kodi, which is waiting on a plugin:// URL.

    Kodi takes one address and does not say how it went, so this is the first that answers.
    """
    client = context.get_client()
    try:
        stream = next(_streams(client, guide_id))
    except TuneInError as error:
        context.notify(_reason(error))
        fail(handle)
        return
    url = stream.url
    item = _details(client, guide_id)
    listitem = xbmcgui.ListItem(path=url)
    _say_what_it_is(listitem, stream)
    if item:
        listitem.setLabel(item.title)
        set_info(listitem, item.title, item.subtitle)
        set_art(listitem, item.image)
    xbmcplugin.setResolvedUrl(handle, True, listitem)
    _started(guide_id, url, item)


def _say_what_it_is(listitem: xbmcgui.ListItem, stream: Stream) -> None:
    """Tell Kodi the format, so that it does not ask the server.

    Asked, many servers say "audio/aacp", which Kodi gives to its video player. That one
    files the plugin:// address in the video library, and Kodi 22 then refuses to play it
    ever again. Not asking also saves connections, which some servers are slow to accept.
    The music tag is what makes the item audio to Kodi even with no details to show.
    """
    listitem.getMusicInfoTag()
    mime_type = MIME_TYPES.get(stream.media_type.lower())
    if mime_type and not stream.is_hls and not stream.url.split("?")[0].lower().endswith(".m3u8"):
        listitem.setMimeType(mime_type)
        listitem.setContentLookup(False)


def resolve_and_play(guide_id: str, wanted=lambda: True) -> None:
    """Start playing from the TuneIn interface, unless wanted() has turned false.

    Returns once a stream plays, all have failed, or it is no longer wanted.
    """
    client = context.get_client()
    item, tried = None, False
    deadline = time.monotonic() + OPEN_SECONDS
    try:
        for stream in _streams(client, guide_id):
            if not tried:
                item = _details(client, guide_id)
            if not wanted():
                return
            if not tried and item:
                _remember(item)
            tried = True
            publish(guide_id, stream.url)
            opened = _open(stream.url, _background_item(stream, item), wanted,
                           min(deadline, time.monotonic() + TRY_SECONDS))
            if opened or not wanted():
                return
            _unpublish(stream.url)
            if opened is None:
                return
            if time.monotonic() >= deadline:
                break
        message = context.string(30043)
    except TuneInError as error:
        message = _reason(error)
    if wanted():
        context.notify(message)


def _background_item(stream: Stream, item) -> xbmcgui.ListItem:
    """An item that Kodi opens without freezing its interface.

    Kodi's music player connects on the thread that draws the screen and takes the
    remote; the one for video does not, and plays audio just as well. Without a type,
    Kodi would first ask the server for it, on that same thread.
    """
    listitem = xbmcgui.ListItem(item.title if item else "", path=stream.url)
    title = item.title if item else ""
    tag = getattr(listitem, "getVideoInfoTag", lambda: None)()
    if hasattr(tag, "setTitle"):
        tag.setTitle(title)
    else:  # Kodi 19 has no tag setters
        listitem.setInfo("video", {"title": title})
    # TuneIn does not always say so, nor can a playlist.
    is_hls = stream.is_hls or stream.url.split("?")[0].lower().endswith(".m3u8")
    listitem.setMimeType("application/vnd.apple.mpegurl" if is_hls
                         else "application/octet-stream")
    listitem.setContentLookup(False)
    set_art(listitem, item.image if item else "")
    # A music tag would send it to the music player after all.
    listitem.setProperty(SUBTITLE, item.subtitle if item else "")
    return listitem


class _Watcher(xbmc.Player):
    """Knows when a stream has really started.

    isPlayingAudio() does not: while a stream opens it can still speak of the one before.
    """

    def __init__(self):
        super().__init__()
        self.begun = self.started = False

    def onPlayBackStarted(self) -> None:
        # Kodi says this first, for a stream that fails too. Whatever came before it
        # was about the stream that played until now.
        self.begun, self.started = True, False

    def onAVStarted(self) -> None:
        self.started = self.begun


def _playing_file(player: xbmc.Player) -> str:
    try:
        return player.getPlayingFile() if player.isPlaying() else ""
    except RuntimeError:  # it stopped between the two calls
        return ""


def _says_failed() -> bool:
    """Whether Kodi's "Playback failed" is up, and not some other message with an OK."""
    if not xbmc.getCondVisibility("Window.IsActive(%s)" % FAILED_DIALOG):
        return False
    heading = xbmc.getInfoLabel("Control.GetLabel(%d)" % DIALOG_HEADING)
    # If Kodi will not say what the heading is, take it for the failure, as before.
    return not heading or heading == xbmc.getLocalizedString(PLAYBACK_FAILED)


def _open(url: str, listitem: xbmcgui.ListItem, wanted, deadline: float) -> Optional[bool]:
    """Play url. True once it plays, False if it fails, None if the user has moved on.

    Meanwhile this keeps Kodi's busy dialog, which takes the remote, away.
    """
    player, monitor = _Watcher(), xbmc.Monitor()
    player.play(url, listitem, windowed=True)
    opening = False
    seen = time.monotonic()  # when there was a player last
    while time.monotonic() < deadline:
        if monitor.waitForAbort(POLL_SECONDS) or not wanted():
            return None
        file = _playing_file(player)
        if file == url and player.started:
            return True
        if file:
            if opening and file != url:
                return None  # something else was started
            opening, seen = file == url, time.monotonic()
        # Both of these wait for Kodi if it is busy.
        if xbmc.getCondVisibility("Window.IsActive(busydialog)"):
            xbmc.executebuiltin("Dialog.Close(busydialog,true)")
        failed = _says_failed()
        if failed:
            xbmc.executebuiltin("Dialog.Close(%s,true)" % FAILED_DIALOG)
        # The message comes at once if the stream failed. If the user stopped it, Kodi may
        # freeze until the server's time is up, and only then complain.
        if time.monotonic() - seen > QUIET_SECONDS:
            # Unless the time went by in the two questions above, with Kodi busy opening.
            if _playing_file(player) != url:
                return None
            opening, seen = True, time.monotonic()
        if failed:
            return False
    if _playing_file(player) not in ("", url):
        return None
    player.stop()
    return False


def _started(guide_id: str, url: str, item) -> None:
    publish(guide_id, url)
    if item:
        _remember(item)
