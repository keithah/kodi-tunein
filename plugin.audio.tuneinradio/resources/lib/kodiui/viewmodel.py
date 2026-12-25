"""What the TuneIn interface shows, and how you move around it. Knows nothing of Kodi.

load_nav, load_item and search_page fetch a page without showing it, so that a slow
one can be dropped; show() adds it to the history. open_nav, open_item and search do both.
"""
from dataclasses import dataclass
from typing import Callable, List, Optional

from tunein.errors import TuneInError
from tunein.models import Account, Item, Profile, Shelf

NAV = ["home", "search", "favorites", "recents", "local", "music", "sports", "talk",
       "podcasts", "location", "language", "account"]
# The same links as TuneIn's own root menu.
BROWSE = {"local": {"category": "local"}, "music": {"category": "music"},
          "sports": {"category": "sports"}, "talk": {"category": "talk"},
          "podcasts": {"category": "podcast"}, "location": {"guide_id": "r0"},
          "language": {"category": "lang"}}
TEXT = {
    "home": "Home", "search": "Search", "favorites": "Favourites", "recents": "Recents",
    "local": "Local Radio", "music": "Music", "sports": "Sports", "talk": "News & Talk",
    "podcasts": "Podcasts", "location": "By Location", "language": "By Language",
    "account": "Account", "more": "More", "empty": "Nothing here",
    "storage_error": "Could not read or save addon data.",
    "favorites_only": "Only stations and shows can be favourites",
}


@dataclass(eq=False)
class Page:
    title: str
    shelves: List[Shelf]
    layout: str  # "shelves", "grid", "profile" or "account"
    nav: str = ""  # the sidebar entry it belongs to
    profile: Optional[Profile] = None
    account: Optional[Account] = None
    message: str = ""  # what to say when there is nothing to pick
    error: str = ""  # set when the page could not be loaded
    section: bool = False  # opened from the sidebar
    focus: tuple = ()  # for the window: where the user was


