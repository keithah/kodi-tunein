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
    """Start playing from the TuneIn interface, unless wanted() has turned false."""
    try:
        url, listitem, item = _resolve(guide_id)
    except TuneInError as error:
        if wanted():
            context.notify(error.message)
        return
    if wanted():
        xbmc.Player().play(url, listitem, windowed=True)  # not the visualisation
        _started(guide_id, url, item)


def _started(guide_id: str, url: str, item) -> None:
    publish(guide_id, url)
    if item:
        _remember(item)
