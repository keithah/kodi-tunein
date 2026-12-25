"""What every screen needs: settings, strings, the client, the store, messages."""
import functools
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from tunein.account import load_or_create_serial
from tunein.api import TuneInClient
from tunein.http import fetch_json
from tunein.store import Store

ADDON_ID = "plugin.audio.tuneinradio"


def build_url(action: str, **params) -> str:
    return "plugin://%s/?%s" % (ADDON_ID,
                                urllib.parse.urlencode(dict(action=action, **params)))


def addon() -> xbmcaddon.Addon:
    return xbmcaddon.Addon(ADDON_ID)


def setting(key: str) -> str:
    return addon().getSetting(key)


def string(string_id: int) -> str:
    return addon().getLocalizedString(string_id)


def data_dir() -> str:
    return xbmcvfs.translatePath(addon().getAddonInfo("profile"))


def get_client(timeout: float = 10) -> TuneInClient:
    """Raises OSError if the device id cannot be read or saved."""
    return TuneInClient(
        load_or_create_serial(data_dir()),
        locale=setting("locale").strip() or xbmc.getLanguage(xbmc.ISO_639_1),
        latlon=setting("latlon").strip(),
        fetch=functools.partial(fetch_json, timeout=timeout),
    )


def get_store() -> Store:
    return Store(data_dir())


def log(message: str, level: int = xbmc.LOGINFO) -> None:
    xbmc.log("[%s] %s" % (ADDON_ID, message), level)


def notify(message: str) -> None:
    log(message)
    xbmcgui.Dialog().notification(addon().getAddonInfo("name"), message)