class ViewModel:
    def __init__(self, client, store, text: Optional[dict] = None,
                 log: Callable[[str], None] = lambda message: None):
        self.client = client
        self._store = store
        self._text = dict(TEXT, **(text or {}))
        self._log = log
        self._history: List[Page] = []

    @property
    def current(self) -> Optional[Page]:
        return self._history[-1] if self._history else None

    # Moving around

    def show(self, page: Page) -> Page:
        at = self.current
        if page.section and page.nav == "home":
            self._history.clear()  # home is the root, so there is always a short way out
        elif at and at.section and page.section and at.nav == page.nav:
            self._history.pop()  # opened again: a fresh copy, not another step back
        self._history.append(page)
        return page

    def open_nav(self, key: str) -> Page:
        return self.show(self.load_nav(key))

    def open_item(self, item: Item) -> Optional[Page]:
        """The page for item, or None if it should be played instead."""
        if self.plays(item):
            return None
        page = self.load_item(item)
        return self.show(page) if page else self.current

    def search(self, query: str) -> Page:
        return self.show(self.search_page(query))

    def back(self) -> Optional[Page]:
        """The page before this one, or None if there is none: close the window."""
        if len(self._history) < 2:
            return None
        self._history.pop()
        return self.current

    # Loading pages

    @staticmethod
    def plays(item: Item) -> bool:
        return item.playable and bool(item.guide_id) and item.kind in ("station", "episode")

    def load_nav(self, key: str) -> Page:
        page = self._load_section(key)
        page.section = True
        return page

    def _load_section(self, key: str) -> Page:
        title = self._text[key]
        if key == "home":
            return self._page(title, key, self._home)
        if key == "favorites":
            return self._page(title, key, self.client.favorites)
        if key == "recents":
            return self._page(title, key, lambda: [Shelf("", self._store.recents())])
        if key == "account":
            page = self._page(title, key, self.client.account)
            page.layout = "account"
            return page
        if key == "search":
            return self._page(title, key, lambda: [])
        return self._page(title, key, lambda: self.client.browse(**BROWSE[key]))

    def load_item(self, item: Item) -> Optional[Page]:
        """The page behind item, or None if it leads nowhere."""
        nav = self.current.nav if self.current else ""
        if item.kind in ("show", "station", "episode") and item.guide_id:
            return self._page(item.title, nav, lambda: self.client.profile(item.guide_id))
        if item.kind == "category" and item.browse_url:
            return self._page(item.title, nav, lambda: self.client.browse(url=item.browse_url))
        if item.kind == "category" and item.guide_id:
            return self._page(item.title, nav,
                              lambda: self.client.browse(guide_id=item.guide_id))
        return None

    def search_page(self, query: str) -> Page:
        try:
            self._store.add_search(query)
        except OSError as error:
            self._log("Could not save search history: %s" % error)
        return self._page("%s: %s" % (self._text["search"], query), "search",
                          lambda: self.client.search(query))

    def _page(self, title: str, nav: str, load: Callable) -> Page:
        """load() gives shelves, a Profile, an Account or None."""
        try:
            loaded = load()
        except TuneInError as error:
            return self._error_page(title, nav, error.message)
        except OSError as error:
            self._log("Storage error: %s" % error)
            return self._error_page(title, nav, self._text["storage_error"])
        profile = loaded if isinstance(loaded, Profile) else None
        account = loaded if isinstance(loaded, Account) else None
        shelves = profile.shelves if profile else [] if account else loaded or []
        texts = [i.title for shelf in shelves for i in shelf.items if i.kind == "text"]
        real = [self._shelf(shelf) for shelf in shelves
                if any(i.kind != "text" for i in shelf.items)]
        if len(real) > 1:
            for shelf in real:
                shelf.title = shelf.title or title
        message = "" if real else texts[0] if texts else self._text["empty"]
        if texts and not real:
            real = [_text_shelf(message)]
        return Page(title, real, "grid" if len(real) == 1 else "shelves", nav,
                    profile=profile, account=account, message=message)

    def _shelf(self, shelf: Shelf) -> Shelf:
        items = [item for item in shelf.items if item.kind != "text"]
        if shelf.more_url:
            label = ("%s: %s" % (self._text["more"], shelf.title)).rstrip(": ")
            items.append(Item("", label, "category", browse_url=shelf.more_url))
        return Shelf(shelf.title, items)

    @staticmethod
    def _error_page(title: str, nav: str, message: str) -> Page:
        return Page(title, [_text_shelf(message)], "grid", nav, message=message, error=message)

    def _home(self) -> List[Shelf]:
        shelves = self.client.home()  # first: if this fails there is no page
        mine = []
        for key, load in (
                ("favorites", lambda: [i for s in self.client.favorites() for i in s.items]),
                ("recents", self._store.recents)):
            try:
                items = [item for item in load() if item.kind != "text"]
            except (TuneInError, OSError) as error:
                self._log("Home without %s: %s" % (key, error))
                continue
            if items:
                mine.append(Shelf(self._text[key], items))
        shelves = mine + shelves
        # Only TuneIn's own list says reliably what is a favourite.
        items = [item for shelf in shelves for item in shelf.items]
        favorites = {item.guide_id for item in items if item.is_favorite}
        for item in items:
            item.is_favorite = item.guide_id in favorites
        return shelves

    # Favourites

    def toggle_favorite(self, item: Item) -> bool:
        """Add or remove a favourite. True if it is one now. Raises TuneInError."""
        if item.guide_id[:1] not in ("s", "p"):
            raise TuneInError(self._text["favorites_only"])
        favorite = not item.is_favorite
        (self.client.add_favorite if favorite else self.client.remove_favorite)(item.guide_id)
        item.is_favorite = favorite
        for page in self._history:
            for shelf in page.shelves:
                for other in shelf.items:
                    if other.guide_id == item.guide_id:
                        other.is_favorite = favorite
        return favorite


def _text_shelf(message: str) -> Shelf:
    return Shelf("", [Item("", message, "text")])
