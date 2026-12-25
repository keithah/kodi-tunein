"""Turn shelves of items into a Kodi folder listing.

favorites is what context.favorite_ids() gives: the ids of the favourites, or None if
they are not known.
"""
from typing import List, Optional, Set, Tuple

import xbmcgui
import xbmcplugin

from tunein.models import Item, Shelf

from .context import build_url, string

Entry = Tuple[str, xbmcgui.ListItem, bool]  # (url, listitem, is_folder)


def set_info(listitem: xbmcgui.ListItem, title: str, comment: str = "",
             duration: int = 0) -> None:
    getter = getattr(listitem, "getMusicInfoTag", None)
    tag = getter() if getter else None
    if hasattr(tag, "setTitle"):
        tag.setTitle(title)
        tag.setComment(comment)
        tag.setDuration(duration)
    else:  # Kodi 19 has no tag setters
        listitem.setInfo("music", {"title": title, "comment": comment, "duration": duration})


def set_art(listitem: xbmcgui.ListItem, image: str) -> None:
    if image:
        listitem.setArt({"icon": image, "thumb": image})


def playable_entry(item: Item, label: str, comment: str,
                   favorites: Optional[Set[str]]) -> Entry:
    listitem = xbmcgui.ListItem(label, comment)
    listitem.setProperty("IsPlayable", "true")
    listitem.setContentLookup(False)  # the URL is ours, there is nothing to sniff
    set_info(listitem, label, comment, item.duration)
    set_art(listitem, item.image)
    listitem.addContextMenuItems(_context_menu(item, favorites))
    return build_url("play", id=item.guide_id), listitem, False


def entry(label: str, url: str, folder: bool, comment: str = "", image: str = "") -> Entry:
    listitem = xbmcgui.ListItem(label, comment)
    set_art(listitem, image)
    return url, listitem, folder


def text_entry(label: str) -> Entry:
    """A line to read. Selecting it does nothing."""
    return entry(label, build_url("noop"), False)


def can_favorite(item: Item) -> bool:
    return item.guide_id[:1] in ("s", "p")  # TuneIn refuses anything else


def _context_menu(item: Item, favorites: Optional[Set[str]]) -> list:
    prefix = item.guide_id[:1]
    menu = []
    if can_favorite(item):
        # Both if it is not known which applies: a wrong one alone would be a dead end.
        for action, label, applies in (("fav_add", 30030, False), ("fav_remove", 30031, True)):
            if favorites is None or (item.guide_id in favorites) is applies:
                menu.append((string(label),
                             "RunPlugin(%s)" % build_url(action, id=item.guide_id)))
    if prefix in ("s", "p", "t"):
        menu.append((string(30032), "Container.Update(%s)"
                     % build_url("profile", id=item.guide_id)))
    if prefix in ("s", "p"):
        menu.append((string(30033), "Container.Update(%s)"
                     % build_url("schedule", id=item.guide_id)))
    return menu


def _label(item: Item) -> str:
    badge = 30120 if item.premium else 30128 if item.unavailable else 0
    return "%s [%s]" % (item.title, string(badge)) if badge else item.title


def to_listitem(item: Item, favorites: Optional[Set[str]]) -> Entry:
    label = _label(item)
    comment = " · ".join(part for part in (
        item.subtitle, "%d kbps" % item.bitrate if item.bitrate else "") if part)
    if item.kind != "text" and item.guide_id:
        if item.kind != "show" and item.playable:
            return playable_entry(item, label, comment, favorites)
        if item.kind in ("show", "station", "episode"):
            url, listitem, folder = entry(label, build_url("profile", id=item.guide_id), True,
                                          comment, item.image)
            listitem.addContextMenuItems(_context_menu(item, favorites))
            return url, listitem, folder
    if item.kind != "text":
        if item.browse_url:
            return entry(label, build_url("browse", url=item.browse_url), True,
                         comment, item.image)
        if item.guide_id:
            return entry(label, build_url("browse", id=item.guide_id), True,
                         comment, item.image)
    return text_entry(label)


def shelf_entries(shelves: List[Shelf], favorites: Optional[Set[str]]) -> List[Entry]:
    shelves = [shelf for shelf in shelves if shelf.items]
    entries = []
    for shelf in shelves:
        if len(shelves) > 1 and shelf.title:
            entries.append(text_entry("[B]%s[/B]" % shelf.title))
        entries.extend(to_listitem(item, favorites) for item in shelf.items)
        if shelf.more_url:
            entries.append(entry(("%s: %s" % (string(30034), shelf.title)).rstrip(": "),
                                 build_url("browse", url=shelf.more_url), True))
    return entries


def finish(handle: int, entries: List[Entry], content: str = "songs") -> None:
    xbmcplugin.setContent(handle, content)
    xbmcplugin.addDirectoryItems(handle, entries or [text_entry(string(30035))])
    xbmcplugin.endOfDirectory(handle)


def show(handle: int, shelves: List[Shelf], favorites: Optional[Set[str]]) -> None:
    finish(handle, shelf_entries(shelves, favorites))
