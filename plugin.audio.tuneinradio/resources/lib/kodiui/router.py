"""Turn a plugin:// URL into a screen or a command."""
import traceback
import urllib.parse

import xbmc
import xbmcgui
import xbmcplugin

from tunein.errors import TuneInError
from tunein.models import Shelf, guide_ids

from . import account_ui, context, listing, player
from .context import ADDON_ID, build_url, notify, string

# Root folders after Recents: (string id, what to browse). The same links as
# TuneIn's own root menu: places are an id, and languages are "lang".
CATEGORIES = ((30004, {"category": "local"}), (30005, {"category": "music"}),
              (30006, {"category": "sports"}), (30007, {"category": "talk"}),
              (30008, {"category": "podcast"}), (30009, {"id": "r0"}),
              (30010, {"category": "lang"}))


def _root(handle: int) -> None:
    entries = [listing.entry(string(30000), build_url("open_ui"), False),
               listing.entry(string(30001), build_url("home"), True),
               listing.entry(string(30002), build_url("favorites"), True),
               listing.entry(string(30003), build_url("recents"), True)]
    entries += [listing.entry(string(label), build_url("browse", **target), True)
                for label, target in CATEGORIES]
    entries.append(listing.entry(string(30011), build_url("search"), False))
    entries.append(_account_entry())
    listing.finish(handle, entries)


def _account_entry():
    try:
        account = context.get_client().account()
    except (TuneInError, OSError) as error:  # the menu must work offline
        context.log("Could not check sign-in: %s" % error, xbmc.LOGWARNING)
        account = None
    if account is None:
        return listing.entry(string(30012), build_url("signin"), False)
    label = "%s (%s)" % (account_ui.signed_in_text(account), string(30013))
    return listing.entry(label, build_url("signout"), False)


def _favorites_for(shelves):
    """What is a favourite, or None if unknown. Asks TuneIn once, and only if it matters."""
    if any(listing.can_favorite(item) for shelf in shelves for item in shelf.items):
        return context.favorite_ids()
    return set()


def _show(handle, shelves):
    listing.show(handle, shelves, _favorites_for(shelves))


def _browse(handle, category="", id="", url=""):
    _show(handle, context.get_client().browse(category=category, guide_id=id, url=url))


def _home(handle):
    _show(handle, context.get_client().home())


def _favorites(handle):
    shelves = context.get_client().favorites()
    listing.show(handle, shelves, guide_ids(shelves))


def _recents(handle):
    _show(handle, [Shelf("", context.get_store().recents())])


def _profile(handle, id):
    client = context.get_client()
    profile = client.profile(id)
    item = profile.item
    favorites = _favorites_for([Shelf("", [item])] + profile.shelves)
    entries = []
    if item.playable:
        entries.append(listing.playable_entry(
            item, "%s %s" % (string(30020), item.title), profile.description or item.subtitle,
            favorites))
    if item.kind == "station":
        now = client.now_playing(id)
        if now:
            entries.append(listing.text_entry("%s: %s" % (string(30021), " - ".join(
                part for part in (now.title, now.subtitle) if part))))
    details = (profile.slogan, profile.location, profile.genre)
    for line in (" · ".join(d for d in details if d), " ".join(profile.description.split())):
        if line:
            entries.append(listing.text_entry(line))
    if profile.has_schedule:
        entries.append(listing.entry(string(30033), build_url("schedule", id=id), True))
    listing.finish(handle, entries + listing.shelf_entries(profile.shelves, favorites))


def _schedule(handle, id):
    items = context.get_client().schedule(id)
    for item in items:
        times = item.times()
        if times:
            item.title = "%s  %s" % (context.clock(times[0]), item.title)
    _show(handle, [Shelf("", items)])


def _search(handle, q=""):
    q = q.strip()
    if q:
        _show(handle, context.get_client().search(q))
        return
    # Ask, then move to a URL that holds the query. Listing the results here would
    # make Kodi ask again every time it refreshed or returned to this folder.
    q = ask_query()
    if handle >= 0:
        xbmcplugin.endOfDirectory(handle, succeeded=False)
    if q:
        try:
            context.get_store().add_search(q)
        except OSError as error:
            context.log("Could not save search history: %s" % error, xbmc.LOGWARNING)
        xbmc.executebuiltin("Container.Update(%s)" % build_url("search", q=q))


def ask_query() -> str:
    """What to search for; "" if the user backed out."""
    dialog = xbmcgui.Dialog()
    try:
        history = context.get_store().searches()
    except OSError:
        history = []
    if history:
        choice = dialog.select(string(30011), [string(30022)] + history)
        if choice != 0:
            return history[choice - 1] if choice > 0 else ""
    return dialog.input(string(30011)).strip()


def _favorite(guide_id: str, add: bool) -> None:
    if guide_id[:1] not in ("s", "p"):
        notify(string(30038))
        return
    client = context.get_client()
    (client.add_favorite if add else client.remove_favorite)(guide_id)
    notify(string(30036 if add else 30037))
    xbmc.executebuiltin("Container.Refresh")


def _clear_history() -> None:
    context.get_store().clear()
    notify(string(30039))


# Actions that list a folder.
SCREENS = {"root": _root, "home": _home, "browse": _browse, "favorites": _favorites,
           "recents": _recents, "profile": _profile, "schedule": _schedule,
           "search": _search}
# Actions that do something and list nothing.
COMMANDS = {
    "fav_add": lambda id: _favorite(id, True),
    "fav_remove": lambda id: _favorite(id, False),
    "signin": account_ui.signin,
    "signout": account_ui.signout,
    "clear_history": _clear_history,
    "open_ui": lambda: xbmc.executebuiltin("RunScript(%s)" % ADDON_ID),
    "noop": lambda: None,
}


def _give_up(handle: int, action: str, message: str) -> None:
    notify(message)
    if action == "play":
        player.fail(handle)
    elif handle >= 0:
        xbmcplugin.endOfDirectory(handle, succeeded=False)


def run(argv: list) -> None:
    try:
        handle = int(argv[1])
    except (IndexError, ValueError):
        # Run as a file, not through plugin://. (RunScript(<addon id>) runs script.py.)
        xbmc.executebuiltin("ActivateWindow(Music,plugin://%s/,return)" % ADDON_ID)
        return
    params = dict(urllib.parse.parse_qsl(argv[2].lstrip("?")))
    action = params.pop("action", "root")
    try:
        if action == "play":
            player.play(handle, params["id"])
        elif action in SCREENS:
            SCREENS[action](handle, **params)
        else:
            if action in COMMANDS:
                COMMANDS[action](**params)
            if handle >= 0:
                xbmcplugin.endOfDirectory(handle, succeeded=False)
    except TuneInError as error:
        _give_up(handle, action, error.message)
    except OSError as error:
        context.log("Storage error: %s" % error, xbmc.LOGERROR)
        _give_up(handle, action, string(30041))
    except Exception as error:  # never show Kodi's error dialog
        # Where it happened, not what it said: a message can quote a URL or input.
        context.log("%s\n%s" % (type(error).__name__,
                                "".join(traceback.format_tb(error.__traceback__))),
                    xbmc.LOGERROR)
        _give_up(handle, action, string(30042))
