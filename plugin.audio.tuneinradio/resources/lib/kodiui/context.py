"""What every screen needs: settings, strings, the client, the store, messages."""
import functools
import json
import time
import traceback
import urllib.parse
from typing import Optional, Set

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from tunein.account import load_or_create_serial
from tunein.api import TuneInClient
from tunein.errors import TuneInError
from tunein.http import fetch_json, within
from tunein.models import Account, guide_ids
from tunein.store import Store

ADDON_ID = "plugin.audio.tuneinradio"
HOME_WINDOW = 10000
LOOKUP_SECONDS = 3  # the longest a listing waits for what it can do without
ACCOUNT = "tunein.account"  # property of Kodi's Home window
ACCOUNT_SECONDS = 5 * 60


def build_url(action: str, **params) -> str:
    return "plugin://%s/?%s" % (ADDON_ID,
                                urllib.parse.urlencode(dict(action=action, **params)))


def addon() -> xbmcaddon.Addon:
    return xbmcaddon.Addon(ADDON_ID)


def setting(key: str) -> str:
    return addon().getSetting(key)


def string(string_id: int) -> str:
    return addon().getLocalizedString(string_id)


def clock(moment) -> str:
    """The time of day as Kodi's region settings write it, without seconds."""
    form = xbmc.getRegion("time").replace(":%S", "")
    text = moment.strftime(form)
    return text.lstrip("0") if "%I" in form else text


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


def favorite_ids() -> Optional[Set[str]]:
    """The ids of the user's favourites as TuneIn lists them; None if it does not say.

    The only thing to go by: replies to browsing leave out what is a favourite, and the
    flag of an item saved earlier may be out of date.
    """
    try:
        return guide_ids(within(LOOKUP_SECONDS,
                                get_client(timeout=LOOKUP_SECONDS).favorites))
    except Exception as error:  # a listing is worth showing without them
        # The type only: an unexpected message can quote a URL.
        log("Favourites are not known: %s" % type(error).__name__, xbmc.LOGWARNING)
        return None


def account() -> Optional[Account]:
    """Who was signed in at most ACCOUNT_SECONDS ago, or None. Raises TuneInError, OSError.

    Kept in a window property, which both interfaces see and which is not written to disk.
    """
    window = xbmcgui.Window(HOME_WINDOW)
    try:
        saved = json.loads(window.getProperty(ACCOUNT))
        if 0 <= time.time() - saved["at"] < ACCOUNT_SECONDS:
            return Account.from_dict(saved["account"]) if saved["account"] else None
    except (ValueError, KeyError, TypeError):  # nothing there, or nothing of ours
        pass
    found = within(LOOKUP_SECONDS, get_client(timeout=LOOKUP_SECONDS).account)
    window.setProperty(ACCOUNT, json.dumps(
        {"at": time.time(), "account": found.to_dict() if found else None}))
    return found


def forget_account() -> None:
    """Whoever is signed in may have changed: ask TuneIn the next time."""
    xbmcgui.Window(HOME_WINDOW).clearProperty(ACCOUNT)


def get_store() -> Store:
    return Store(data_dir())


def log(message: str, level: int = xbmc.LOGINFO) -> None:
    xbmc.log("[%s] %s" % (ADDON_ID, message), level)


def notify(message: str, logged: str = "") -> None:
    """logged: what to write to the log instead, if message says who somebody is."""
    log(logged or message)
    xbmcgui.Dialog().notification(addon().getAddonInfo("name"), message)


def explain(error: Exception) -> str:
    """What to tell the user about error. Logs what they cannot do anything about."""
    if isinstance(error, TuneInError):
        return error.message
    if isinstance(error, OSError):
        log("Storage error: %s" % error, xbmc.LOGERROR)
        return string(30041)
    # Where it happened, not what it said: a message can quote a URL or input.
    log("%s\n%s" % (type(error).__name__, "".join(traceback.format_tb(error.__traceback__))),
        xbmc.LOGERROR)
    return string(30042)
