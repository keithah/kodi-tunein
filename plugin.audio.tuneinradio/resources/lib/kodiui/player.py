"""Resolve a TuneIn id to a stream when Kodi asks to play it."""
import xbmc
import xbmcgui
import xbmcplugin

from tunein.errors import TuneInError
from tunein.models import Item
from tunein.streams import resolve

from . import context
from .listing import set_art, set_info

HOME_WINDOW = 10000
SUBTITLE = "tunein.subtitle"  # property of an item that cannot have a music tag
POLL_SECONDS = 0.1
OPEN_SECONDS = 60  # the longest to wait for a stream to open
QUIET_SECONDS = 3  # with no player for so long, it has failed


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
    """
    window = xbmcgui.Window(HOME_WINDOW)
    window.clearProperty("tunein.guide_id")
    window.setProperty("tunein.url", url)
    window.setProperty("tunein.guide_id", guide_id)


def _resolve(guide_id: str) -> tuple:
    """(url, what to show, what to remember). Raises TuneInError."""
    client = context.get_client()
    streams = client.tune(guide_id)
    if not streams:
        raise TuneInError(context.string(30040))
    url = resolve(streams, context.setting("quality"))
    item = _details(client, guide_id)
    listitem = xbmcgui.ListItem(path=url)
    if item:
        listitem.setLabel(item.title)
        set_info(listitem, item.title, item.subtitle)
        set_art(listitem, item.image)
    return url, listitem, item


def play(handle: int, guide_id: str) -> None:
    """Answer Kodi, which is waiting on a plugin:// URL."""
    try:
        url, listitem, item = _resolve(guide_id)
    except TuneInError as error:
        context.notify(error.message)
        fail(handle)
        return
    xbmcplugin.setResolvedUrl(handle, True, listitem)
    _started(guide_id, url, item)


def resolve_and_play(guide_id: str, wanted=lambda: True) -> None:
    """Start playing from the TuneIn interface, unless wanted() has turned false.

    Returns once the stream plays, has failed, or is no longer wanted.
    """
    try:
        url, _, item = _resolve(guide_id)
    except TuneInError as error:
        if wanted():
            context.notify(error.message)
        return
    if wanted():
        already = _is_playing(url)
        xbmc.Player().play(url, _background_item(url, item), windowed=True)
        _started(guide_id, url, item)
        _wait_until_open(url, already, wanted)


def _background_item(url: str, item) -> xbmcgui.ListItem:
    """An item that Kodi opens without freezing its interface.

    Kodi's music player connects on the thread that draws the screen and takes the
    remote; the one for video does not, and plays audio just as well. Without a type,
    Kodi would first ask the server for it, on that same thread.
    """
    listitem = xbmcgui.ListItem(item.title if item else "", path=url)
    title = item.title if item else ""
    tag = getattr(listitem, "getVideoInfoTag", lambda: None)()
    if hasattr(tag, "setTitle"):
        tag.setTitle(title)
    else:  # Kodi 19 has no tag setters
        listitem.setInfo("video", {"title": title})
    is_hls = url.split("?")[0].lower().endswith(".m3u8")
    listitem.setMimeType("application/vnd.apple.mpegurl" if is_hls
                         else "application/octet-stream")
    listitem.setContentLookup(False)
    set_art(listitem, item.image if item else "")
    # A music tag would send it to the music player after all.
    listitem.setProperty(SUBTITLE, item.subtitle if item else "")
    return listitem


def _is_playing(url: str) -> bool:
    player = xbmc.Player()
    try:
        return player.isPlayingAudio() and player.getPlayingFile() == url
    except RuntimeError:  # it stopped between the two calls
        return False


def _wait_until_open(url: str, already: bool, wanted) -> None:
    """Keep Kodi's busy dialog, which takes the remote, away until the stream plays.

    already: this url was playing before, so the old playback has to end first.
    """
    player, monitor = xbmc.Player(), xbmc.Monitor()
    quiet = 0  # seconds in which nothing happened
    for _ in range(int(OPEN_SECONDS / POLL_SECONDS)):
        if monitor.waitForAbort(POLL_SECONDS) or not wanted():
            return
        if xbmc.getCondVisibility("Window.IsActive(busydialog)"):
            xbmc.executebuiltin("Dialog.Close(busydialog,true)")
        playing = _is_playing(url)
        if playing and not already:
            return
        if already and not playing:
            already, quiet = False, 0
        elif already or not player.isPlaying():
            quiet += POLL_SECONDS
        else:
            quiet = 0
        if quiet > QUIET_SECONDS:  # it failed, and Kodi has said so; or was very quick
            return


def _started(guide_id: str, url: str, item) -> None:
    publish(guide_id, url)
    if item:
        _remember(item)
