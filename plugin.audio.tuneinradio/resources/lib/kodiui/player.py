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


def play(handle: int, guide_id: str) -> None:
    try:
        client = context.get_client()
        streams = client.tune(guide_id)
        if not streams:
            raise TuneInError(context.string(30040))
        url = resolve(streams, context.setting("quality"))
    except TuneInError as error:
        context.notify(error.message)
        fail(handle)
        return
    item = _details(client, guide_id)
    listitem = xbmcgui.ListItem(path=url)
    if item:
        listitem.setLabel(item.title)
        set_info(listitem, item.title, item.subtitle)
        set_art(listitem, item.image)
    xbmcplugin.setResolvedUrl(handle, True, listitem)
    # For the service: what is playing, and how to tell when it no longer is.
    window = xbmcgui.Window(HOME_WINDOW)
    window.setProperty("tunein.url", url)  # first: the id is what it looks for
    window.setProperty("tunein.guide_id", guide_id)
    if item:
        _remember(item)
